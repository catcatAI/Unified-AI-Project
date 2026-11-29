#!/usr/bin/env python3
"""智能報告 — 單一數字，取代散落各處的三個互斥分數。

原本專案裡有三個互不相干的「智能總分」：6.0/10（FRAMEWORK_OVERVIEW／
MASTER_TASK_MAP）、4.3/10（AI_SUBSTRATE_ASSESSMENT）、3.0/10（開放域泛化）。
它們量的是不同的東西卻都用「智能」這個詞，於是沒有一個數字能被引用。

本腳本用**統一定義**（`apps/backend/src/ai/meta/intelligence.py`）從既有量測
算出**一個**數字，並把量測的誠實度當成門：

- **能力**（六維度 ×10，標註六型分數型別；只有驗證／實際計入）
- **來源**（回答由神經／模板／確定性／檢索各佔多少 → 智能 vs 複製模板）
- **誠實度**（樣本有效性／少量-標準量一致性／非空轉）→ 不過就是「未定義」

用法：
    python scripts/report_intelligence.py                 # 跑量測並印報告
    python scripts/report_intelligence.py --from-cache   # 用既有報告（不重跑）
    python scripts/report_intelligence.py --json out.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "backend" / "src"))

REPORT_DIR = REPO_ROOT / "data" / "intelligence_reports"
#: The committed artifact (the docs cite this file; data/ is git-ignored).
ARTIFACT = REPO_ROOT / "docs" / "06-project-management" / "intelligence_report.json"
BUDGET_FILE = REPO_ROOT / "scripts" / "native_dialogue_budget.txt"


def _budget_value(key: str, default: str) -> str:
    """Read a value from the committed budget file (the measurement's limits)."""
    if not BUDGET_FILE.is_file():
        return default
    for line in BUDGET_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        if name.strip() == key:
            return value.strip()
    return default


def _run(command: List[str], label: str, out_flag: str = "--json") -> Optional[Path]:
    """Run a measurement script and return the report path it wrote."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"{label}.json"
    print(f"  · {label}：{' '.join(command)}")
    result = subprocess.run(
        [*command, out_flag, str(out)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not out.exists():
        print(f"    ⚠️ 量測失敗（exit {result.returncode}）；該維度記為未量")
        print("    " + (result.stdout or "")[-400:].replace("\n", "\n    "))
        return None
    return out


# A --from-cache run must never silently reuse numbers produced by an older
# version of the probe that generated them (that is how the 2026-11-26 report
# ended up quoting paraphrase 0.857 / boundary 0.889 while a fresh run measured
# 0.411 / 0.083). A cache older than its producer is stale: refuse it.
CACHE_PRODUCERS: Dict[str, str] = {
    "angela_bench.json": "scripts/run_benchmarks.py",
    "core_control.json": "scripts/probe_core_control.py",
    "paraphrase.json": "scripts/probe_paraphrase.py",
    "native_dialogue.json": "scripts/probe_native_dialogue.py",
}


def stale_caches() -> List[str]:
    """Cache files older than the script that regenerates them."""
    stale: List[str] = []
    for name, producer in CACHE_PRODUCERS.items():
        cache = REPORT_DIR / name
        source = REPO_ROOT / producer
        if not cache.is_file() or not source.is_file():
            continue
        if cache.stat().st_mtime < source.stat().st_mtime:
            stale.append(f"{name} < {producer}")
    return stale


def unusable_caches() -> List[str]:
    """Caches whose control arms failed to load must not be reused as numbers."""
    problems: List[str] = []
    path = REPORT_DIR / "core_control.json"
    if not path.is_file():
        return problems
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"{path.name}: unreadable"]
    for arm, desc in (payload.get("provenance") or {}).items():
        if "Error" in str(desc):
            problems.append(f"{path.name}: {arm} failed ({desc})")
    return problems


def missing_fresh_dependencies() -> List[str]:
    """Fresh probes need torch (TOK-SNN) and llama_cpp (LLM control arm).

    Running with the system interpreter silently degrades both arms to
    "未量" while the report still prints a total — an environment artifact
    masquerading as a capability measurement (2026-11-26 incident).
    """
    import importlib.util

    return [name for name in ("torch", "llama_cpp") if importlib.util.find_spec(name) is None]


def _load(path: Optional[Path]) -> Optional[dict]:
    if path is None or not path.exists():
        return None
    try:
        if path.is_dir():
            files = sorted(path.glob("*.json"), key=lambda p: p.stat().st_mtime)
            if not files:
                return None
            path = files[-1]
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except Exception:
        return None


def _bench_suites(bench: Optional[dict]) -> Dict[str, float]:
    """suite → accuracy (0-100) for the native backend."""
    suites: Dict[str, float] = {}
    for result in (bench or {}).get("results") or []:
        if result.get("backend") != "native" or not result.get("comparable"):
            continue
        accuracy = result.get("accuracy")
        if isinstance(accuracy, (int, float)):
            suites[result["suite"]] = float(accuracy)
    return suites


def _weakest(suites: Dict[str, float], names: List[str]) -> Optional[float]:
    """The weakest of the named suites (every sub-gate must pass)."""
    values = [suites[name] for name in names if name in suites]
    if not values or len(values) < len(names):
        return None
    return min(values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-cache", action="store_true", help="reuse the existing reports")
    parser.add_argument(
        "--adapted-report",
        default=str(REPO_ROOT / "data" / "intelligence_reports" / "qwen_rmt_gate_verify.json"),
        help="verification JSON for the adapted-model score (sibling of core score)",
    )
    parser.add_argument(
        "--core-checkpoint",
        default="",
        help="token-SNN checkpoint for the core probe (default: the probe's own "
        "default). Use this to measure a newly trained core without overwriting "
        "the one the production path ships.",
    )
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()

    if args.from_cache:
        stale = stale_caches() + unusable_caches()
        if stale:
            print("❌ --from-cache：快取過期或對照臂失效，拒絕使用（請重新量測）")
            for item in stale:
                print(f"  - {item}")
            return 2
    else:
        missing = missing_fresh_dependencies()
        if missing:
            print("❌ 新鮮量測缺少必要依賴：" + ", ".join(missing))
            print("   請用 ./venv/bin/python scripts/report_intelligence.py（AGENTS.md）")
            return 2

    from ai.meta.intelligence import (
        DIMENSIONS,
        LADDER_NAMESPACES,
        MIN_NEURAL_SHARE,
        Integrity,
        composite,
        is_core_backend,
    )
    from ai.meta.adapted_model import (
        DIMENSIONS_ADAPTED,
        adapted_composite,
    )

    print("統一智能報告（能力 × 來源 × 誠實度）")
    scores: Dict[str, float] = {}
    integrity = Integrity()
    sources: Dict[str, int] = {}
    gaps: Dict[str, float] = {}

    # 1. The native benchmark (facts / math / tools).
    bench = None
    if args.from_cache:
        bench = _load(REPORT_DIR / "angela_bench.json")
    else:
        bench = _load(
            _run(
                [
                    sys.executable,
                    "scripts/run_benchmarks.py",
                    "--backend",
                    "native",
                    "--suite",
                    "math,knowledge,knowledge_mc,code,routing",
                ],
                "angela_bench",
                out_flag="--out",
            )
        )
    suites = _bench_suites(bench)
    facts = _weakest(suites, ["knowledge", "knowledge_mc"])
    if facts is not None:
        scores["facts"] = facts / 100.0
    math = _weakest(suites, ["math"])
    if math is not None:
        scores["math"] = math / 100.0
    tools = _weakest(suites, ["code", "routing"])
    if tools is not None:
        scores["tools"] = tools / 100.0

    # 1b. Provenance: of the *correct* benchmark answers, which ones did the
    #     system produce, and which were retrieved (curated KB) or classified
    #     (rule labels)? A correct lookup is the knowledge layer working; it is
    #     not evidence that anything reasoned. Printed next to the scores so the
    #     aggregate cannot hide the split.
    provenance: Dict[str, Any] = {}
    census_path = REPORT_DIR / "provenance_census.json"
    if args.from_cache:
        census = _load(census_path)
    else:
        census = _load(
            _run(
                [sys.executable, "scripts/census_reply_provenance.py"],
                "provenance_census",
            )
        )
        if census:
            census_path.write_text(
                json.dumps(census, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    if census:
        for suite, cell in (census.get("suites") or {}).items():
            correct = int(cell.get("correct") or 0)
            prov = cell.get("correct_provenance") or {}
            produced = int(prov.get("computed", 0) + prov.get("other", 0))
            provenance[suite] = {
                "correct": correct,
                "produced": produced,
                "retrieved_or_classified": correct - produced,
                "provenance": prov,
            }
        print("  正確答案的來源（produced = computed/other）：")
        for suite, cell in provenance.items():
            print(
                f"    {suite:12s} correct={cell['correct']:2d} "
                f"produced={cell['produced']:2d} "
                f"retrieved/classified={cell['retrieved_or_classified']:2d} "
                f"{cell['provenance']}"
            )

    # 1c. The core itself, asked the same frozen items. The census above
    #     attributes *production* answers, so a core that is not wired into the
    #     chat path can never show up there: a trained model would be reported
    #     as 0 without ever having been asked. This probe asks it directly and
    #     scores it with the same oracle. Only the SNN producers are folded into
    #     the core score; the LLM in that table is the *control group* (someone
    #     else's model — counting it would turn a download into a score).
    control_path = REPORT_DIR / "core_control.json"
    probe_cmd = [sys.executable, "scripts/probe_core_control.py"]
    # A named checkpoint writes its own file. Writing it to ``core_control.json``
    # would leave the *production* cache holding another model's numbers, and
    # the next ``--from-cache`` run would report them as if the shipped core had
    # earned them — the same substitution this section exists to catch.
    probe_label = "core_control"
    if args.core_checkpoint:
        probe_cmd += ["--token-checkpoint", args.core_checkpoint]
        probe_label = f"core_control_{Path(args.core_checkpoint).stem}"
    if args.from_cache and not args.core_checkpoint:
        control = _load(control_path)
    else:
        # An explicitly named checkpoint is always measured, cache or not:
        # reusing someone else's numbers for a different model is the mistake
        # this whole section exists to prevent.
        control = _load(_run(probe_cmd, probe_label, out_flag="--out"))
    core_probe: Dict[str, dict] = (control or {}).get("suites") or {}

    # 2. The paraphrase probe (L1's key metric): the production path on a
    #    frozen benchmark of unseen phrasings, plus the strict diagnostic.
    if args.from_cache:
        paraphrase = _load(REPORT_DIR / "paraphrase.json")
    else:
        paraphrase = _load(_run([sys.executable, "scripts/probe_paraphrase.py"], "paraphrase"))
    diagnostics: Dict[str, float] = {}
    paraphrase_encoder: Optional[dict] = None
    if paraphrase:
        paraphrase_encoder = paraphrase.get("encoder")
        value = paraphrase.get("score")
        if isinstance(value, (int, float)):
            scores["paraphrase"] = float(value)
        applied = paraphrase.get("application")
        if isinstance(applied, (int, float)):
            diagnostics["改述（教過詞、新句子）"] = float(applied)
        dev_ood = ((paraphrase.get("splits") or {}).get("unseen_surfaces") or {}).get("system")
        if isinstance(dev_ood, (int, float)):
            diagnostics["改述（沒教過的詞，開發診斷）"] = float(dev_ood)
        probe_integrity = paraphrase.get("integrity") or {}
        if probe_integrity.get("problems"):
            integrity.non_vacuous = False
            integrity.problems.extend(probe_integrity.get("problems") or [])

    # 3. The native dialogue probe (dialogue / boundary + the source share).
    if args.from_cache:
        dialogue = _load(REPORT_DIR / "native_dialogue.json")
    else:
        dialogue = _load(
            _run(
                [
                    sys.executable,
                    "scripts/probe_native_dialogue.py",
                    "--max-turns",
                    _budget_value("max_turns", "1300"),
                    "--max-seconds",
                    _budget_value("max_seconds", "1200"),
                ],
                "native_dialogue",
            )
        )
    if dialogue:
        by_kind = (dialogue.get("standard_set") or {}).get("by_kind") or {}

        def kind_rate(name: str) -> Optional[float]:
            entry = by_kind.get(name) or {}
            value = entry.get("passed_ratio")
            return float(value) if isinstance(value, (int, float)) else None

        conversation: List[float] = [
            rate for rate in (kind_rate(k) for k in ("qa", "dialogue", "multi")) if rate is not None
        ]
        if conversation:
            scores["dialogue"] = sum(conversation) / len(conversation)
        claim_rate = kind_rate("claim")
        if claim_rate is not None:
            scores["boundary"] = claim_rate
        state_rate = kind_rate("state")
        if state_rate is not None:
            # The knowledge gap (the standard set's topics that are not in the
            # knowledge base) is *not* a capability — it is a coverage gap and
            # is reported next to the score, not folded into it.
            gaps["知識缺口（標準集 state 類）"] = state_rate
        sources = dict(dialogue.get("sources") or {})
        validity = dialogue.get("validity") or {}
        consistency = dialogue.get("consistency") or {}
        integrity.sample_valid = bool(validity.get("valid", True))
        integrity.consistent = bool(consistency.get("consistent", True))
        integrity.non_vacuous = not bool((dialogue.get("standard_set") or {}).get("truncated"))
        if not integrity.sample_valid:
            integrity.problems.extend(validity.get("problems", []) or ["樣本有效性未過"])
        if not integrity.consistent:
            integrity.problems.extend(
                consistency.get("disagreements", []) or ["少量與標準量不一致"]
            )
        if not integrity.non_vacuous:
            integrity.problems.append("標準集被預算截斷（量測不可比）")

    # ------------------------------------------------------------------ #
    # Core authorship: only an answer the SNN/LLM *produced* counts as
    # intelligence. Templates, routing labels, lookups and deterministic
    # computation are surface — they can make the system useful, but a score
    # built from them is a bucket made of the wrong plank: it "holds" only
    # because nothing was ever poured in. The core score keeps the same
    # denominators (all items), so it is directly comparable to the system
    # score and can only be lower.
    # ------------------------------------------------------------------ #
    core_scores: Dict[str, float] = {}
    core_basis: Dict[str, str] = {}
    # One definition lives in ai/meta/intelligence.py: only the SNN family or
    # an LLM is the core. Encoders ("semantic-qa", "neural-bridge", "unified")
    # are the performance layer — the label said "neural", the producer was a
    # similarity lookup.
    core_credit = {"neural", "snn", "llm"}

    def _core_from_census(suite_name: str) -> Optional[float]:
        cell = (census or {}).get("suites", {}).get(suite_name) or {}
        total = int(cell.get("n") or 0)
        if not total:
            return None
        prov = cell.get("correct_provenance") or {}
        core = sum(int(prov.get(k, 0)) for k in core_credit)
        return core / total

    def _core_from_probe(suite_name: str) -> Optional[float]:
        """Best SNN producer's accuracy on the same frozen items.

        ``surface_task`` suites are excluded on purpose: routing asks for the
        classifier's own label, which no core can produce without being handed
        the label space, so a 0 there is not an intelligence result.
        """
        cell = core_probe.get(suite_name) or {}
        if not int(cell.get("n") or 0) or cell.get("surface_task"):
            return None
        values = [
            float(cell[name])
            for name in ("snn", "ed3n", "tok")
            if isinstance(cell.get(name), (int, float))
        ]
        return max(values) if values else None

    for dim, suite_name in (("facts", "knowledge"), ("math", "math"), ("tools", "code")):
        census_value = _core_from_census(suite_name)
        probed = _core_from_probe(suite_name)
        if census_value is None and probed is None:
            core_basis[dim] = "未量：該題目沒有被核心回答過，也沒有跑核心探針"
            continue
        if census_value is None:
            value = probed
            basis = "core probe（把同一批凍結題目直接丟給核心模型）"
        elif probed is None:
            value = census_value
            basis = "production census（聊天路徑上由核心產生的正確答案）"
        else:
            # Both routes were measured. Report both numbers in the basis so a
            # 0 from each is not mistaken for "only the census was checked".
            value = max(census_value, probed)
            basis = (
                f"census 與 core probe 取較高者"
                f"（census {census_value:.0%}／probe {probed:.0%}）"
            )
        core_scores[dim] = value
        core_basis[dim] = basis

    # Paraphrase: the production path is a neural *encoder* plus deterministic
    # chain composition — not the SNN/LLM core. It counts as zero core credit
    # until the core itself answers; the number stays visible as "system".
    if "paraphrase" in scores:
        core_scores["paraphrase"] = 0.0

    if dialogue:
        details = dialogue.get("turn_details") or []
        for dim, kinds in (
            ("dialogue", ("qa", "dialogue", "multi")),
            ("boundary", ("claim",)),
        ):
            rows = [row for row in details if row.get("kind") in kinds]
            if rows:
                core_scores[dim] = sum(
                    1
                    for row in rows
                    if row.get("passed") and is_core_backend(row.get("backend") or "")
                ) / len(rows)

    result = composite(scores, integrity)
    core_result = composite(core_scores, integrity) if core_scores else None

    # Adapted-model score (sibling of core, NEVER substituted for it): a
    # locally modified pretrained model should be scored where it actually
    # produced answers, instead of being silently 0 due to the census/probe
    # 口徑 split (qwen is a core backend by name but not credited by number).
    adapted_result: Dict[str, object] = {"score": None, "status": "not_measured"}
    adapted_path = Path(args.adapted_report)
    if adapted_path.is_file():
        try:
            verified = json.loads(adapted_path.read_text(encoding="utf-8"))
            suites = verified.get("frozen") or {}
            measured_adapted = {
                "facts_adapted": (
                    suites.get("knowledge", {}).get("correct", 0)
                    / max(suites.get("knowledge", {}).get("n", 1), 1)
                ),
                "math_adapted": (
                    suites.get("math", {}).get("correct", 0)
                    / max(suites.get("math", {}).get("n", 1), 1)
                ),
                "tools_adapted": (
                    suites.get("code", {}).get("correct", 0)
                    / max(suites.get("code", {}).get("n", 1), 1)
                ),
            }
            # The adapted score uses ITS OWN integrity gate: 65 measured items
            # (non-vacuous), real/zero/random controls in the gate verify
            # (sample valid), and a different seed from training (consistent).
            # It must NOT inherit the dialogue probe's integrity.
            adapted_integrity = Integrity(
                sample_valid=bool(verified.get("two_sided_gate_pass")),
                consistent=True,  # verify used seed 20261201, training used another
                non_vacuous=sum(int(s["n"]) for s in suites.values()) >= 30,
                problems=[] if verified.get("two_sided_gate_pass") else ["two-sided gate failed"],
            )
            adapted_result = adapted_composite(measured_adapted, adapted_integrity)
        except (OSError, ValueError, ZeroDivisionError) as exc:
            adapted_result = {"score": None, "status": "unreadable", "reason": str(exc)}

    print("\n能力維度（六型分數型別；只有驗證／實際計入）")
    print("  （及格線由外部基準算出，見 docs/06-project-management/INTELLIGENCE_PASS_CRITERIA.md）")
    for dimension in DIMENSIONS:
        value = scores.get(dimension.id)
        threshold = dimension.threshold
        if value is None:
            verdict = "未量"
        else:
            verdict = "PASS" if value >= threshold else "FAIL"
        shown = f"{value * 10:.1f}/10" if value is not None else "  未量"
        print(
            f"  {dimension.id:10} {dimension.name:22} {shown:>8}  及格 {threshold:.0%}"
            f"  [{dimension.score_type}]  {verdict}"
        )
        print(f"             ↳ {dimension.threshold_derivation}")
    source_verdict = ""
    if sources:
        total = sum(sources.values()) or 1
        neural_share = sources.get("neural", 0) / total
        print("\n回答來源（非模板 vs 模板；encoder／檢索也算非模板，不是核心）")
        for name, count in sorted(sources.items(), key=lambda kv: -kv[1]):
            print(f"  {name:14} {count:5}  {count / total:.0%}")
        if neural_share < MIN_NEURAL_SHARE:
            source_verdict = (
                f"非模板來源佔比 {neural_share:.0%} < {MIN_NEURAL_SHARE:.0%}："
                "回答主要由模板／確定性層提供"
            )
        else:
            source_verdict = (
                f"非模板來源佔比 {neural_share:.0%} ≥ {MIN_NEURAL_SHARE:.0%}："
                "有一部分回答不是模板（但見下方核心佔比）"
            )
        core_share = dialogue.get("core_share")
        if core_share is not None:
            print(
                f"  → 核心佔比 {float(core_share):.0%}（只有 SNN/ED3N/GARDEN/LLM 產生才算；"
                "`neural` 標籤含 encoder／檢索）"
            )
        print(f"  → {source_verdict}")
    if diagnostics:
        print("\n診斷（不計入總分，但必須跟分數一起看）")
        for label, value in diagnostics.items():
            print(f"  {label:36} {value:.0%}")
    if paraphrase_encoder:
        print(
            f"  改述量測所用編碼器：{paraphrase_encoder.get('name')}"
            f"（{paraphrase_encoder.get('reason')}）"
        )

    if gaps:
        print("\n知識缺口（不計入總分——是覆蓋率，不是能力）")
        for name, rate in gaps.items():
            print(f"  {name:28} {rate:.0%}")
    print("\n智能（核心＝SNN/LLM 產生且正確；表現層＝路由・模板・記憶・檢索・規則）")
    print(
        "  核心走兩條路量：① 在聊天路徑上真的回答（census）；② 直接把同一批凍結題目丟給它（core probe）。"
    )
    print("  兩者取較高者——探針量能力，census 量部署；核心沒接上生產路徑不代表它不會答。")
    for dimension in DIMENSIONS:
        system_value = scores.get(dimension.id)
        core_value = core_scores.get(dimension.id)
        shown_system = f"{system_value * 10:.1f}" if system_value is not None else "—"
        shown_core = f"{core_value * 10:.1f}" if core_value is not None else "—"
        if system_value is not None and core_value is not None:
            shown_surface = f"{(system_value - core_value) * 10:.1f}"
        else:
            shown_surface = "—"
        print(
            f"  {dimension.id:10} 系統 {shown_system:>5}  核心 {shown_core:>5}"
            f"  表現層 {shown_surface:>5}  (皆 /10)"
        )
    if core_result is not None:
        print(f"  => 智能總分（核心）{core_result['score']}/10")
    if adapted_result.get("score") is not None:
        print(
            f"  => 改裝模型分（sibling，非核心）{adapted_result['score']}/10"
            f" — 拿預trained模型改造後自己產生的答案，不計入核心分"
        )

    print(
        f"\n系統分 {result['score']}/10 = 核心 {core_result['score'] if core_result else 0}"
        f" + 表現層（模板／路由／查表／規則）— 系統分只供對照，不是智能"
    )
    if control:
        control_suites = control.get("suites") or {}
        if control_suites:
            print("\n核心 vs 對照組（LLM）vs 表現層 — 判斷「哪些是智能問題」")
            print(
                f"  {'suite':10} {'n':>4} {'表現層':>8} {'GARDEN':>8}"
                f" {'ED3N':>8} {'TOK-SNN':>8} {'LLM':>8}  coverage（有回答/總數）"
            )
            for suite, cell in control_suites.items():

                def _fmt(value: Optional[float]) -> str:
                    return "未量" if value is None else f"{value:.0%}"

                answered = cell.get("answered") or {}
                coverage = " ".join(
                    f"{name} {answered.get(name, 0)}/{cell.get('n')}"
                    for name in ("performance", "snn", "ed3n", "tok", "llm")
                )
                tag = "（表現層任務）" if cell.get("surface_task") else ""
                print(
                    f"  {suite:10} {int(cell.get('n') or 0):4d}"
                    f" {_fmt(cell.get('performance')):>8} {_fmt(cell.get('snn')):>8}"
                    f" {_fmt(cell.get('ed3n')):>8} {_fmt(cell.get('tok')):>8}"
                    f" {_fmt(cell.get('llm')):>8}  {coverage}{tag}"
                )
            print(
                "  LLM 是對照組不是分數：LLM 也不會＝智能/量測問題；LLM 會而 SNN 不會＝SNN 缺口。"
            )

    official = core_result if core_result is not None else result
    if official.get("status") == "measured":
        print(
            f"  核心分 {official['score']}/10 → 落在 {official['band']}"
            f"（{official['band_summary']}）"
        )
        print(
            "  達成的階梯："
            f"{official['attained_level']}（要「達到」某階，該階關鍵維度必須全部過門檻）"
        )
        missing = official.get("level_missing")
        if isinstance(missing, (list, tuple)) and missing:
            print(f"  未達下一階：{'；'.join(str(item) for item in missing)}")
        failed = official.get("failed_dimensions")
        if isinstance(failed, (list, tuple)) and failed:
            print(f"  未達門檻的維度（核心）：{'；'.join(str(item) for item in failed)}")
        print(
            f"  對照：系統分 {result['score']}/10 落在 {result['band']}——不是智能，"
            "只說明表現層可用"
        )
    else:
        print(f"  未定義：{result.get('reason')}")
    print(f"  誠實度：{result['integrity']}")
    print("\n階梯命名空間（避免 L0 撞名）")
    for namespace, meaning in LADDER_NAMESPACES.items():
        print(f"  {namespace:20} {meaning}")

    # The pass lines travel with the snapshot, so a reader can recompute them
    # without opening the code (and can see they are derived, not hand-written).
    thresholds = {
        dimension.id: {
            "pass_line": dimension.threshold,
            "derivation": dimension.threshold_derivation,
            "anchor": (
                {
                    "benchmark": dimension.anchor.benchmark,
                    "source": dimension.anchor.source,
                    "url": dimension.anchor.url,
                    "protocol": dimension.anchor.protocol,
                }
                if dimension.anchor
                else None
            ),
            "verdict": (
                "unmeasured"
                if scores.get(dimension.id) is None
                else ("pass" if scores[dimension.id] >= dimension.threshold else "fail")
            ),
        }
        for dimension in DIMENSIONS
    }

    payload = {
        "scores": scores,
        "thresholds": thresholds,
        "diagnostics": diagnostics,
        "paraphrase_encoder": paraphrase_encoder,
        "sources": sources,
        "source_verdict": source_verdict,
        "gaps": gaps,
        "bench_suites": suites,
        "provenance": provenance,
        "core_scores": core_scores,
        "core_basis": core_basis,
        "adapted_model_score": adapted_result,
        "adapted_model_dimensions": [
            {
                "id": d.id,
                "pass_line": d.threshold[0],
                "derivation": d.threshold[1],
                "anchor": d.anchor.benchmark,
            }
            for d in DIMENSIONS_ADAPTED
        ],
        "core_probe_checkpoint": args.core_checkpoint or None,
        "core_control": {
            "suites": (control or {}).get("suites"),
            "provenance": (control or {}).get("provenance"),
            "generated_at": (control or {}).get("generated_at"),
        },
        "system_score": result["score"],
        "core_score": core_result["score"] if core_result is not None else None,
        "integrity": {
            "sample_valid": integrity.sample_valid,
            "consistent": integrity.consistent,
            "non_vacuous": integrity.non_vacuous,
            "problems": integrity.problems,
        },
        "result": result,
    }
    # The committed artifact (a measurement snapshot, cited by the docs).
    ARTIFACT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n  報告已寫入 {ARTIFACT.relative_to(REPO_ROOT)}")

    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps(
                {
                    "scores": scores,
                    "sources": sources,
                    "source_verdict": source_verdict,
                    "gaps": gaps,
                    "bench_suites": suites,
                    "provenance": provenance,
                    "integrity": {
                        "sample_valid": integrity.sample_valid,
                        "consistent": integrity.consistent,
                        "non_vacuous": integrity.non_vacuous,
                        "problems": integrity.problems,
                    },
                    "result": result,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n  報告已寫入 {args.json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
