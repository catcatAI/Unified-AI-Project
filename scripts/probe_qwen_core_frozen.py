#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Honest route-A measurement: frozen benchmark items through QwenRMTStep.

NO new self-made items and NO threshold change: uses ``load_dataset()`` (the
exact frozen items behind core_control.json) and ``score_item()`` (the same
scorer). The only change is the producer: the one-model core instead of
snn/ed3n/tok. This is a diagnostic report; it does NOT edit core_control.json
or the published core score (that is a human decision).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from ai.core.qwen_rmt_step import QwenRMTStep  # noqa: E402
from run_benchmarks import load_dataset, score_item  # noqa: E402

DEFAULT_SUITES = ("knowledge", "math", "code")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--suites", default=",".join(DEFAULT_SUITES))
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--max-gen", type=int, default=64)
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_core_frozen.json"),
    )
    args = p.parse_args()

    began = time.time()
    core = QwenRMTStep(args.adapter, args.base, device=args.device)
    wanted = {s.strip() for s in args.suites.split(",") if s.strip()}
    items = [it for it in load_dataset() if it.suite in wanted]

    import torch

    results = []
    for it in items:
        ids = [core.start_id] + core.encode(it.q) + [core.eos_id]
        gen = list(ids)
        state = core.init_state()
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = core.ai_step(torch.tensor([gen]), state)
                nxt = int(logits[0, -1].argmax())
                gen.append(nxt)
                if nxt == core.eos_id:
                    break
        answer = core.decode(gen[len(ids) :]).strip()
        passed, skipped = score_item(it, answer)
        results.append(
            {
                "id": it.id,
                "suite": it.suite,
                "answer": answer[:160],
                "passed": bool(passed),
                "skipped": bool(skipped),
            }
        )

    suites: dict = {}
    for suite in sorted(wanted):
        rows = [r for r in results if r["suite"] == suite and not r["skipped"]]
        suites[suite] = {
            "n": len(rows),
            "correct": sum(int(r["passed"]) for r in rows),
            "accuracy": (sum(int(r["passed"]) for r in rows) / len(rows)) if rows else None,
        }

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "producer": "QwenRMTStep (one-model core)",
        "adapter": args.adapter,
        "items": "EXISTING frozen native_bench_v1 items (no new self-made items)",
        "scorer": "run_benchmarks.score_item (same as core_control)",
        "suites": suites,
        "results": results,
        "core_score_changed": False,
        "note": "diagnostic only; core_control.json and published 0.00 untouched",
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(json.dumps(suites, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
