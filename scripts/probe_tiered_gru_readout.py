#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# LAYER: learning
# =============================================================================
"""Readout-first cross-model step: can a REAL GRU engine read a tiered u-state?

Per CROSS_MODEL_FAILURE_ANALYSIS §5: before testing two engines, prove the
readout half works. Uses tiered_state (unseen values encodable) + a REAL
nn.GRUCell (GRUCore) with sufficient training (2000 steps, not the old 200).

2026-12-01 repair — the old version was not a hold-out. It drew the training
pair and the evaluation pair from the same 16 ``(key, value)`` combinations, so
"26/30" measured *remembering 12 of 16 input vectors*, not reading a state.
That is a property of the probe, not of the container: a 192-dim input that
takes only 16 distinct values can be memorised by any reader, and the hash
payload makes every value a distinct opaque code, so there is nothing to
generalise from.

This version splits the 16 pairs into ``seen`` and ``unseen`` **pairs** (same
key vocabulary, same value vocabulary; only the combination is new) and
reports both:

* ``seen``   — the reader saw this exact pair during training (memorisation).
* ``unseen`` — the reader never saw this pair (chance = ``1 / len(VALUES)``).

Pre-registered (written before the run, not moved afterwards):

  * ``seen >= 0.80``: the reader can read this state format at all.
  * ``unseen >= 0.75``: the format carries *content* a reader can recombine.
  * ``unseen <= 0.40``: the format is a lookup table keyed by a hash, i.e. the
    container stores a pointer into an external codebook, not a representation.

The third outcome is a container design result and the expected one. It is
reported as a finding, never rounded into a pass.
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
READ_TOKEN = len(KEYS)  # fixed query token: forces the GRU to read from state only


def _state(h, weights_hash: str) -> CoreState:
    return CoreState(
        schema_version=1,
        model_kind="gru",
        weights_hash=weights_hash,
        user_id="u",
        session_id="s",
        born_at="x",
        last_update="x",
        tensors={"h": h},
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--lr", type=float, default=3e-3)
    p.add_argument(
        "--holdout-pairs",
        type=int,
        default=4,
        help="how many (key,value) pairs are never shown during training",
    )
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
    val_tok = {v: i for i, v in enumerate(VALUES)}

    pairs = [(k, v) for k in KEYS for v in VALUES]
    shuf = random.Random(20261221)
    shuf.shuffle(pairs)
    holdout = set(pairs[: args.holdout_pairs])
    train_pairs = [pair for pair in pairs if pair not in holdout]
    chance = 1.0 / len(VALUES)

    def make_u(k, v):
        u = UState(identity={"name": "Angela", "role": "butler"})
        u.put("duties", UItem(k, v, source="user", confidence=0.9, user_confirmed=True))
        return u

    # one codebook for encode/decode across train and eval: the reader's input
    # must be identical in kind, only the *pair* is new at evaluation.
    ad = TieredAdapter(fmt, [UItem(k, v, source="user") for k, v in pairs])

    def encode(k, v) -> torch.Tensor:
        h = np.asarray(ad.encode(make_u(k, v)).tensors["h"])
        return torch.as_tensor(h, dtype=torch.float32)

    def predict(h) -> int:
        with torch.no_grad():
            query = torch.tensor([[READ_TOKEN]], dtype=torch.long)
            out, _ = gru.ai_step(query, _state(h, fmt.weights_hash))
        return int(out[0, -1].argmax())

    for step in range(args.steps):
        k, v = rng.choice(train_pairs)
        query = torch.tensor([[READ_TOKEN]], dtype=torch.long)
        out, _ = gru.ai_step(query, _state(encode(k, v), fmt.weights_hash))
        loss = lossf(out[0, -1].unsqueeze(0), torch.tensor([val_tok[v]]))
        opt.zero_grad()
        loss.backward()
        opt.step()
        if step % 500 == 0:
            print(f"step {step} loss={loss.item():.4f}", flush=True)

    def evaluate(pool, samples: int, seed: int):
        r = random.Random(seed)
        hits, shown = 0, []
        for _ in range(samples):
            k, v = r.choice(pool)
            pred = predict(encode(k, v))
            hits += int(pred == val_tok[v])
            if len(shown) < 3:
                guess = VALUES[pred] if pred < len(VALUES) else "?"
                shown.append({"key": k, "gold": v, "pred": guess})
        return hits, shown

    seen_hits, seen_shown = evaluate(train_pairs, args.samples, 20261220)
    unseen_hits, unseen_shown = evaluate(sorted(holdout), args.samples, 20261230)
    seen_rate = seen_hits / args.samples
    unseen_rate = unseen_hits / args.samples

    if seen_rate >= 0.80 and unseen_rate >= 0.75:
        verdict = "compositional-readout"
    elif seen_rate >= 0.80 and unseen_rate <= 0.40:
        verdict = "lookup-table: container stores a codebook pointer, not content"
    else:
        verdict = "inconclusive"

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "steps": args.steps,
        "samples": args.samples,
        "lr": args.lr,
        "dim": DIM,
        "train_pairs": len(train_pairs),
        "holdout_pairs": len(holdout),
        "chance": round(chance, 4),
        "seen_correct": f"{seen_hits}/{args.samples}",
        "unseen_correct": f"{unseen_hits}/{args.samples}",
        "seen_rate": round(seen_rate, 4),
        "unseen_rate": round(unseen_rate, 4),
        "gate_seen": seen_rate >= 0.80,
        "gate_unseen": unseen_rate >= 0.75,
        "chance_level_unseen": unseen_rate <= 0.40,
        "verdict": verdict,
        "pre_registered": (
            "seen >= 0.80 readable; unseen >= 0.75 compositional; "
            "unseen <= 0.40 lookup table"
        ),
        "seen_samples": seen_shown,
        "unseen_samples": unseen_shown,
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
