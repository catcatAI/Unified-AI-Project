#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Readout-first cross-model step: can a REAL GRU engine read a tiered u-state?

Per CROSS_MODEL_FAILURE_ANALYSIS §5: before testing two engines, prove the
readout half works. Uses tiered_state (unseen values encodable) + a REAL
nn.GRUCell (GRUCore) with sufficient training (2000 steps, not the old 200).

Task: u-state carries (key,value) pairs; question token = key index; answer =
value index. Held-out seed. Pre-registered: GRU >= 24/30, and container
cross-format roundtrip OK (already tested in test_tiered_state.py).

If this passes: "u-state -> native -> readable by a genuine engine" is proven;
the Qwen arm remains a separate, known limitation (its state unreadable).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))

import numpy as np
import torch

from ai.core.core_state import CoreState  # noqa: E402
from ai.core.stateful_decoder import GRUCore  # noqa: E402
from ai.core.tiered_state import TieredAdapter, TieredFormat  # noqa: E402
from ai.core.ustate import UItem, UState  # noqa: E402

KEYS = ["inventory", "wakeup", "pet", "limit"]
VALUES = ["monday", "friday", "tea", "coffee"]
DIM = 16 * 8 + 64  # 192 = tiered fine + compressed


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--lr", type=float, default=3e-3)
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "tiered_gru_readout.json")
    )
    args = p.parse_args()

    began = time.time()
    rng = random.Random(20261219)
    fmt = TieredFormat("gru", "gru", "sha256:" + "a" * 64, DIM)
    gru = GRUCore(token_count=len(KEYS) + 2, hidden=DIM, emb=16, device="cpu", seed=0)
    opt = torch.optim.AdamW(gru.parameters(), lr=args.lr)
    lossf = torch.nn.CrossEntropyLoss()
    key_tok = {k: i for i, k in enumerate(KEYS)}
    val_tok = {v: i for i, v in enumerate(VALUES)}

    def make_u(k, v):
        u = UState(identity={"name": "Angela", "role": "butler"})
        u.put("duties", UItem(k, v, source="user", confidence=0.9, user_confirmed=True))
        return u

    def native(u, ad):
        return torch.as_tensor(np.asarray(ad.encode(u).tensors["h"]), dtype=torch.float32)

    # train with an adapter whose codebook grows with each item (container spec)
    ad_train = TieredAdapter(fmt)
    for step in range(args.steps):
        k, v = rng.choice(KEYS), rng.choice(VALUES)
        u = make_u(k, v)
        ad_train._register(k, v)  # register before encode so decode works
        h = native(u, ad_train)
        # feed the question token through the recurrent cell starting from h
        st = CoreState(
            schema_version=1,
            model_kind="gru",
            weights_hash=fmt.weights_hash,
            user_id="u",
            session_id="s",
            born_at="x",
            last_update="x",
            tensors={"h": h},
        )
        with torch.no_grad():
            pass
        out, _ = gru.ai_step(torch.tensor([[key_tok[k]]], dtype=torch.long), st)
        loss = lossf(out[0, -1].unsqueeze(0), torch.tensor([val_tok[v]]))
        opt.zero_grad()
        loss.backward()
        opt.step()
        if step % 500 == 0:
            print(f"step {step} loss={loss.item():.4f}", flush=True)

    # held-out: same value set but different seed + register only eval items
    rng2 = random.Random(20261220)
    ad_eval = TieredAdapter(fmt)
    hits = 0
    shown = []
    for _ in range(args.samples):
        k, v = rng2.choice(KEYS), rng2.choice(VALUES)
        u = make_u(k, v)
        ad_eval._register(k, v)
        h = native(u, ad_eval)
        st = CoreState(
            schema_version=1,
            model_kind="gru",
            weights_hash=fmt.weights_hash,
            user_id="u",
            session_id="s",
            born_at="x",
            last_update="x",
            tensors={"h": h},
        )
        with torch.no_grad():
            out, _ = gru.ai_step(torch.tensor([[key_tok[k]]], dtype=torch.long), st)
        pred = int(out[0, -1].argmax())
        hits += int(pred == val_tok[v])
        if len(shown) < 3:
            shown.append({"key": k, "gold": v, "pred": VALUES[pred] if pred < len(VALUES) else "?"})

    gate = hits >= 24
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "steps": args.steps,
        "samples": args.samples,
        "gru_correct": f"{hits}/{args.samples}",
        "gate_pass": gate,
        "pre_registered": "GRU >= 24/30 with real nn.GRUCell on tiered u-state",
        "samples_shown": shown,
        "core_score_changed": False,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
