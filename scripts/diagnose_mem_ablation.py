#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Locate WHY mem tokens force EOS on frozen items: state ablation.

Same frozen questions, same train prompt, same adapter. Only the state tensor
fed to QwenRMT.forward changes:
  real   = init_state anchors (what QwenRMTStep does today) -> known 15/15 EOS
  zero   = zeros
  random = randn
  none   = state=None (QwenRMT falls back to self.mem parameter)

If zero/random/none remove the EOS, the state CONTENT is the cause. If all four
emit EOS, the mere presence of read/write mem tokens with the train prompt is
the cause. Also records whether an answer, once non-empty, uses state at all
(compare real vs zero text) -- an answer identical across states would mean the
core answered from pretraining, not from state (no core credit for state).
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
from run_benchmarks import load_dataset  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--suite", default="knowledge")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--max-gen", type=int, default=24)
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_mem_ablation.json"),
    )
    args = p.parse_args()

    began = time.time()
    core = QwenRMTStep(args.adapter, args.base, device=args.device)
    items = [it for it in load_dataset() if it.suite == args.suite]
    if args.limit:
        items = items[: args.limit]

    import torch

    modes = ("real", "zero", "random", "none")
    report = {}
    for mode in modes:
        first_eos, answers = 0, []
        for it in items:
            ids = [core.start_id] + core.encode(it.q) + [core.eos_id]
            attached = core.attach_state(core.init_state())
            if mode == "zero":
                state = torch.zeros_like(attached.tensors["h"])
            elif mode == "random":
                state = torch.randn_like(attached.tensors["h"])
            elif mode == "none":
                state = None  # QwenRMT falls back to its own mem parameter
            else:
                state = attached.tensors["h"]
            gen = list(ids)
            s = state
            with torch.no_grad():
                # first token
                t = torch.tensor([gen], dtype=torch.long, device=core.device)
                logits, s = core._model(t[:, :-1], s)
                if int(logits[0, -1].argmax()) == core.eos_id:
                    first_eos += 1
                for _ in range(args.max_gen):
                    t = torch.tensor([gen], dtype=torch.long, device=core.device)
                    logits, s = core._model(t[:, :-1], s)
                    nxt = int(logits[0, -1].argmax())
                    gen.append(nxt)
                    if nxt == core.eos_id:
                        break
            answers.append(core.decode(gen[len(ids) :]).strip())
        report[mode] = {
            "n": len(items),
            "first_is_eos": f"{first_eos}/{len(items)}",
            "non_empty": f"{sum(int(bool(a)) for a in answers)}/{len(items)}",
            "samples": [a[:90] for a in answers[:3]],
        }
        print(
            f"{mode:6s} first_eos={first_eos:2d}/{len(items)} "
            f"non_empty={sum(int(bool(a)) for a in answers):2d}/{len(items)}",
            flush=True,
        )

    # Did state content change any answer? (state actually used on frozen items)
    same_real_zero = sum(
        int(a == b) for a, b in zip(report["real"]["samples"], report["zero"]["samples"])
    )
    text = json.dumps(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "suite": args.suite,
            "items": len(items),
            "modes": report,
            "state_changes_answer_on_samples": f"{same_real_zero}/{len(report['real']['samples'])} identical real-vs-zero",
            "seconds": round(time.time() - began, 1),
        },
        ensure_ascii=False,
        indent=2,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
