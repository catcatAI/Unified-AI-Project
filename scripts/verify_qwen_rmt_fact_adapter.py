#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Independent integrated verification of the natural-fact RMT adapter.

Loads the SAVED adapter (not the in-memory training model) and uses a different
random seed from training. Measures teach -> ask with real / zero / random /
no state, all with the state actually enabled in the forward path.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from train_qwen_rmt_fact import fresh_fact  # noqa: E402
from verify_qwen_rmt_adapter import build  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument(
        "--heldout", action="store_true", help="use relation phrasings never seen in training"
    )
    p.add_argument("--seed", type=int, default=20261130)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_fact_adapter_verify.json"),
    )
    args = p.parse_args()

    began = time.time()
    model, tok, payload = build(args.base, Path(args.adapter))
    model = model.to(torch.device(args.device))
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    start_id = tok.convert_tokens_to_ids("<|im_start|>")
    eos_id = tok.convert_tokens_to_ids("<|im_end|>")
    rng = random.Random(args.seed)

    def run(mode: str):
        hits, shown = 0, []
        for _ in range(args.samples):
            session, value = fresh_fact(rng, diverse=args.heldout, heldout=args.heldout)
            teach, ask = session[0], session[1]
            with torch.no_grad():
                t = torch.tensor(
                    [[start_id] + enc(teach[0]) + [eos_id] + enc(teach[1]) + [eos_id]],
                    device=model.device,
                )
                _, state = model(t[:, :-1], None)
                if mode == "zero":
                    state = torch.zeros_like(state)
                elif mode == "random":
                    state = torch.randn_like(state)
                elif mode == "none":
                    state = None
                q = torch.tensor([[start_id] + enc(ask[0]) + [eos_id]], device=model.device)
                gen = list(q[0])
                for _ in range(48):
                    logits, _ = model(torch.tensor([gen], device=model.device), state)
                    nxt = int(logits[0, -1].argmax())
                    gen.append(nxt)
                    if nxt == eos_id:
                        break
            got = tok.decode(gen[len(q[0]) :], skip_special_tokens=True).strip()
            ok = value in got
            hits += int(ok)
            if len(shown) < 4:
                shown.append({"gold": value, "got": got[:100], "ok": ok})
        return hits, shown

    real, samples = run("real")
    zero, _ = run("zero")
    rnd, _ = run("random")
    none, _ = run("none")
    result = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "seed": args.seed,
        "heldout_paraphrase_gate": args.heldout,
        "samples_per_mode": args.samples,
        "trainable_params": sum(v.numel() for v in payload["state_dict"].values()),
        "integrated_ablation": {
            "real": real,
            "zero": zero,
            "random": rnd,
            "none_control": none,
            "delta": real - max(zero, rnd),
        },
        "gate_pass": (
            args.samples >= 30 and real >= 12 and real - max(zero, rnd) >= 8 and zero <= 5
        ),
        "pre_registered": "real>=12/30, delta>=8, zero<=5/30",
        "samples": samples,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0 if result["gate_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
