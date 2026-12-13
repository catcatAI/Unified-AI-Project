#!/usr/bin/env bash
# Run a Python command in the isolated Intel Arc XPU environment.
# Does not install packages or modify the project .venv / system runtime.
set -euo pipefail

XPU_PYTHON="${ANGELA_XPU_PYTHON:-$HOME/.venvs/angela-xpu/bin/python}"
XPU_ICD_DIR="${ANGELA_XPU_ICD_DIR:-$HOME/.local/share/angela-xpu}"
XPU_LIB_DIR="${ANGELA_XPU_LIB_DIR:-$HOME/.local/lib/angela-xpu}"

if [[ ! -x "$XPU_PYTHON" ]]; then
  echo "XPU Python not found or not executable: $XPU_PYTHON" >&2
  exit 2
fi
if [[ ! -d "$XPU_ICD_DIR" || ! -d "$XPU_LIB_DIR" ]]; then
  echo "Intel Arc user-space runtime directories are missing." >&2
  echo "Expected ICD: $XPU_ICD_DIR" >&2
  echo "Expected libraries: $XPU_LIB_DIR" >&2
  exit 2
fi

export OCL_ICD_VENDORS="$XPU_ICD_DIR"
export LD_LIBRARY_PATH="$XPU_LIB_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$XPU_PYTHON" "$@"
