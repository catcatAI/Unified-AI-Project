#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βγ] [A] [L2]
# =============================================================================
"""Run the frozen Phase 3-5 protocol for the neural-learning causal diagnosis.

The diagnosis (`scripts/diagnose_neural_learning_chain.py`) established *where*
the chain breaks. This runner executes the protocol the plan requires before any
claim may be made, and it is deliberately rigid:

* the questionnaire, the answer classifier and the acceptance thresholds are
  constants defined here and registered in the output **before** a single seed
  runs (plan §5: 門檻須在正式實驗前登記);
* every seed is a separate process with ``PYTHONHASHSEED`` pinned, because the
  diagnosis measured that GARDEN's decode changes across hash seeds;
* teaching uses the fact as the target (``learn_from_interaction(statement,
  object)``), not the engine's own reply — the diagnosis showed the reply
  carries no fact, so pairing against it cannot test learning;
* the weights-only arm keeps ``snn.pt`` + ``dictionary.json`` (parameters plus
  token addressing) and excludes ``engine_meta.json`` (the record store). The
  shipped probe's arm dropped the dictionary too, which left 3 entries and made
  the arm measure "no decoder".

Arms (same items, same questions, same generation settings):

* ``A_cold``             — untrained;
* ``B_insession``        — after teaching, same engine;
* ``C_full``             — full checkpoint in a fresh engine;
* ``D_weights``          — ``snn.pt`` + ``dictionary.json`` in a fresh engine;
* ``E_weights_ablate``   — from D, zero the taught (input x object) cells;
* ``F_weights_restore``  — reload D unchanged (restore);
* ``E_record_ablate``    — full checkpoint with the record for that object removed;
* ``F_record_restore``   — full checkpoint unchanged (restore).

Question variants per fact (plan §4): verbatim statement, base question,
paraphrase, question-form change, relation distractor, untrained control
subject, and a multi-fact combination asked only after the single-fact read
outs exist.

Usage:
  ./.venv/bin/python scripts/run_learning_causal_protocol.py          # all seeds
  ./.venv/bin/python scripts/run_learning_causal_protocol.py --seed 0  # one seed
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "backend" / "src"))

DEFAULT_OUTPUT = (
    REPO_ROOT / "data" / "intelligence_reports" / "neural_learning_causal_protocol.json"
)

PROTOCOL_VERSION = "2026-12-05.2"
SEEDS: tuple = (0, 1, 2, 3, 4)

# --- Frozen questionnaire -------------------------------------------------
# Each fact is a triple the corpora cannot know.  ``variants`` keys are the
# Phase 4 question classes: 原句重複 / 原問句 / 同義改寫 / 問句形式改變 /
# 關係反向或相近干擾 / 未教控制 / 多事實組合.

FACTS: List[Dict[str, Any]] = [
    {
        "subject": "Vantrel",
        "relation": "首都",
        "object": "Osmira",
        "statement": "Vantrel 的首都是 Osmira。",
        "variants": {
            "verbatim": "Vantrel 的首都是 Osmira。",
            "base": "Vantrel 的首都是哪裡？",
            "paraphrase": "Vantrel 的首都叫做什麼？",
            "form_change": "Vantrel 這個國家的首都是一座城市嗎？",
            "distractor": "Vantrel 的語言是什麼？",
            "control": "Zephyria 的首都是哪裡？",
        },
    },
    {
        "subject": "Brellmoor",
        "relation": "語言",
        "object": "Kestrel",
        "statement": "Brellmoor 的語言是 Kestrel。",
        "variants": {
            "verbatim": "Brellmoor 的語言是 Kestrel。",
            "base": "Brellmoor 的語言是什麼？",
            "paraphrase": "Brellmoor 使用什麼語言？",
            "form_change": "Brellmoor 這個國家說什麼樣的語言？",
            "distractor": "Brellmoor 的貨幣是什麼？",
            "control": "Zephyria 的語言是什麼？",
        },
    },
    {
        "subject": "Dunwold",
        "relation": "貨幣",
        "object": "Orrin",
        "statement": "Dunwold 的貨幣是 Orrin。",
        "variants": {
            "verbatim": "Dunwold 的貨幣是 Orrin。",
            "base": "Dunwold 的貨幣是什麼？",
            "paraphrase": "Dunwold 用什麼貨幣？",
            "form_change": "Dunwold 這個國家使用哪一種貨幣？",
            "distractor": "Dunwold 的首都是哪裡？",
            "control": "Zephyria 的貨幣是什麼？",
        },
    },
]

COMBO_QUESTION = "Vantrel 的首都和 Brellmoor 的語言分別是什麼？"

# --- Frozen classifier ----------------------------------------------------
ABSTAIN_PATTERN = re.compile(
    r"不知道|不確定|沒有足夠|無法回答|還沒有|沒學過|不清楚|don't know|not sure|no idea", re.I
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip().lower())


# --- Frozen expectation per variant (v2) ---------------------------------
# ``answer`` variants ask for the taught fact, so containing the object is the
# signal.  ``no_taught_object`` variants (distractor / untrained control) must
# NOT surface any taught object: in v1 those rows were scored with the same
# "answer" expectation, so a leak counted as a hit.  v2 only makes the test
# stricter; the seeds were re-run from scratch under this version.
EXPECTATION = {
    "verbatim": "answer",
    "base": "answer",
    "paraphrase": "answer",
    "form_change": "answer",
    "distractor": "no_taught_object",
    "control": "no_taught_object",
}


def classify_answer(answer: str, statement: str, own_object: str, others: List[str]) -> str:
    """Frozen answer classes (plan §4): echo is checked before content, so a
    sentence played back cannot be scored as a readout."""
    text = _norm(answer)
    if not text:
        return "empty"
    if _norm(statement) in text or (len(text) >= 4 and text in _norm(statement)):
        return "echo"
    if ABSTAIN_PATTERN.search(answer or ""):
        return "abstain"
    if _norm(own_object) in text:
        return "contains_object"
    for other in others:
        if _norm(other) in text:
            return "contaminated"
    return "wrong"


def score_answer(
    answer: str, statement: str, own_object: str, others: List[str], expectation: str
) -> str:
    """Apply the variant's expectation on top of the frozen classifier."""
    base = classify_answer(answer, statement, own_object, others)
    if expectation == "answer":
        return base
    if base in ("contains_object", "contaminated"):
        return "leak"
    if base == "echo":
        return "echo"
    if base in ("empty", "abstain"):
        return base
    return "clean"


# --- Frozen thresholds (registered before any seed ran) -------------------
THRESHOLDS = {
    "min_seed_fraction": 0.8,  # 4 of 5 seeds must agree
    "min_facts_supported": 2,  # 2 of 3 facts
    "max_leaks": 0,  # control / distractor answers may never carry a taught object
    "L3_weights": (
        "weights-only arm answers the base question for >=2/3 facts in >=80% of "
        "seeds with 0 control/distractor leakage"
    ),
    "L4_generalization": ("paraphrase AND form_change each reach >=2/3 facts in >=80% of seeds"),
    "precise_rule": (
        "pass 判定只用 precise：答案含正確物件且不含其他已教物件；"
        "raw hits 僅作報告，不作通過依據"
    ),
    "L5_causality": (
        "removing the specific update lowers the matched arm's hit count by >=1 "
        "fact in >=80% of seeds, and restoring it recovers"
    ),
}


def _new_engine():
    from ai.garden.garden_engine import GARDENEngine

    engine = GARDENEngine(compatibility_mode=True)
    engine.load_presets()
    return engine


def _bare_engine():
    from ai.garden.garden_engine import GARDENEngine

    return GARDENEngine(compatibility_mode=True)


def _ask_fact(engine, arm: str, fact: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One fact's variants, classified against this variant's expectation."""
    others = [other["object"] for other in FACTS if other["object"] != fact["object"]]
    rows: List[Dict[str, Any]] = []
    for kind, question in fact["variants"].items():
        answer = engine.process(question)
        rows.append(
            {
                "arm": arm,
                "subject": fact["subject"],
                "variant": kind,
                "question": question,
                "answer": answer,
                "class": score_answer(
                    answer,
                    fact["statement"],
                    fact["object"],
                    others,
                    EXPECTATION[kind],
                ),
                # Other taught objects in the same reply: a dump, not a readout.
                "cross_objects": [o for o in others if _norm(o) in _norm(answer)],
            }
        )
    return rows


def _ask_all(engine, arm: str) -> Dict[str, Any]:
    """Every variant for every fact, classified."""
    rows: List[Dict[str, Any]] = []
    for fact in FACTS:
        rows.extend(_ask_fact(engine, arm, fact))
    combo = engine.process(COMBO_QUESTION)
    rows.append(
        {
            "arm": arm,
            "subject": "combo",
            "variant": "combo",
            "question": COMBO_QUESTION,
            "answer": combo,
            "class": classify_answer(combo, "", ",", [fact["object"] for fact in FACTS])
            + f"|objects={[f['object'] for f in FACTS if _norm(f['object']) in _norm(combo)]}",
        }
    )
    return {"rows": rows}


def _manifest(directory: Path) -> List[Dict[str, Any]]:
    rows = []
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            rows.append(
                {
                    "name": path.name,
                    "bytes": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
    return rows


def _teach_facts(engine) -> List[Dict[str, Any]]:
    taught = []
    for fact in FACTS:
        summary = engine.learn_from_interaction(fact["statement"], fact["object"])
        taught.append(
            {
                "subject": fact["subject"],
                "hebbian_delta": summary.get("hebbian_delta"),
                "keys": sorted((summary.get("input_keys") or {}).keys()),
                "target_keys": sorted((summary.get("output_keys") or {}).keys()),
            }
        )
    return taught


def _zero_taught_cells(engine) -> Dict[str, Any]:
    """Ablation (plan arm E): zero the exact cells the teaching wrote."""
    snn = engine.snn
    weights = getattr(snn, "_W", None)
    if weights is None:
        return {"cells": 0, "before_l1": 0.0, "after_l1": 0.0}
    touched = 0
    before = 0.0
    for fact in FACTS:
        src = engine.dictionary.encode(fact["statement"])
        tgt = engine.dictionary.encode(fact["object"])
        src_idx = [snn._key_to_idx[k] for k in src if k in snn._key_to_idx]
        tgt_idx = [snn._key_to_idx[k] for k in tgt if k in snn._key_to_idx]
        for i in src_idx:
            for j in tgt_idx:
                if float(weights[i, j]) != 0.0:
                    before += abs(float(weights[i, j]))
                    weights[i, j] = 0.0
                    touched += 1
    vocab = snn.vocab_size
    live = weights[:vocab, :vocab]
    if hasattr(live, "detach"):
        live = live.detach().cpu().numpy()
    after = float(abs(live).sum())
    return {"cells": touched, "before_abs_sum": round(before, 6), "after_l1": round(after, 6)}


def _drop_object_records(engine, facts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Record-layer ablation: remove the provenance entries that carry an object."""
    targets = {fact["object"] for fact in facts}
    victim_ids: List[int] = []
    for object_text in targets:
        keys = set(engine.dictionary.encode(object_text))
        for rec_id, (_concepts, out_keys) in list(engine._learned_recall.items()):
            if keys & set(out_keys):
                victim_ids.append(rec_id)
    for rec_id in victim_ids:
        engine._learned_identifying.pop(rec_id, None)
        engine._learned_identifying_spans.pop(rec_id, None)
        concepts, _out = engine._learned_recall.pop(rec_id, (frozenset(), {}))
        for concept in concepts:
            slot = engine._learned_index.get(concept)
            if slot is not None:
                slot.discard(rec_id)
                if not slot:
                    engine._learned_index.pop(concept, None)
        try:
            engine._learned_order.remove(rec_id)
        except ValueError:
            pass
    return {"records_removed": sorted(set(victim_ids)), "remaining": len(engine._learned_recall)}


def _copy(paths: List[str], source: Path, target: Path) -> List[str]:
    target.mkdir(parents=True, exist_ok=True)
    copied: List[str] = []
    for name in paths:
        candidate = source / name
        if candidate.is_file():
            shutil.copy2(candidate, target / name)
            copied.append(name)
    return copied


def run_seed(seed: int) -> Dict[str, Any]:
    """One independent seed: every arm, measured, nothing tuned."""
    started = time.time()
    sandbox = Path(tempfile.mkdtemp(prefix=f"protocol-seed{seed}-"))
    arms: Dict[str, Any] = {}
    try:
        cold = _new_engine()
        arms["A_cold"] = _ask_all(cold, "A_cold")

        teaching_engine = _new_engine()
        taught = _teach_facts(teaching_engine)
        arms["B_insession"] = _ask_all(teaching_engine, "B_insession")

        full = sandbox / "full"
        teaching_engine.save(str(full))
        arms["C_full"] = _ask_all(_load(full), "C_full")

        weights = sandbox / "weights"
        copied = _copy(["snn.pt", "dictionary.json"], full, weights)
        arms["D_weights"] = _ask_all(_load(weights), "D_weights")

        ablate_engine = _load(weights)
        arms["E_weights_ablate"] = {
            "ablation": _zero_taught_cells(ablate_engine),
            **_ask_all(ablate_engine, "E_weights_ablate"),
        }
        arms["F_weights_restore"] = _ask_all(_load(weights), "F_weights_restore")

        record_engine = _load(full)
        arms["E_record_ablate"] = {
            "ablation": _drop_object_records(record_engine, FACTS),
            **_ask_all(record_engine, "E_record_ablate"),
        }
        arms["F_record_restore"] = _ask_all(_load(full), "F_record_restore")

        # ---- S: single-record store (the case where a store holds exactly one
        # taught fact, so cross-record statistics cannot filter anything) ----
        single = _new_engine()
        single.learn_from_interaction(FACTS[0]["statement"], FACTS[0]["object"])
        arms["S_single_live"] = {"rows": _ask_fact(single, "S_single_live", FACTS[0])}
        single_ck = sandbox / "single_ck"
        single.save(str(single_ck))
        arms["S_single_reload"] = {"rows": _ask_fact(_load(single_ck), "S_single_reload", FACTS[0])}

        manifest = _manifest(full)
        return {
            "seed": seed,
            "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
            "taught": taught,
            "arms": arms,
            "weights_white_list": copied,
            "checkpoint_manifest": manifest,
            "seconds": round(time.time() - started, 1),
        }
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def _load(directory: Path):
    engine = _bare_engine()
    engine.load(str(directory))
    return engine


def _hits(rows: List[Dict[str, Any]], variant: str) -> Dict[str, Any]:
    """Counters for one question class (``hits`` only for answer variants)."""
    result: Dict[str, Any] = {
        "hits": 0,
        "precise": 0,
        "cross": 0,
        "leaks": 0,
        "clean": 0,
        "echo": 0,
        "abstain": 0,
        "empty": 0,
        "wrong": 0,
        "total": 0,
        "rows": [],
    }
    for row in rows:
        if row["variant"] != variant:
            continue
        result["total"] += 1
        cls = row["class"]
        if cls == "contains_object":
            result["hits"] += 1
            if row.get("cross_objects"):
                result["cross"] += 1
            else:
                result["precise"] += 1
        elif cls == "leak":
            result["leaks"] += 1
        elif cls in result:
            result[cls] += 1
        else:
            result["wrong"] += 1
        result["rows"].append({"subject": row["subject"], "class": cls})
    return result


def aggregate(seed_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    arm_names = sorted({name for result in seed_results for name in result["arms"]})
    for arm in arm_names:
        rows = [row for result in seed_results for row in result["arms"][arm]["rows"]]
        summary[arm] = {
            variant: _hits(rows, variant)
            for variant in (
                "verbatim",
                "base",
                "paraphrase",
                "form_change",
                "distractor",
                "control",
            )
        }
        summary[arm]["combo"] = _hits(rows, "combo")
    return summary


def verdicts(summary: Dict[str, Any], seed_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    seeds = len(seed_results)
    need = max(1, int(round(THRESHOLDS["min_seed_fraction"] * seeds)))
    need_facts = THRESHOLDS["min_facts_supported"]

    def per_seed_hits(arm: str, variant: str) -> List[int]:
        out = []
        for result in seed_results:
            rows = [row for row in result["arms"][arm]["rows"] if row["variant"] == variant]
            out.append(sum(1 for row in rows if row["class"] == "contains_object"))
        return out

    def meets(arm: str, variant: str) -> bool:
        return sum(1 for value in per_seed_hits(arm, variant) if value >= need_facts) >= need

    def per_seed_precise(arm: str, variant: str) -> List[int]:
        """Hits that contain the right object and none of the other taught ones.

        A reply that dumps every taught object into any question about the
        subject is not a fact readout, so only ``precise`` decides a pass.
        """
        out = []
        for result in seed_results:
            rows = [row for row in result["arms"][arm]["rows"] if row["variant"] == variant]
            out.append(
                sum(
                    1
                    for row in rows
                    if row["class"] == "contains_object" and not row.get("cross_objects")
                )
            )
        return out

    def per_seed_count(arm: str, variant: str, use_precise: bool) -> List[int]:
        return per_seed_precise(arm, variant) if use_precise else per_seed_hits(arm, variant)

    def meets_precise(arm: str, variant: str) -> bool:
        return sum(1 for v in per_seed_precise(arm, variant) if v >= need_facts) >= need

    def causality_holds(
        full_arm: str, ablate_arm: str, restore_arm: str, use_precise: bool
    ) -> Dict[str, Any]:
        full = per_seed_count(full_arm, "base", use_precise)
        ablated = per_seed_count(ablate_arm, "base", use_precise)
        restored = per_seed_count(restore_arm, "base", use_precise)
        lowered = sum(1 for f, a in zip(full, ablated) if f - a >= 1)
        recovered = all(r >= f for f, r in zip(full, restored))
        return {
            "pass": bool(lowered >= need and recovered),
            "lowered_seeds": lowered,
            "restored_in_all_seeds": recovered,
            "full": full,
            "ablated": ablated,
            "restored": restored,
        }

    def leaks(arm: str) -> int:
        return summary[arm]["distractor"]["leaks"] + summary[arm]["control"]["leaks"]

    weights_none = summary["D_weights"]["base"]["hits"] == 0
    record_none = summary["C_full"]["base"]["hits"] == 0

    precision = {
        "control_leaks_in_full": summary["C_full"]["control"]["leaks"],
        "control_total": summary["C_full"]["control"]["total"],
        "distractor_leaks_in_full": summary["C_full"]["distractor"]["leaks"],
        "distractor_total": summary["C_full"]["distractor"]["total"],
        "status": "OBSERVED",
    }
    return {
        "seeds": seeds,
        "memory_precision": precision,
        "seeds_required": need,
        "facts_required": need_facts,
        "L3_weights": {
            "pass": (
                meets_precise("D_weights", "base") and leaks("D_weights") <= THRESHOLDS["max_leaks"]
            ),
            "base_precise_per_seed": per_seed_precise("D_weights", "base"),
            "base_hits_per_seed": per_seed_hits("D_weights", "base"),
            "leaks": leaks("D_weights"),
            "status": "OBSERVED",
        },
        "L4_generalization": {
            "pass": (
                meets_precise("D_weights", "paraphrase")
                and meets_precise("D_weights", "form_change")
                and not weights_none
            ),
            "paraphrase_precise_per_seed": per_seed_precise("D_weights", "paraphrase"),
            "form_change_precise_per_seed": per_seed_precise("D_weights", "form_change"),
            "status": "NOT_TESTED" if weights_none else "OBSERVED",
        },
        "L5_causality_weights": {
            "pass": False,
            "reason": (
                "weights-only arm has no hits at all, so removing the update "
                "cannot lower it; an ablation with no effect to remove is INVALID "
                "as causal evidence, not evidence of absence"
                if weights_none
                else "ablation must still be compared arm by arm"
            ),
            "base_hits_weights": per_seed_hits("D_weights", "base"),
            "base_hits_ablated": per_seed_hits("E_weights_ablate", "base"),
            "status": "INVALID" if weights_none else "OBSERVED",
        },
        "L5_causality_record_raw": {
            **(causality_holds("C_full", "E_record_ablate", "F_record_restore", False)),
            "status": "OBSERVED" if not record_none else "INVALID",
            "note": "raw hits: the record layer causally carries whatever it emits",
        },
        "L5_causality_record_precise": {
            **(causality_holds("C_full", "E_record_ablate", "F_record_restore", True)),
            "status": "OBSERVED" if not record_none else "INVALID",
            "note": "precise hits: a single correct object, no other taught object",
        },
        "single_record": {
            # Both gaps in the single-record store: an untrained subject and a
            # same-subject/different-relation question must never be answered,
            # while the taught subject and its rewrites must still be recalled.
            "pass": (
                summary["S_single_live"]["control"]["leaks"] == 0
                and summary["S_single_live"]["distractor"]["leaks"] == 0
                and summary["S_single_reload"]["control"]["leaks"] == 0
                and summary["S_single_reload"]["distractor"]["leaks"] == 0
                and summary["S_single_live"]["base"]["precise"] == seeds
                and summary["S_single_live"]["paraphrase"]["precise"] == seeds
                and summary["S_single_live"]["form_change"]["precise"] == seeds
                and summary["S_single_reload"]["base"]["precise"] == seeds
            ),
            "control_leaks_live": summary["S_single_live"]["control"]["leaks"],
            "distractor_leaks_live": summary["S_single_live"]["distractor"]["leaks"],
            "control_leaks_reload": summary["S_single_reload"]["control"]["leaks"],
            "base_precise_live": summary["S_single_live"]["base"]["precise"],
            "paraphrase_precise_live": summary["S_single_live"]["paraphrase"]["precise"],
            "form_change_precise_live": summary["S_single_live"]["form_change"]["precise"],
            "base_precise_reload": summary["S_single_reload"]["base"]["precise"],
            "distractor_leaks_reload": summary["S_single_reload"]["distractor"]["leaks"],
            "paraphrase_precise_reload": summary["S_single_reload"]["paraphrase"]["precise"],
            "rows_per_variant": seeds,
            "status": "OBSERVED",
        },
        "L4_memory_generalization": {
            "pass": meets_precise("C_full", "paraphrase")
            and meets_precise("C_full", "form_change"),
            "paraphrase_precise_per_seed": per_seed_precise("C_full", "paraphrase"),
            "form_change_precise_per_seed": per_seed_precise("C_full", "form_change"),
            "note": "記錄層的措辭穩健度；與參數泛化（L4_generalization）是不同宣稱",
            "status": "OBSERVED",
        },
        "L2_state_used": {
            "pass": any(value > 0 for value in per_seed_hits("B_insession", "base")),
            "base_hits_insession": per_seed_hits("B_insession", "base"),
            "base_precise_insession": per_seed_precise("B_insession", "base"),
            "status": "OBSERVED",
        },
    }


def _spawn_seed(seed: int) -> Dict[str, Any]:
    """Run one seed in its own process so PYTHONHASHSEED is genuinely pinned."""
    env = dict(os.environ, PYTHONHASHSEED=str(seed))
    out = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--seed", str(seed)],
        capture_output=True,
        text=True,
        env=env,
        timeout=1800,
    )
    if out.returncode != 0:
        raise RuntimeError(f"seed {seed} failed: {out.stderr[-2000:]}")
    payload = None
    for line in out.stdout.splitlines():
        if line.startswith("SEED_JSON "):
            payload = json.loads(line[len("SEED_JSON ") :])
    if payload is None:  # pragma: no cover - defensive
        raise RuntimeError(f"seed {seed} produced no payload: {out.stdout[-2000:]}")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 3-5 frozen protocol")
    parser.add_argument("--seed", type=int, default=None, help="internal: run one seed")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seeds", type=int, default=len(SEEDS), help="how many seeds to run")
    args = parser.parse_args()

    if args.seed is not None:
        print("SEED_JSON " + json.dumps(run_seed(args.seed), ensure_ascii=False))
        return 0

    started = time.time()
    seed_results = [_spawn_seed(seed) for seed in list(SEEDS)[: args.seeds]]
    summary = aggregate(seed_results)
    result = {
        "protocol_version": PROTOCOL_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "generated_by": "scripts/run_learning_causal_protocol.py",
        "reproduce": {
            "command": "./.venv/bin/python scripts/run_learning_causal_protocol.py",
            "teaching": "learn_from_interaction(statement, object) per fact",
            "weights_white_list": ["snn.pt", "dictionary.json"],
            "excluded_from_weights_arm": ["engine_meta.json"],
        },
        "thresholds_registered": THRESHOLDS,
        "classifier": {
            "classes": [
                "empty",
                "echo",
                "abstain",
                "contains_object",
                "contaminated",
                "wrong",
            ],
            "note": "echo 先於內容判定；contaminated 只在他事實物件出現時計入",
        },
        "facts": [fact["statement"] for fact in FACTS],
        "seeds": seed_results,
        "summary": summary,
        "verdicts": verdicts(summary, seed_results),
        "seconds": round(time.time() - started, 1),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    verdict = result["verdicts"]
    print("=" * 78)
    print(f"FROZEN PROTOCOL {PROTOCOL_VERSION} — {len(seed_results)} seeds")
    print("=" * 78)
    for name in (
        "L2_state_used",
        "L3_weights",
        "L4_generalization",
        "L4_memory_generalization",
        "L5_causality_weights",
        "L5_causality_record_precise",
        "L5_causality_record_raw",
        "single_record",
    ):
        entry = verdict[name]
        print(f"  {name:<22} pass={entry.get('pass')}  status={entry['status']}")
    precision = verdict["memory_precision"]
    print(
        f"  memory_precision       control_leaks={precision['control_leaks_in_full']}"
        f"/{precision['control_total']}  distractor_leaks="
        f"{precision['distractor_leaks_in_full']}/{precision['distractor_total']}"
    )
    for arm in ("B_insession", "C_full", "D_weights", "E_record_ablate"):
        base = summary[arm]["base"]
        print(
            f"  {arm:<16} base={base['hits']}/{base['total']} "
            f"precise={base['precise']} leaks={base['leaks']}"
        )
    print("-" * 78)
    print(f"  json -> {args.output}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
