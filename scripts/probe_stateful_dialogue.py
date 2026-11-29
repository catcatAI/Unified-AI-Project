#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Integrated probe: does the trained state actually carry a natural fact?

Teaches a fact with the real write path, then asks a question with the carried
state / zeroed state / no state. This is the check that was missing when the
state gate and the dialogue samples were measured separately.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify_qwen_rmt_adapter import build  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CASES = [
    ("記住我的名字是小明。", "我叫什麼名字？"),
    ("記住我在台北市工作。", "我在哪裡工作？"),
]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_adapter" / "adapter.pt"),
    )
    args = p.parse_args()
    model, tok, _ = build(str(REPO / "data" / "models" / "qwen3-0.6b"), Path(args.adapter))
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    start = tok.convert_tokens_to_ids("<|im_start|>")
    eos = tok.convert_tokens_to_ids("<|im_end|>")

    def answer(teach: str, ask: str, mode: str) -> str:
        with torch.no_grad():
            t = torch.tensor([[start] + enc(teach) + [eos] + enc("記住囉！") + [eos]])
            _, state = model(t[:, :-1], None)
            if mode == "zero":
                state = torch.zeros_like(state)
            elif mode == "none":
                state = None
            q = torch.tensor([[start] + enc(ask) + [eos]])
            gen = list(q[0])
            for _ in range(48):
                logits, _ = model(torch.tensor([gen]), state)
                nxt = int(logits[0, -1].argmax())
                gen.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(gen[len(q[0]) :], skip_special_tokens=True).strip()

    for teach, ask in CASES:
        print(f"TEACH: {teach}")
        for mode in ("real", "zero", "none"):
            print(f"  {mode:4s}: {answer(teach, ask, mode)[:120]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
