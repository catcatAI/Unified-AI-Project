#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Mechanical gate for the experiment-audit open research task.

Checks the three done_when conditions:

  1. EXPERIMENT_AUDIT_RESULTS_2026-12-01.md exists.
  2. Every P0 report in that file has an OK / VOID / 重跑 verdict.
  3. SSCE_RESEARCH_CHARTER_2026-11-30.md §「一句話現況」 contains the audit
     completion date.

Exit 0 when all conditions hold; exit 1 otherwise.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
AUDIT_REPORT = REPO / "docs" / "06-project-management" / "EXPERIMENT_AUDIT_RESULTS_2026-12-01.md"
CHARTER = REPO / "docs" / "06-project-management" / "SSCE_RESEARCH_CHARTER_2026-11-30.md"


def main() -> int:
    errors: list[str] = []

    # 1. Audit report exists.
    if not AUDIT_REPORT.is_file():
        errors.append(f"missing {AUDIT_REPORT}")
        print(f"FAIL: {errors[-1]}")
        for e in errors:
            print(e)
        return 1

    text = AUDIT_REPORT.read_text(encoding="utf-8")

    # 2. Every P0 row has a verdict (OK / VOID / 重跑), possibly with parenthetical notes.
    p0_section = text.split("## P0 判定")[1] if "## P0 判定" in text else text
    # Each row looks like: | `report_name` | **VERDICT** (...) | ...
    rows = re.findall(r"\|\s*`([^`]+)`\s*\|\s*([^|]+)\s*\|", p0_section)
    verdicts_ok = True
    for report_name, verdict_cell in rows:
        verdict = verdict_cell.replace("**", "").strip()
        # Core verdict is the first token before any parenthesis or space.
        core_verdict = verdict.split("（")[0].split("(")[0].strip()
        if core_verdict not in ("OK", "VOID", "重跑"):
            verdicts_ok = False
            errors.append(f"P0 report '{report_name}' has unrecognised verdict: {verdict!r}")
    if not verdicts_ok:
        print("FAIL: not all P0 reports have a clear verdict")
    else:
        print(f"OK: {len(rows)} P0 reports all have clear verdicts")

    # 3. SSCE charter 一句話現況 contains the audit completion date.
    charter_text = CHARTER.read_text(encoding="utf-8") if CHARTER.is_file() else ""
    if "審計完成（2026-12-01）" not in charter_text:
        errors.append(f"{CHARTER} 一句話現況 missing '審計完成（2026-12-01）'")
        print("FAIL: SSCE charter missing audit completion date")
    else:
        print("OK: SSCE charter 一句話現況 contains audit completion date")

    if errors:
        print("\nFAIL: experiment-audit gate not satisfied:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("\nPASS: experiment-audit done_when conditions all satisfied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
