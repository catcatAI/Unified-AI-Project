#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L6] [βγδ] [A] [L1+]
# =============================================================================
"""One-command, profile-aware environment bootstrap.

Usage:
    python3 scripts/bootstrap.py --profile full
    python3 scripts/bootstrap.py --profile dev --no-node
    python3 scripts/bootstrap.py --profile custom --extras ml,vector,data,media,browser

Creates .venv when missing, bootstraps pip without requiring system `pip` or
`python3-venv`, installs the selected `apps/backend` extras, installs missing
QwenRMT/data/CLI packages, installs JS workspace deps through pnpm, installs
Playwright Chromium, fetches standalone Node into .tools/node when `node` is
missing, tries OS package managers for `ngspice`, and reports what remains.

No network secrets are read or printed. `gh`/`hf` authentication is separate.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
TOOLS = ROOT / ".tools"
NODE_VERSION = "22.12.0"
PYTHON_MIN = (3, 10)
NODE_REQUIRED = (22, 12, 0)

PROFILE_EXTRAS = {
    "base": [],
    "standard": ["standard"],
    "dev": ["dev"],
    "full": ["full"],
    "custom": [],
}

# No implicit unknown extras: all implicit additions are real apps/backend extras.
# `peft`/`pyarrow`/`playwright` are installed separately below when missing.
ALWAYS_EXTRAS: list[str] = []

# pip packages that back commands used by this repository.
CLI_PIP_PACKAGES = ["huggingface-hub>=0.23.0,<2.0", "peft", "pyarrow", "playwright"]


def log(message: str) -> None:
    print(f"[bootstrap] {message}", flush=True)


def run(
    command: list[str], *, check: bool = True, cwd: Path | None = None, env: dict | None = None
) -> bool:
    shown = " ".join(str(part) for part in command)
    log(f"$ {shown}")
    try:
        subprocess.run(command, cwd=str(cwd or ROOT), check=check, env=env or os.environ.copy())
        return True
    except FileNotFoundError:
        log(f"missing executable: {command[0]}")
        return False
    except subprocess.CalledProcessError as exc:
        log(f"command failed ({exc.returncode}): {shown}")
        return False


def venv_python() -> Path:
    if platform.system() == "Windows":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def venv_pip() -> Path:
    if platform.system() == "Windows":
        return VENV / "Scripts" / "pip.exe"
    return VENV / "bin" / "pip"


def ensure_venv(base_python: str) -> Path:
    python = venv_python()
    if python.exists():
        log(f"reusing {VENV}")
        return python

    VENV.parent.mkdir(parents=True, exist_ok=True)
    log(f"creating {VENV}")
    if run([base_python, "-m", "venv", str(VENV)], check=False):
        if venv_pip().exists() or run([str(python), "-m", "pip", "--version"], check=False):
            return python

    log("system python lacks ensurepip/pip; retrying `venv --without-pip`")
    run([base_python, "-m", "venv", "--without-pip", str(VENV)], check=False)
    python = venv_python()
    if not python.exists():
        raise RuntimeError(
            "Could not create .venv. Install OS `python3-venv`, or provide a Python with `venv`; "
            "this script can bootstrap pip itself but cannot bootstrap Python itself."
        )
    ensure_pip(python)
    return python


def ensure_pip(python: Path) -> None:
    if venv_pip().exists() or run([str(python), "-m", "pip", "--version"], check=False):
        return
    get_pip = TOOLS / "get-pip.py"
    get_pip.parent.mkdir(parents=True, exist_ok=True)
    log("downloading get-pip.py")
    urllib.request.urlretrieve("https://bootstrap.pypa.io/get-pip.py", get_pip)
    run([str(python), str(get_pip)])
    run(
        [str(python), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"],
        check=False,
    )


def pip_install(python: Path, args: list[str], *, check: bool = True) -> bool:
    ensure_pip(python)
    return run([str(python), "-m", "pip", "install", *args], check=check)


def backend_spec(extras: list[str]) -> str:
    path = ROOT / "apps" / "backend"
    if not extras:
        return str(path)
    return f"{path}[{','.join(sorted(set(extras)))}]"


def install_python(python: Path, profile: str, extra_csv: str | None, skip_extras: bool) -> None:
    extras = list(PROFILE_EXTRAS[profile])
    if extra_csv:
        extras.extend(e.strip() for e in extra_csv.split(",") if e.strip())
    if not skip_extras:
        extras.extend(ALWAYS_EXTRAS)
    pip_install(python, ["--upgrade", "pip", "setuptools", "wheel"], check=False)
    pip_install(python, ["-e", backend_spec(sorted(set(extras)))])
    # Defensive: these are imported by probes/tests even in light base environments.
    pip_install(python, CLI_PIP_PACKAGES, check=False)


def node_bin() -> Path:
    if platform.system() == "Windows":
        return TOOLS / "node" / "node.exe"
    return TOOLS / "node" / "bin" / "node"


def platform_node() -> tuple[str, str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "windows":
        os_name = "win"
    elif system == "darwin":
        os_name = "darwin"
    else:
        os_name = "linux"
    if machine in ("arm64", "aarch64"):
        arch = "arm64"
    elif machine in ("x86_64", "amd64"):
        arch = "x64"
    else:
        arch = "x64"
    ext = "zip" if os_name == "win" else "tar.xz"
    return os_name, arch, ext


def node_version_ok(executable: str | None) -> bool:
    if not executable:
        return False
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", (result.stdout or "").strip())
    if not match:
        return False
    return tuple(int(part) for part in match.groups()) >= NODE_REQUIRED


def install_node_standalone() -> bool:
    if node_version_ok(shutil.which("node")):
        log(f"node already available: {shutil.which('node')}")
        return True
    if node_bin().exists() and node_version_ok(str(node_bin())):
        prepend_tools_to_path()
        return True
    os_name, arch, ext = platform_node()
    name = f"node-v{NODE_VERSION}-{os_name}-{arch}"
    url = f"https://nodejs.org/dist/v{NODE_VERSION}/{name}.{ext}"
    dest = TOOLS / f"node.{ext}"
    TOOLS.mkdir(parents=True, exist_ok=True)
    log(f"downloading standalone Node: {url}")
    try:
        urllib.request.urlretrieve(url, dest)
        temp = TOOLS / f"node-download-{name}"
        target = TOOLS / "node"
        shutil.rmtree(temp, ignore_errors=True)
        temp.mkdir(parents=True, exist_ok=True)
        if ext == "zip":
            with zipfile.ZipFile(dest) as zf:
                zf.extractall(temp)
        else:
            with tarfile.open(dest, "r:xz") as tf:
                tf.extractall(temp)
        inner = temp / name
        shutil.rmtree(target, ignore_errors=True)
        if inner.exists():
            shutil.move(str(inner), str(target))
        else:
            shutil.move(str(temp), str(target))
        shutil.rmtree(temp, ignore_errors=True)
        dest.unlink(missing_ok=True)
        prepend_tools_to_path()
        return node_version_ok(shutil.which("node")) or node_version_ok(str(node_bin()))
    except Exception as exc:
        log(f"standalone Node install failed: {exc}")
        return False


def prepend_tools_to_path() -> None:
    additions = [
        str(TOOLS / "node" / "bin"),
        str(TOOLS / "node"),
        str(VENV / ("Scripts" if platform.system() == "Windows" else "bin")),
    ]
    current = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join([*additions, *current])


def os_install(package: str) -> bool:
    system = platform.system()
    managers: list[list[str]] = []
    if system == "Windows":
        managers = [
            [
                "winget",
                "install",
                "-e",
                "--id",
                package,
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            ["choco", "install", "-y", package],
            ["scoop", "install", package],
        ]
    elif system == "Darwin":
        managers = [["brew", "install", package]]
    else:
        sudo = ["sudo"] if os.geteuid() != 0 else []
        managers = [
            [*sudo, "apt-get", "install", "-y", package],
            [*sudo, "apt-get", "update"],
            [*sudo, "apt-get", "install", "-y", package],
            [*sudo, "dnf", "install", "-y", package],
            [*sudo, "pacman", "-S", "--noconfirm", package],
            [*sudo, "apk", "add", package],
            [*sudo, "zypper", "install", "-y", package],
        ]
    for command in managers:
        if shutil.which(command[0]) or command[0] == "sudo":
            if command[0] == "sudo" and len(command) > 1 and not shutil.which(command[1]):
                continue
            if run(command, check=False):
                if shutil.which(package):
                    return True
                # Package names differ (`nodejs`, `ngspice`); caller checks too.
                return True
    return False


def install_ngspice() -> bool:
    if shutil.which("ngspice"):
        log(f"ngspice already available: {shutil.which('ngspice')}")
        return True
    if os_install("ngspice"):
        return shutil.which("ngspice") is not None
    log(
        "could not install ngspice automatically; `tests/unit/test_cim_verify.py` may skip/fail in this environment"
    )
    return False


def install_node_and_pnpm(skip_node_download: bool, install_pnpm: bool = True) -> bool:
    prepend_tools_to_path()
    node = shutil.which("node")
    if not node_version_ok(node) and not skip_node_download:
        install_node_standalone()
        node = shutil.which("node") or str(node_bin())
    if not node:
        log("node is still missing; install Node >=18 or rerun without --no-node-download")
        return False

    if not install_pnpm:
        return True

    if shutil.which("pnpm"):
        pnpm = shutil.which("pnpm")
    else:
        # `npx pnpm` can provide pnpm once node exists; don't require global install.
        pnpm = None
        if shutil.which("npm"):
            run(["npm", "install", "-g", "pnpm"], check=False)
            pnpm = shutil.which("pnpm")
        if not pnpm:
            run(["npx", "--yes", "pnpm", "--version"], check=False)
            pnpm = shutil.which("pnpm")  # npx does not put pnpm on PATH permanently

    env = os.environ.copy()
    if pnpm:
        run([pnpm, "install"], cwd=ROOT, env=env, check=False)
    else:
        run(["npx", "--yes", "pnpm", "install"], cwd=ROOT, env=env, check=False)
    if not shutil.which("pnpm"):
        log("pnpm not on PATH; `npx --yes pnpm ...` can still be used per command")
    return True


def install_playwright(python: Path) -> None:
    pip_install(python, ["playwright"], check=False)
    run([str(python), "-m", "playwright", "install", "chromium"], check=False)


def install_hf_cli() -> None:
    if shutil.which("hf"):
        log(f"hf already available: {shutil.which('hf')}")
        return
    curl = shutil.which("curl")
    if not curl:
        log(
            "`hf` CLI not found and `curl` missing; `huggingface-hub` Python package is installed but CLI is not"
        )
        return
    if platform.system() == "Windows":
        log(
            "`hf` CLI not found; on Windows use huggingface `hf` installer or pip inside .venv; see `hf auth login`"
        )
        return
    run(["bash", "-lc", "curl -LsSf https://hf.co/cli/install.sh | bash -s"], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(PROFILE_EXTRAS), default="full")
    parser.add_argument(
        "--extras", help="extra `apps/backend` extras CSV; with --profile custom this is required"
    )
    parser.add_argument("--base-python", default=sys.executable)
    parser.add_argument("--skip-python", "--no-python", action="store_true")
    parser.add_argument(
        "--skip-extras",
        "--no-extras",
        action="store_true",
        help="do not add peft/pyarrow/playwright",
    )
    parser.add_argument("--no-node", action="store_true")
    parser.add_argument("--no-pnpm", action="store_true")
    parser.add_argument("--no-node-download", action="store_true")
    parser.add_argument(
        "--no-os", action="store_true", help="do not try OS package managers (ngspice)"
    )
    parser.add_argument("--no-ngspice", action="store_true")
    parser.add_argument("--no-playwright", action="store_true")
    parser.add_argument("--no-hf", action="store_true")
    parser.add_argument("--print", action="store_true", help="print selected backend spec and exit")
    args = parser.parse_args()

    extras = list(PROFILE_EXTRAS[args.profile])
    if args.extras:
        extras.extend(e.strip() for e in args.extras.split(",") if e.strip())
    if not args.skip_extras:
        extras.extend(ALWAYS_EXTRAS)
    selected_spec = backend_spec(sorted(set(extras)))
    if args.print:
        print(selected_spec)
        return 0

    if sys.version_info < PYTHON_MIN:
        raise RuntimeError(
            f"Python {PYTHON_MIN[0]}.{PYTHON_MIN[1]}+ required; found {sys.version.split()[0]}"
        )

    python = ensure_venv(args.base_python)
    prepend_tools_to_path()

    if not args.skip_python:
        install_python(python, args.profile, args.extras, args.skip_extras)

    if not args.no_playwright:
        install_playwright(python)
    if not args.no_node:
        install_node_and_pnpm(args.no_node_download, install_pnpm=not args.no_pnpm)
    if not args.no_pnpm and args.no_node:
        # User asked to skip node; still try existing pnpm.
        install_node_and_pnpm(args.no_node_download, install_pnpm=not args.no_pnpm)
    if not args.no_os and not args.no_ngspice:
        install_ngspice()
    if not args.no_hf:
        install_hf_cli()

    log(
        "remaining manual auth is intentional and NOT skipped silently: `gh auth login`, `hf auth login`, tokens; `pnpm install` can be rerun inside `.venv` PATH"
    )
    log(f"selected backend: {selected_spec}")
    log(f"venv python: {python}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
