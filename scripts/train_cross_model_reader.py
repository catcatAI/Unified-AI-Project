#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Train a reader recovering a duty value from u-state in TWO native formats.

SSCE experiment B / registry cross-model-behavior-continuity. A canonical
u-state is serialized into Native A (gru/hash a) and Native B (ssm/hash b);
a SHARED decoder with two small projections must read the stored value from
either. Pre-registered gate: A>=24, B>=24, gap<=3 (30 items, held-out seed).
This tests state READOUT across formats, not language understanding.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import List, Tuple

import numpy as np
import torch
from torch import nn

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))

from ai.core.state_adapter import NativeFormat, UStateAdapter  # noqa: E402
from ai.core.ustate import UItem, UState  # noqa: E402

KEYS = ["inventory", "wakeup", "pet", "limit"]
VALUES = ["monday", "friday", "tea", "coffee"]  # 4x4 = 16 pairs = SLOT_COUNT
HIDDEN = 64


class CrossReader(nn.Module):
    def __init__(self, dim_a: int, dim_b: int, n_out: int):
        super().__init__()
        self.proj_a = nn.Linear(dim_a, HIDDEN)
        self.proj_b = nn.Linear(dim_b, HIDDEN)
        self.head = nn.Linear(HIDDEN, n_out)

    def forward(self, h: torch.Tensor, fmt: str) -> torch.Tensor:
        x = self.proj_a(h) if fmt == "A" else self.proj_b(h)
        return self.head(torch.relu(x))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--steps", type=int, default=400)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "cross_model_reader.json")
    )
    args = p.parse_args()

    rng = random.Random(20261211)
    began = time.time()
    fmt_a = NativeFormat("A", "gru", "sha256:" + "a" * 64, 256)
    fmt_b = NativeFormat("B", "ssm", "sha256:" + "b" * 64, 256)
    universe = [(k, v) for k in KEYS for v in VALUES]
    ad_a = UStateAdapter(fmt_a, universe)
    ad_b = UStateAdapter(fmt_b, universe)
    n_out = len(VALUES)

    model = CrossReader(fmt_a.dim, fmt_b.dim, n_out).to(args.device)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3)
    lossf = nn.CrossEntropyLoss()

    def make_one() -> Tuple[UState, int]:
        key = rng.choice(KEYS)
        value = rng.choice(VALUES)
        u = UState(identity={"name": "Angela", "role": "butler"})
        u.put("duties", UItem(key, value, source="user", confidence=0.9, user_confirmed=True))
        return u, VALUES.index(value)

    def tensors_for(us: List[UState], adapter) -> torch.Tensor:
        arr = np.stack([np.asarray(adapter.encode(u).tensors["h"])[0] for u in us])
        return torch.as_tensor(arr, dtype=torch.float32, device=args.device)

    model.train()
    for step in range(args.steps):
        items = [make_one() for _ in range(8)]
        us = [x[0] for x in items]
        answers = torch.tensor([x[1] for x in items], device=args.device)
        opt.zero_grad()
        loss = 0.0
        for fmt, adapter in (("A", ad_a), ("B", ad_b)):
            logits = model(tensors_for(us, adapter), fmt)
            loss = loss + lossf(logits, answers)
        (loss / 2).backward()
        opt.step()
        if step % 100 == 0:
            print(f"step {step} loss={(loss/2).item():.4f}", flush=True)

    model.eval()
    rng = random.Random(20261212)  # held-out seed
    hits = {"A": 0, "B": 0}
    shown = []
    for _ in range(args.samples):
        u, gold = make_one()
        for fmt, adapter in (("A", ad_a), ("B", ad_b)):
            h = tensors_for([u], adapter)
            with torch.no_grad():
                pred = int(model(h, fmt).argmax(dim=-1).item())
            hits[fmt] += int(pred == gold)
            if fmt == "A" and len(shown) < 3:
                shown.append({"gold": VALUES[gold], "pred": VALUES[pred]})
    gap = abs(hits["A"] - hits["B"])
    gate = hits["A"] >= 24 and hits["B"] >= 24 and gap <= 3
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "correct": hits,
        "gap": gap,
        "gate_pass": gate,
        "pre_registered": "A>=24 AND B>=24 AND gap<=3 (cross-model-behavior-continuity)",
        "samples_shown": shown,
        "seconds": round(time.time() - began, 1),
        "core_score_changed": False,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
