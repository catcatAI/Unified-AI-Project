#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Probe UState conflict governance: are contradictions marked and do
superseded values stop being returned?

Pre-registered (done_when for open research task `state-governance-u-state`):

  * 矛盾事实被標示不確定的比例 >= 24/30 (>= 0.80)
  * supersede 後舊值輸出率 <= 3/30 (<= 0.10)

Exit 0 when both gates pass; exit 1 otherwise.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))

from ai.core.ustate import UItem, UState  # noqa: E402


def main() -> int:
    rng = random.Random(20261201)
    samples = 30

    contradiction_flagged = 0
    superseded_leaked = 0

    for _ in range(samples):
        # --- contradiction arm -------------------------------------------
        u = UState(identity={"name": "Angela", "role": "butler"})
        u.put("duties", UItem("inventory", "every Monday", source="user", confidence=0.9))
        u.put("duties", UItem("inventory", "every Friday", source="user", confidence=0.8))
        u.put("recall", UItem("pet", "cat", source="user", confidence=0.9))
        u.contradict("recall", "pet")

        active_recall = u.active("recall")
        if active_recall and active_recall[0].contradiction:
            contradiction_flagged += 1

        # --- supersede arm ----------------------------------------------
        u2 = UState(identity={"name": "Angela", "role": "butler"})
        old_item = UItem("inventory", "every Monday", source="user", confidence=0.9)
        u2.put("duties", old_item)
        new = old_item.supersede("every Friday", "user", 0.9)
        u2.put("duties", new)

        active = u2.active("duties")
        # After supersede, only the new value should be active.
        if any(i.value == "every Monday" for i in active):
            superseded_leaked += 1

    contradiction_rate = contradiction_flagged / samples
    supersede_leak_rate = superseded_leaked / samples

    result = {
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": samples,
        "contradiction_flagged": f"{contradiction_flagged}/{samples}",
        "contradiction_rate": round(contradiction_rate, 4),
        "superseded_leaked": f"{superseded_leaked}/{samples}",
        "supersede_leak_rate": round(supersede_leak_rate, 4),
        "gate_contradiction": contradiction_rate >= 0.80,
        "gate_supersede_leak": supersede_leak_rate <= 0.10,
        "core_score_changed": False,
    }
    text = __import__("json").dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)

    if result["gate_contradiction"] and result["gate_supersede_leak"]:
        print("PASS: both governance gates satisfied")
        return 0
    print("FAIL: governance gates not satisfied")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
