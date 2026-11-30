#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Summarize RMT vs LRT cost from EXISTING measurements (no new run).

GPT priority #3: compare state establish/read/update/sequence/latency for the
two internal-state routes. All numbers come from already-recorded reports;
this script only assembles them and states what each does/doesn't prove.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
R = REPO / "data" / "intelligence_reports"


def load(name):
    p = R / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def main() -> int:
    fair = load("memory_mechanisms_fair")
    amort = load("amortized_cost")
    lrt = load("lrt_feasibility")
    lrt2 = load("lrt_v2_accumulation")
    mech = fair.get("mechanisms", {})
    rmt = mech.get("C_internal_state", {})
    ctx = mech.get("A_full_context", {})

    table = {
        "RMT_full_context": {
            "model_seq_tokens": ctx.get("mean_model_seq_tokens"),
            "latency_s": ctx.get("mean_latency_s"),
            "correct": ctx.get("correct"),
        },
        "RMT_internal_state": {
            "model_seq_tokens": rmt.get("mean_model_seq_tokens"),
            "latency_s": rmt.get("mean_latency_s"),
            "correct": rmt.get("correct"),
            "C_write_s": amort.get("mean_C_write_s"),
            "C_read_s": amort.get("mean_C_read_s"),
            "crossover_reuses": amort.get("crossover_reuse_N"),
        },
        "LRT_no_retrain": {
            "model_seq_tokens": lrt.get("mean_model_seq_tokens", {}),
            "correct_RMT": (lrt.get("correct") or {}).get("RMT"),
            "correct_LRT": (lrt.get("correct") or {}).get("LRT_hidden"),
            "note": "raw hidden reuse, 0/30 -> needs training (LRT paper)",
        },
        "LRT_v2_trained": {
            "question_seq_tokens": lrt2.get("mean_question_seq_tokens"),
            "correct": lrt2.get("correct"),
            "note": "valid only if the fixed probe actually carries latent across writes",
        },
    }
    caveats = [
        "token savings != total cost: RMT internal state has SHORTER prompt but "
        "LONGER model sequence (64 memory tokens per forward) -> higher latency",
        "amortization crossover ~7.9 reuses: single-use RMT is MORE expensive "
        "than external summary; reusable state becomes cheaper after ~8 uses",
        "LRT question seq 11.5 tokens (no memory tokens) is a real cost advantage, "
        "BUT correctness must be verified with the corrected probe before claiming it",
        "E1b measured compute only (no answer quality); E1 measured quality but not "
        "amortized cost -- together they give the honest picture",
    ]
    print(json.dumps({"table": table, "caveats": caveats}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
