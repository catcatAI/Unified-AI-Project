#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L0] [α] [B] [L0]
# =============================================================================
"""Validate scripts/open_research_tasks.json (same discipline as open_gates).

Rules: every task has id/title/current/evidence/why_open/done_when/priority;
current must contain a digit; done_when must name a checkable command and a
numeric threshold; evidence files must exist; no vague wording in done_when.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REGISTRY = REPO / "scripts" / "open_research_tasks.json"
VAGUE = ("之後再說", "視情況", "待定", "之後", "適當", "合理", "尽量", "盡量")


def check() -> list:
    problems: list = []
    if not REGISTRY.is_file():
        return ["registry missing"]
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"registry unreadable: {exc}"]
    if data.get("schema") != "open-research-tasks/1":
        problems.append("bad schema")
    tasks = data.get("tasks") or []
    if not tasks:
        problems.append("no tasks")
    seen = set()
    for t in tasks:
        tid = t.get("id", "?")
        if tid in seen:
            problems.append(f"{tid}: duplicate id")
        seen.add(tid)
        for field in ("id", "title", "current", "evidence", "why_open", "done_when", "priority"):
            if not t.get(field):
                problems.append(f"{tid}: missing {field}")
        if t.get("current") and not re.search(r"\d", str(t["current"])):
            problems.append(f"{tid}: current has no measured number")
        done = str(t.get("done_when", ""))
        if done and not re.search(r"\d", done):
            problems.append(f"{tid}: done_when has no numeric threshold")
        if done and "python" not in done and "pytest" not in done:
            problems.append(f"{tid}: done_when names no runnable command")
        for marker in VAGUE:
            if marker in done:
                problems.append(f"{tid}: done_when contains vague '{marker}'")
        ev = REPO / str(t.get("evidence", ""))
        if t.get("evidence") and not ev.is_file():
            problems.append(f"{tid}: evidence missing: {t['evidence']}")
        if t.get("priority") not in ("main", "candidate", "decision"):
            problems.append(f"{tid}: unknown priority")
    return problems


def main() -> int:
    problems = check()
    print("OPEN RESEARCH TASKS GATE")
    print("=" * 40)
    if problems:
        for p in problems:
            print("  VIOLATION", p)
        print(f"\nviolations={len(problems)}")
        return 1
    print(f"  OK: {len(json.loads(REGISTRY.read_text())['tasks'])} tasks, all checkable")
    print("\nviolations=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
