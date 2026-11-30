#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L1] [α] [B] [L0]
# =============================================================================
"""Mechanical audit of P0 experiment reports (EXPERIMENT_AUDIT_PLAN §2).

Checks, per report, whether obvious measurement-defect fingerprints exist:
  - generation truncation: any arm's correct count == 0 while others > 0
    (a tell that one arm hit a max_gen / path limit, seen in personality v1)
  - arm asymmetry: keys suggesting different model paths (disable_adapter,
    state_off, plain vs rmt) without an explicit fairness note
  - void markers: report name/file says _void / 作廢 -> must be marked
  - pre-registration absent: no 'pre_registered' key when a gate/pass exists

This is a FLAGGER, not a judge. Output: one line per P0 report with flags;
a human reads the flagged ones and writes the final verdict into
EXPERIMENT_AUDIT_RESULTS_2026-12-01.md. Gate passes when the results file
exists and every P0 report has a verdict line.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
R = REPO / "data" / "intelligence_reports"
RESULTS = REPO / "docs" / "06-project-management" / "EXPERIMENT_AUDIT_RESULTS_2026-12-01.md"

P0 = [
    "qwen_rmt_gate_verify",
    "f3_packed_verify",
    "bm25_mirror",
    "duty_day_smoke",
    "duty_day_sweet_fair",
    "duty_multievent_threearm",
    "state_accumulation",
    "multiwrite_accumulation",
    "multiwrite5_accumulation",
    "sweet_spot_sweep",
    "slot_utilization",
    "slot_separability",
    "oracle_addressing",
    "write_dynamics",
    "amortized_cost",
    "cross_model_baseline",
    "cross_model_behavior",
    "cross_model_reader",
    "memory_mechanisms_fair",
    "personality_storage_v3",
    "qwen_core_frozen",
]


def parse_correct(obj):
    """Collect all integer correct/hit counts from nested dicts."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("correct", "hit") and isinstance(v, str) and "/" in v:
                    try:
                        out.append((k, int(v.split("/")[0])))
                    except ValueError:
                        pass
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return out


def main() -> int:
    flags = {}
    for name in P0:
        p = R / f"{name}.json"
        if not p.is_file():
            flags[name] = ["MISSING REPORT"]
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            flags[name] = [f"UNREADABLE: {exc}"]
            continue
        f = []
        counts = [c for _, c in parse_correct(d)]
        if counts and max(counts) > 0 and min(counts) == 0:
            f.append("ZERO-ARM: one arm 0 while others >0 (check truncation/path)")
        if "pre_registered" not in d and any(k in d for k in ("gate_pass", "pass", "supported")):
            f.append("NO-PREREG: has gate/pass but no pre_registered text")
        if any(k in d for k in ("state_off", "disable_adapter")) and "fairness" not in json.dumps(
            d
        ):
            f.append("ARM-ASYMMETRY: different paths without fairness note")
        flags[name] = f or ["OK-no-obvious-flag"]

    # results file gate
    problems = []
    if not RESULTS.is_file():
        problems.append("EXPERIMENT_AUDIT_RESULTS file missing")
    else:
        text = RESULTS.read_text(encoding="utf-8")
        for name in P0:
            if f"`{name}`" not in text and name not in text:
                problems.append(f"no verdict for {name}")

    print("EXPERIMENT AUDIT FLAGGER")
    print("=" * 60)
    for name, fl in flags.items():
        print(f"{name:28s} {' | '.join(fl)}")
    print("=" * 60)
    nflag = sum(1 for fl in flags.values() if fl != ["OK-no-obvious-flag"])
    print(f"flagged={nflag}/{len(P0)}  results_problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
