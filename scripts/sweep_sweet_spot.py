#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Map the training sweet spot as a SURFACE, not a single point.

Pre-registered in DUTY_LIFE_PLAN §22 (before running). Fixed: gate adapter init,
steps=200, sessions=3000, batch=1, max-len=96, lr=1e-4, synthetic=0.5, cpu.
Sweeps only two factors: facts-per-session {2,3,4,5} x packed {False,True}.
Each cell: train -> probe_state_accumulation (seed 20261206). Sweet spot =
max(min(coexist, override)); coexist=(R2+R4)/2, override=CORR; ties -> fewer facts.
No threshold changes, no extra cells after seeing numbers.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--base-adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "sweet_spot_sweep.json")
    )
    args = p.parse_args()

    py = REPO / ".venv" / "bin" / "python"
    cells = []
    began = time.time()
    for packed in (False, True):
        for facts in (2, 3, 4, 5):
            tag = f"f{facts}_{'packed' if packed else 'sep'}"
            adapter = REPO / "data" / "artifacts" / "sweep" / tag
            report = REPO / "data" / "intelligence_reports" / "sweep" / f"{tag}.json"
            train_cmd = [
                str(py),
                "-u",
                str(REPO / "scripts" / "train_multiwrite.py"),
                "--sessions",
                "3000",
                "--steps",
                "200",
                "--batch",
                "1",
                "--memory",
                "32",
                "--max-len",
                "96",
                "--lr",
                "1e-4",
                "--device",
                "cpu",
                "--synthetic-ratio",
                "0.5",
                "--facts-per-session",
                str(facts),
                "--save-every",
                "0",
                "--init-adapter",
                args.base_adapter,
                "--save-dir",
                str(REPO / "data" / "models" / "sweep" / tag),
                "--adapter-dir",
                str(adapter),
                "--out",
                str(REPO / "data" / "intelligence_reports" / "sweep" / f"{tag}_train.json"),
            ]
            if packed:
                train_cmd.append("--packed")
            print(f"\n=== cell {tag} ===", flush=True)
            tr = subprocess.run(train_cmd, cwd=str(REPO), capture_output=True, text=True)
            if tr.returncode != 0:
                print(f"TRAIN FAILED {tag}: {tr.stderr[-800:]}", flush=True)
                cells.append(
                    {"cell": tag, "facts": facts, "packed": packed, "error": tr.stderr[-300:]}
                )
                continue
            probe_cmd = [
                str(py),
                "-u",
                str(REPO / "scripts" / "probe_state_accumulation.py"),
                "--adapter",
                str(adapter / "adapter.pt"),
                "--samples",
                "30",
                "--device",
                "cpu",
                "--out",
                str(report),
            ]
            pr = subprocess.run(probe_cmd, cwd=str(REPO), capture_output=True, text=True)
            if pr.returncode != 0:
                print(f"PROBE FAILED {tag}: {pr.stderr[-800:]}", flush=True)
                cells.append(
                    {"cell": tag, "facts": facts, "packed": packed, "error": pr.stderr[-300:]}
                )
                continue
            d = json.loads(report.read_text(encoding="utf-8"))
            arms = d["arms"]
            r1 = int(arms["R1"]["hit"].split("/")[0])
            r2 = int(arms["R2"]["hit"].split("/")[0])
            r4 = int(arms["R4"]["hit"].split("/")[0])
            corr = int(arms["CORR"]["hit"].split("/")[0])
            coexist = (r2 + r4) / 2.0
            balanced = min(coexist, corr)
            cell = {
                "cell": tag,
                "facts": facts,
                "packed": packed,
                "R1": r1,
                "R2": r2,
                "R4": r4,
                "CORR": corr,
                "coexist_avg": round(coexist, 1),
                "override": corr,
                "balanced": round(balanced, 1),
                "out_of_set_R4": arms["R4"]["answer_outside_taught_set"],
            }
            cells.append(cell)
            print(json.dumps(cell), flush=True)

    valid = [c for c in cells if "balanced" in c]
    sweet = max(valid, key=lambda c: (c["balanced"], -c["facts"])) if valid else None
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "design": "DUTY_LIFE_PLAN §22, fixed gate-init/200steps/lr1e-4, sweep facts x packed",
        "cells": cells,
        "sweet_spot": sweet,
        "pre_registered": "balanced = min((R2+R4)/2, CORR); ties -> fewer facts",
        "seconds": round(time.time() - began, 1),
        "core_score_changed": False,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== FINAL ===", json.dumps({"sweet_spot": sweet}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
