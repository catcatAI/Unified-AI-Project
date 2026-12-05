#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βγ] [A] [L2]
# =============================================================================
"""Trace GARDEN's learning chain and diff its state, without changing semantics.

Why this exists
---------------
``scripts/probe_neural_learning.py`` reports cold / taught / wiped all at 0% for
invented facts. A 0% is an observation, not a cause: it can mean the entry never
ran, that it ran but wrote nothing reusable, that the update was never read, that
only text memory carried the answer, or that the measurement itself is wrong.
This instrument separates those cases by running the same items through
explicitly isolated arms and diffing every state the engine touches.

Arms (same items, same model, same questions):

* ``A_cold``      — untrained engine (leak / chance baseline);
* ``B_insession`` — teach ``statement -> engine.process(statement)`` (the exact
                    call ``chat_service`` makes), then ask in the same process;
* ``C_full``      — full checkpoint (dictionary + SNN + engine_meta) in a new
                    process;
* ``D_probe``     — the probe's current weights-only white list (``snn.*``
                    only, no ``dictionary.json``);
* ``D_vocab``     — white list rebuilt from file semantics: ``snn.pt`` (the
                    parameters) + ``dictionary.json`` (token -> surface
                    addressing), with ``engine_meta.json`` (templates, learned
                    recall, reflex = text stores) deliberately excluded;
* ``G_fact``      — diagnostic only: teach ``statement -> object`` so the target
                    side of the pair actually contains the fact.  It answers
                    whether the entry *can* carry a fact when the target is
                    right, not whether the probe's 0% is a model limitation.

Read-only: the engine is built in a temporary directory, no production memory or
user data is read or written, and ``GARDENEngine`` is not modified.

Outputs (both written with measured values, never hand-typed):

* ``data/intelligence_reports/neural_learning_causal_baseline.json`` — manifest:
  environment, commands, per-arm answers, proposals;
* ``data/intelligence_reports/neural_learning_state_diff.json`` — parameter and
  file diffs per teach step, plus the white-list contents and their load result.

Status vocabulary follows the plan: ``OBSERVED`` (measured here), ``INFERRED``
(reasoned from code), ``NOT_TESTED``, ``INVALID`` (the arm cannot measure what it
claims).

Usage:
  ./.venv/bin/python scripts/diagnose_neural_learning_chain.py
  ./.venv/bin/python scripts/diagnose_neural_learning_chain.py --output-dir /tmp/diag
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

# The questionnaire and the answer classifier stay single-sourced: this
# instrument may not quietly redefine what "correct" means.
from probe_neural_learning import (  # noqa: E402
    CONTROL_QUESTIONS,
    ITEMS,
    PARAMETER_FILES,
    classify,
    rate,
)

DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "intelligence_reports"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _new_engine():
    from ai.garden.garden_engine import GARDENEngine

    engine = GARDENEngine(compatibility_mode=True)
    engine.load_presets()
    return engine


def _bare_engine():
    """Exactly how ``probe_neural_learning.py`` builds the reloaded engine:
    no ``load_presets()`` before ``load()``, so the arm measures the checkpoint
    and nothing else.  Calling ``load_presets()`` first would leave 84 preset
    entries in a "weights-only" engine and silently test a different arm."""
    from ai.garden.garden_engine import GARDENEngine

    return GARDENEngine(compatibility_mode=True)


def _live_matrix(engine) -> Optional[np.ndarray]:
    """The live ``_W[:V,:V]`` block as a float64 numpy array, or ``None``."""
    snn = engine.snn
    vocab = snn.vocab_size
    weights = getattr(snn, "_W", None)
    if weights is None or vocab == 0:
        return None
    block = weights[:vocab, :vocab]
    if hasattr(block, "detach"):
        block = block.detach().cpu().numpy()
    return np.asarray(block, dtype=np.float64)


def _matrix_stats(engine) -> Dict[str, Any]:
    block = _live_matrix(engine)
    if block is None:
        return {"shape": None, "dtype": None, "l1_norm": 0.0, "n_nonzero": 0, "sha256": None}
    return {
        "shape": list(block.shape),
        "dtype": "float64(copy of live block)",
        "l1_norm": round(float(np.abs(block).sum()), 6),
        "l2_norm": round(float(np.sqrt((block * block).sum())), 6),
        "n_nonzero": int(np.count_nonzero(block)),
        "sha256": hashlib.sha256(np.ascontiguousarray(block).tobytes()).hexdigest(),
    }


def _state(engine) -> Dict[str, Any]:
    """Every store the chain can write to, sized — not just the two the probe
    inspected."""
    return {
        "dictionary_entries": len(engine.dictionary.entries),
        "snn_vocab": engine.snn.vocab_size,
        "snn_total_hebbian_updates": int(getattr(engine.snn, "total_hebbian_updates", 0)),
        "templates": len(engine._templates),
        "learned_recall": len(engine._learned_recall),
        "reflex_patterns": len(engine.reflex.patterns),
        "learn_count": engine._learn_count,
        "query_count": engine._query_count,
        "optimizer": _has_optimizer(engine),
    }


def _has_optimizer(engine) -> str:
    """GARDEN's single-interaction path is Hebbian only; report it as measured."""
    snn = engine.snn
    for attribute in ("optimizer", "_optimizer", "opt"):
        if getattr(snn, attribute, None) is not None:
            return f"present:{attribute}"
    zero_grad = getattr(snn, "zero_grad", None)
    backward = getattr(snn, "backward", None)
    if callable(zero_grad) or callable(backward):
        return "gradient-api-present"
    return "absent"


def _answers(engine) -> List[str]:
    return [classify(engine.process(item["question"]), item) for item in ITEMS]


def _summarize_learn(summary: Dict[str, Any]) -> Dict[str, Any]:
    def _keys(value: Any) -> Dict[str, float]:
        if not isinstance(value, dict):
            return {}
        return {str(k): round(float(v), 6) for k, v in value.items()}

    return {
        "interaction": summary.get("interaction"),
        "new_concepts": list(summary.get("new_concepts") or []),
        "input_keys": _keys(summary.get("input_keys")),
        "output_keys": _keys(summary.get("output_keys")),
        "hebbian_delta": summary.get("hebbian_delta"),
        "plasticity": summary.get("plasticity"),
        "engine_handled": bool(summary.get("engine_handled", False)),
    }


def _manifest(directory: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            rows.append({"name": path.name, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return rows


def _normalise_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Order-insensitive view of a checkpoint's metadata.

    ``learned_recall`` is persisted as ``list(frozenset)``; frozenset iteration
    order follows string hashing, which Python randomises per process, so two
    runs with identical content can still differ byte for byte here.
    """
    recall = []
    for concepts, out_keys in meta.get("learned_recall") or []:
        recall.append([sorted(concepts), dict(sorted((out_keys or {}).items()))])
    normalised = dict(meta)
    normalised["learned_recall"] = recall
    return normalised


def _meta_diff(first: Dict[str, Any], second: Dict[str, Any]) -> List[str]:
    """Top-level metadata keys whose content differs (after normalisation)."""
    left, right = _normalise_meta(first), _normalise_meta(second)
    return sorted(k for k in set(left) | set(right) if left.get(k) != right.get(k))


def _load_and_ask(directory: Path) -> Dict[str, Any]:
    engine = _bare_engine()
    fresh = _state(engine)
    engine.load(str(directory))
    return {
        "files_loaded": sorted(p.name for p in directory.iterdir() if p.is_file()),
        "state_before_load": fresh,
        "state_after_load": _state(engine),
        "matrix_after_load": _matrix_stats(engine),
        "answers": _answers(engine),
        "controls": [engine.process(question) for question in CONTROL_QUESTIONS],
    }


def _teach_phatic(engine, item: Dict[str, str]) -> Dict[str, Any]:
    """The probe's semantics: associate the statement with the engine's reply."""
    reply = engine.process(item["statement"])
    before_state, before_matrix = _state(engine), _matrix_stats(engine)
    summary = engine.learn_from_interaction(item["statement"], reply)
    return {
        "subject": item["subject"],
        "reply": reply,
        "learn": _summarize_learn(summary),
        "state_before": before_state,
        "state_after": _state(engine),
        "matrix_before": before_matrix,
        "matrix_after": _matrix_stats(engine),
    }


def run(output_dir: Path) -> Dict[str, Any]:
    started = time.time()
    sandbox = Path(tempfile.mkdtemp(prefix="diag-neural-learning-"))
    trace: List[Dict[str, Any]] = []
    arms: Dict[str, Any] = {}
    try:
        # ---- A_cold -----------------------------------------------------
        cold_engine = _new_engine()
        arms["A_cold"] = {
            "state": _state(cold_engine),
            "matrix": _matrix_stats(cold_engine),
            "answers": _answers(cold_engine),
            "controls": [cold_engine.process(q) for q in CONTROL_QUESTIONS],
        }

        # ---- B_insession ------------------------------------------------
        engine = _new_engine()
        for item in ITEMS:
            trace.append(_teach_phatic(engine, item))
        # Answers before the state snapshot: asking questions advances
        # ``_query_count``, and reading the state first would compare a
        # checkpoint against a differently-advanced counter.
        answers = _answers(engine)
        checkpoint = sandbox / "checkpoint"
        # Save before the control questions: every query advances
        # ``_query_count``, and the repeat arm has no reason to ask them, so
        # asking first would make an otherwise identical checkpoint differ.
        engine.save(str(checkpoint))
        arms["B_insession"] = {
            "state": _state(engine),
            "matrix": _matrix_stats(engine),
            "answers": answers,
            "controls": [engine.process(q) for q in CONTROL_QUESTIONS],
            "checkpoint_manifest": _manifest(checkpoint),
        }

        # ---- C_full -----------------------------------------------------
        arms["C_full"] = _load_and_ask(checkpoint)

        # ---- D_probe: the probe's current white list --------------------
        probe_only = sandbox / "probe_weights_only"
        probe_only.mkdir(parents=True, exist_ok=True)
        for name in PARAMETER_FILES:
            source = checkpoint / name
            if source.is_file():
                shutil.copy2(source, probe_only / name)
        arms["D_probe"] = _load_and_ask(probe_only)
        arms["D_probe"]["white_list"] = sorted(p.name for p in probe_only.iterdir())
        arms["D_probe"]["excluded"] = ["dictionary.json", "engine_meta.json"]

        # ---- D_vocab: parameters + token addressing only ----------------
        vocab_only = sandbox / "vocab_weights_only"
        vocab_only.mkdir(parents=True, exist_ok=True)
        for name in ("snn.pt", "dictionary.json"):
            source = checkpoint / name
            if source.is_file():
                shutil.copy2(source, vocab_only / name)
        arms["D_vocab"] = _load_and_ask(vocab_only)
        arms["D_vocab"]["white_list"] = sorted(p.name for p in vocab_only.iterdir())
        arms["D_vocab"]["excluded"] = ["engine_meta.json"]

        # ---- G_fact: diagnostic, fact as the reply ----------------------
        fact_engine = _new_engine()
        fact_item = ITEMS[0]
        fact_summary = fact_engine.learn_from_interaction(
            fact_item["statement"], fact_item["object"]
        )
        fact_checkpoint = sandbox / "fact_checkpoint"
        fact_engine.save(str(fact_checkpoint))
        fact_vocab_only = sandbox / "fact_vocab_only"
        fact_vocab_only.mkdir(parents=True, exist_ok=True)
        for name in ("snn.pt", "dictionary.json"):
            source = fact_checkpoint / name
            if source.is_file():
                shutil.copy2(source, fact_vocab_only / name)
        arms["G_fact"] = {
            "subject": fact_item["subject"],
            "fact_reply": fact_item["object"],
            "learn": _summarize_learn(fact_summary),
            "state_after": _state(fact_engine),
            "matrix_after": _matrix_stats(fact_engine),
            "insession_answer": fact_engine.process(fact_item["question"]),
            "full_checkpoint": _load_and_ask(fact_checkpoint),
            "vocab_weights_only": _load_and_ask(fact_vocab_only),
            "status": "diagnostic-only, not an acceptance arm",
        }

        # ---- determinism: identical call sequence, second process -------
        # The comparison must repeat the *whole* sequence (teach + the same
        # queries) or it compares counters and LRU stamps, not learning.
        repeat_engine = _new_engine()
        repeat_trace = [_teach_phatic(repeat_engine, item) for item in ITEMS]
        repeat_answers = _answers(repeat_engine)
        repeat_checkpoint = sandbox / "checkpoint_repeat"
        repeat_engine.save(str(repeat_checkpoint))
        first = {row["name"]: row["sha256"] for row in arms["B_insession"]["checkpoint_manifest"]}
        second = {row["name"]: row["sha256"] for row in _manifest(repeat_checkpoint)}
        differing = sorted(k for k in set(first) | set(second) if first.get(k) != second.get(k))
        meta_first = json.loads((checkpoint / "engine_meta.json").read_text(encoding="utf-8"))
        meta_second = json.loads(
            (repeat_checkpoint / "engine_meta.json").read_text(encoding="utf-8")
        )
        arms["R_repeat"] = {
            "checkpoint_identical": first == second,
            "differing_files": differing,
            "engine_meta_semantically_identical": _meta_diff(meta_first, meta_second) == [],
            "engine_meta_differing_keys": _meta_diff(meta_first, meta_second),
            "answers_identical": repeat_answers == arms["B_insession"]["answers"],
            "matrix_identical": arms["B_insession"]["matrix"] == _matrix_stats(repeat_engine),
            "file_hashes_first": first,
            "file_hashes_second": second,
            "hebbian_delta_first": [row["learn"]["hebbian_delta"] for row in trace],
            "hebbian_delta_second": [row["learn"]["hebbian_delta"] for row in repeat_trace],
            "plasticity_first": [row["learn"]["plasticity"] for row in trace],
            "plasticity_second": [row["learn"]["plasticity"] for row in repeat_trace],
        }
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    rates: Dict[str, Any] = {}
    for name, arm in arms.items():
        answers = arm.get("answers")
        if answers:
            rates[name] = {
                "contains_object": rate(answers, "contains_object"),
                "echo": rate(answers, "echo"),
                "abstain": rate(answers, "abstain"),
                "wrong": rate(answers, "wrong"),
                "empty": rate(answers, "empty"),
            }

    probe_command = "./.venv/bin/python scripts/probe_neural_learning.py"
    baseline = {
        "generated_by": "scripts/diagnose_neural_learning_chain.py",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "purpose": (
            "Phase 0 baseline manifest + Phase 1 call-chain trace for "
            "docs/06-project-management/plans/"
            "ANGELA_NEURAL_LEARNING_CAUSAL_DIAGNOSIS_PLAN_2026-12-05.md"
        ),
        "reproduce": {
            "command": "./.venv/bin/python scripts/diagnose_neural_learning_chain.py",
            "original_probe": probe_command,
            "items": [item["statement"] for item in ITEMS],
            "questions": [item["question"] for item in ITEMS],
            "controls": CONTROL_QUESTIONS,
            "sandbox": "系統臨時目錄 (tempfile.mkdtemp)，結束後刪除；不觸碰生產資料",
            "pin_hash_seed": (
                "PYTHONHASHSEED=0；未固定的兩個 process 之間 GARDEN 回覆文字會變"
                "（實測 0→「沒關係」、1→「對不起」），見 RESULTS §3.2"
            ),
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "torch": _module_version("torch"),
            "numpy": np.__version__,
            "git_head": _git(["rev-parse", "HEAD"]),
            "git_dirty": bool(_git(["status", "--porcelain"])),
            "device": "recorded per arm in state_diff",
        },
        "arms": arms,
        "rates": rates,
        "seconds": round(time.time() - started, 1),
        "status": "OBSERVED",
    }

    state_diff = {
        "generated_at": baseline["generated_at"],
        "teach_trace": trace,
        "arm_state_deltas": {
            name: arm.get("state") or arm.get("state_after_load") for name, arm in arms.items()
        },
        "white_list_rationale": {
            "snn.pt (and the .npz/.json mirrors written by _save_checkpoint)": (
                "参数：SNN 权重矩阵 + key registry"
            ),
            "dictionary.json": "词表寻址：token key -> surface form（解码必需，不含三元组记录）",
            "engine_meta.json": (
                "文字 store：templates / learned_recall / reflex_patterns —— "
                "属于记忆，不属于参数"
            ),
        },
        "status": "OBSERVED",
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    baseline_path = output_dir / "neural_learning_causal_baseline.json"
    diff_path = output_dir / "neural_learning_state_diff.json"
    baseline_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    diff_path.write_text(json.dumps(state_diff, ensure_ascii=False, indent=2), encoding="utf-8")
    baseline["written"] = [str(baseline_path), str(diff_path)]
    return baseline


def _module_version(name: str) -> Optional[str]:
    try:
        module = __import__(name)
    except ImportError:
        return None
    return str(getattr(module, "__version__", "unknown"))


def _git(args: List[str]) -> Optional[str]:
    try:
        out = subprocess.run(
            ["git", *args], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def main() -> int:
    parser = argparse.ArgumentParser(description="GARDEN learning-chain diagnosis (read-only)")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    result = run(args.output_dir)
    print("=" * 78)
    print("NEURAL LEARNING CHAIN DIAGNOSIS — arms, answers, rates")
    print("=" * 78)
    for name in ("A_cold", "B_insession", "C_full", "D_probe", "D_vocab"):
        arm = result["arms"].get(name, {})
        print(f"  {name:<12} answers={arm.get('answers')}")
        print(f"  {'':<12} rates={result['rates'].get(name)}")
    fact = result["arms"]["G_fact"]
    print(f"  G_fact       in-session={fact['insession_answer']!r}")
    print(f"  {'':<12} full-ckpt={fact['full_checkpoint']['answers']}")
    print(f"  {'':<12} vocab-only={fact['vocab_weights_only']['answers']}")
    print(f"  D_probe loaded dictionary entries: {result['arms']['D_probe']['state_after_load']}")
    print(f"  repeat checkpoint identical: {result['arms']['R_repeat']['checkpoint_identical']}")
    print(
        f"  plasticity: {result['arms']['R_repeat']['plasticity_first']} vs "
        f"{result['arms']['R_repeat']['plasticity_second']}"
    )
    print("-" * 78)
    print(f"  json -> {args.output_dir / 'neural_learning_causal_baseline.json'}")
    print(f"  json -> {args.output_dir / 'neural_learning_state_diff.json'}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
