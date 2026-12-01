#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βγ] [A] [L3-L5]
# LAYER: learning
# =============================================================================
"""state_lab: one synthetic task, one controller, four write rules.

Why this exists
---------------
The Qwen/RMT probes measure an *output* ("6/30 facts coexist") after five things
have interacted: model size, state size, write rule, read rule, and exposure
count. Nothing in that number says which one bound. The pantry ladder (§52-§56)
already showed what a from-scratch arm buys: with width, steps and reviews held
one at a time, "capacity" collapsed into "credit assignment efficiency" in one
afternoon.

This script keeps that discipline for the current question — multi-fact
coexistence — with a task whose ground truth is exact:

  MQAR-style episodes. ``k`` distinct keys are each bound to a value, separated
  by filler keys that are never queried; then a query marker and one key; the
  model must output that key's value. The last position is scored.

The controller is identical in every arm (``nn.GRUCell(width)`` + the same
projections + the same gate). The **write rule** is the only variable:

  ``none``      leakage null: at the query step both ``h`` and the read are
                zeroed, so the answer can only come from position/frequency.
                Must sit at chance; if it does not, the task leaks.
  ``gru``       the controller's own hidden state, no external store. This is
                the capacity of ``width`` floats of recurrence — the honest
                "no store" baseline (``none`` is not, see the 2026-12-01 note).
  ``additive``  S <- (1-g) S + g v k^T            (gated linear attention)
  ``delta``     S <- (1-g) S + g (v - S k) k^T    (delta rule / DeltaNet)
  ``slots``     m soft-addressed slots, leaky write (the shape SlotMemoryCore
                uses in production)
  ``slots_hard`` the same slots, same gate, same projections: only the address
                is one slot (exact match rebinds, else first empty) instead of
                a distribution over all slots. This isolates the write's
                sharpness from the controller's ability to learn the address.

2026-12-01 note on the baseline (instrument fix, not a reinterpretation). The
first version of this file had a single ``none`` arm and the pre-registered rule
"``none`` must be <= 0.15 at every k". On the first run ``none`` scored 1.000 at
k=1 and the check therefore declared the grid void. The rule was wrong, not the
run: with ``r = 0`` the controller still carries its GRU hidden state, so at k=1
it simply keeps the one value in ``h``. "No external store" was never "no
memory". The arm is now split — ``none`` zeroes ``h`` at the query step and is a
pure leakage null, ``gru`` keeps ``h`` and measures the recurrent state's own
capacity — and the rule is applied to what it was meant to measure.

``additive`` and ``delta`` share *every* parameter and differ by one term, so
the comparison is exactly "does the correction matter". ``slots`` keeps the
same number of state floats (m = width/2 slots of 2 x width) and is included
because it is what the product actually runs.

What is reported
----------------
* recall at the query position for every (arm, k, width, seed);
* ``capacity`` per (arm, width): the largest k whose mean recall >= 0.90;
* ``stability``: how many seeds reach the bar (a run that peaks but does not
  hold is not a pass — 2610.34553 found exactly that failure mode);
* the raw grid, so a later reader can re-plot instead of trusting a summary.

Pre-registered decision rule (written before the first run):

      * ``none`` must be <= 0.15 at every k (chance is 1/16 = 0.0625). If not, the
      task leaks the answer through position or frequency and the grid is void.
      (``none`` zeroes ``h`` at the query step; see the 2026-12-01 note above for
      why the arm that keeps ``h`` cannot be used for this check.)
  * ``delta`` capacity must be >= 2x ``additive`` capacity at width 96. If not,
    the update rule is not the binding constraint at this scale and the honest
    conclusion is "capacity, not rule" — recorded, not reinterpreted.
  * ``slots`` is reported but not gated: it is the reference implementation.
  * ``slots_hard`` (added 2026-12-01, after the token-mode grid) must beat
    ``slots`` by >= 0.15 recall at k=8, width 96 under ``--binding h``. If it
    does not, the binding constraint is the learned address rather than the
    write's sharpness, and porting "overwrite instead of blend" into the Qwen
    RMT line is not justified by this evidence.

Usage
    ./.venv/bin/python scripts/state_lab.py --smoke
    ./.venv/bin/python scripts/state_lab.py --pairs 1,2,4,8,16 --widths 48,96
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import torch
import torch.nn.functional as F

ARMS = ("none", "gru", "additive", "delta", "slots", "slots_hard")
N_KEYS = 32
N_VALUES = 16
FILLER = 0
QUERY_MARK = 1
KEY0 = 2  # keys occupy [2, 2+N_KEYS)
VAL0 = KEY0 + N_KEYS  # values occupy [VAL0, VAL0+N_VALUES)
VOCAB = VAL0 + N_VALUES


# ---------------------------------------------------------------------------
# task
# ---------------------------------------------------------------------------


def make_batch(
    k: int, batch: int, rng: random.Random, filler: int = 2, rebind: bool = False
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Episodes of ``k`` bindings; returns (tokens [B, L], targets [B]).

    ``rebind`` appends a second binding for the queried key with a new value, so
    the correct answer is the *later* one. This is the condition the delta rule
    was invented for: an additive store keeps both values and cannot say which
    is current, while ``S <- S + (v - S k)k^T`` overwrites the old one.
    """
    if k > N_KEYS:
        raise ValueError("k exceeds the key pool")
    stride = 2 + filler
    length = k * stride + (stride if rebind else 0) + 2
    tokens = torch.full((batch, length), FILLER, dtype=torch.long)
    targets = torch.zeros(batch, dtype=torch.long)
    for row in range(batch):
        keys = rng.sample(range(KEY0, KEY0 + N_KEYS), k)
        distract = [key for key in range(KEY0, KEY0 + N_KEYS) if key not in keys]
        values = [rng.randrange(VAL0, VAL0 + N_VALUES) for _ in range(k)]
        pos = 0
        for key, value in zip(keys, values):
            tokens[row, pos] = key
            tokens[row, pos + 1] = value
            pos += 2
            for _ in range(filler):
                tokens[row, pos] = rng.choice(distract) if distract else FILLER
                pos += 1
        ask = rng.randrange(k)
        if rebind:
            newer = rng.randrange(VAL0, VAL0 + N_VALUES)
            tokens[row, pos] = keys[ask]
            tokens[row, pos + 1] = newer
            pos += 2
            for _ in range(filler):
                tokens[row, pos] = rng.choice(distract) if distract else FILLER
                pos += 1
            values[ask] = newer
        tokens[row, pos] = QUERY_MARK
        tokens[row, pos + 1] = keys[ask]
        targets[row] = values[ask] - VAL0
    return tokens, targets


# ---------------------------------------------------------------------------
# write rules (kept as functions so they can be tested without training)
# ---------------------------------------------------------------------------


def write_matrix(
    state: torch.Tensor,
    k: torch.Tensor,
    v: torch.Tensor,
    g: torch.Tensor,
    *,
    delta: bool,
) -> torch.Tensor:
    """One outer-product write into a ``[B, d, d]`` matrix state.

    ``k`` is ``[B, d, 1]`` and unit-norm; ``g`` is ``[B, 1, 1]``.

      additive: S <- (1-g) S + g v k^T          (decay, then accumulate)
      delta:    S <- S + g (v - S k) k^T        (DeltaNet / delta rule)

    The delta form is *not* an interpolation between the old state and a write:
    ``(1-g)S + g (v - S k)k^T`` collapses to ``(v - S k)k^T`` at ``g = 1`` and
    throws the state away. It subtracts only the association this key already
    has (``S k``) and then adds the new value, which is what makes a *rebind*
    (same key, new value) an overwrite instead of a sum.
    """
    if delta:
        # S^T k: what the memory currently returns for this key
        predicted = torch.bmm(state.transpose(1, 2), k).squeeze(-1)  # [B, d]
        correction = (v - predicted).unsqueeze(-1)  # [B, d, 1]
        return state + g * torch.bmm(correction, k.transpose(1, 2))
    return (1 - g) * state + g * torch.bmm(v.unsqueeze(-1), k.transpose(1, 2))


def read_matrix(state: torch.Tensor, q: torch.Tensor) -> torch.Tensor:
    """``S q`` for ``S = sum_i v_i k_i^T``: returns ``v`` when ``q == k``.

    (``q^T S`` would return the projection of ``v`` onto ``q`` — a scalar-valued
    direction, not the stored vector. The unit tests pin this orientation.)
    """
    return torch.bmm(state, q.transpose(1, 2)).squeeze(-1)  # [B, d]


# ---------------------------------------------------------------------------
# token-direct binding: the store question without the controller question
# ---------------------------------------------------------------------------


class TokenLab(torch.nn.Module):
    """Keys and values come from token embeddings; no controller in the way.

    The controller mode above asks "can a recurrent controller learn to route
    into a store", which is a credit-assignment question: at width 96 it sits at
    recall 0.18 for k=8 after 3,000 steps and lr 1e-2, and no amount of extra
    compute in this budget moved it. That is the pantry §54 finding again
    (exposure/credit assignment, not capacity) and it makes the *capacity*
    question unmeasurable through that path.

    This class removes the controller from the write path so the store's own
    ceiling is visible: a binding is ``(embed(key), embed(value))`` and the query
    is ``embed(query key)``. Same arms, same pre-registered gates.

    Matrix arms here are the standard pair:

      additive  S += v k^T,  z += k,  read = (S q) / (z . q)   (linear attention)
      delta     S += (v - S k) k^T,            read = S q     (DeltaNet)

    The normaliser matters: without it additive's read grows with the number of
    writes, which is a scale artefact and not capacity. Both arms keep ``d^2``
    state floats; ``slots`` keeps ``2 * (d/2) * d`` for parity.
    """

    def __init__(self, arm: str, width: int, seed: int = 0) -> None:
        super().__init__()
        if arm not in ARMS:
            raise ValueError(f"unknown arm {arm!r}")
        if arm == "gru":
            raise ValueError("the gru arm needs a controller; use --binding h")
        self.arm = arm
        self.width = width
        torch.manual_seed(seed)
        self.emb = torch.nn.Embedding(VOCAB, width)
        self.slots = max(2, width // 2)
        if arm in ("slots", "slots_hard"):
            # width//2 slots of dimension width: 2 * slots * width == d^2 floats,
            # the same state budget as the matrix arms.
            self.register_buffer("slot_scale", torch.tensor(16.0))
        self.head = torch.nn.Linear(width, N_VALUES)

    def param_count(self) -> int:
        return sum(p.numel() for p in self.parameters())

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        batch, length = tokens.shape
        d = self.width
        device = tokens.device
        keys = F.normalize(self.emb.weight[KEY0 : KEY0 + N_KEYS], dim=-1)  # [K, d]
        values = self.emb.weight[VAL0 : VAL0 + N_VALUES]  # [V, d]

        last_key = torch.zeros(batch, d, device=device)
        if self.arm in ("additive", "delta"):
            state = torch.zeros(batch, d, d, device=device)
            norm = torch.zeros(batch, d, device=device)
        elif self.arm in ("slots", "slots_hard"):
            mem_k = torch.zeros(batch, self.slots, d, device=device)
            mem_v = torch.zeros(batch, self.slots, d, device=device)
            scale = torch.exp(self.slot_scale)

        for t in range(length):
            token = tokens[:, t]
            is_key = (token >= KEY0) & (token < KEY0 + N_KEYS)
            is_value = (token >= VAL0)
            k_tok = keys[(token - KEY0).clamp(0, N_KEYS - 1)]  # [B, d]
            v_tok = values[(token - VAL0).clamp(0, N_VALUES - 1)]

            if self.arm == "additive":
                write = is_value.unsqueeze(-1)
                state = state + write.unsqueeze(-1) * torch.bmm(
                    v_tok.unsqueeze(-1), last_key.unsqueeze(1)
                )
                norm = norm + write * last_key
            elif self.arm == "delta":
                write = is_value.unsqueeze(-1)
                predicted = torch.bmm(state, last_key.unsqueeze(-1)).squeeze(-1)
                correction = (v_tok - predicted).unsqueeze(-1)
                state = state + write.unsqueeze(-1) * torch.bmm(
                    correction, last_key.unsqueeze(1)
                )
            elif self.arm in ("slots", "slots_hard"):
                # projection here only adds a failure mode (it sat at 0.19 for
                # k=16 with 48 slots after 400 steps), and the question this arm
                # answers is "what can a slot store hold at all", i.e. a
                # ceiling. The production store learns its address; that gap is
                # measured by the controller grid (--binding h), not here.
                addr = last_key.unsqueeze(1)
                # A content-addressed store: an exact key match (cos >= 0.9)
                # updates that slot in place (rebind); anything else takes the
                # first empty slot. A plain argmax over similarities fails at
                # the start -- empty slots score 0 and a random key's cosine is
                # positive about half the time, so the store keeps overwriting
                # slot 0 (measured 0.57 at k=4). This is the ceiling: no
                # replacement policy, no eviction, exact addressing.
                sim = torch.bmm(addr, mem_k.transpose(1, 2))  # [B, 1, m]
                best, matched = sim.max(dim=-1)
                empty = (mem_k.norm(dim=-1) < 1e-6).float()  # [B, m]
                first_empty = empty.argmax(dim=-1)  # [B]
                hit = (best.squeeze(-1) >= 0.9) & (empty.sum(-1) < self.slots)
                choice = torch.where(hit, matched.squeeze(-1), first_empty)
                w = F.one_hot(choice, self.slots).float().unsqueeze(1)
                w = w * is_value.view(batch, 1, 1).float()
                mem_k = (1 - w.transpose(1, 2)) * mem_k + w.transpose(1, 2) * last_key.unsqueeze(1)
                mem_v = (1 - w.transpose(1, 2)) * mem_v + w.transpose(1, 2) * v_tok.unsqueeze(1)
                mem_k = F.normalize(mem_k, dim=-1)

            last_key = torch.where(is_key.unsqueeze(-1), k_tok, last_key)

        q = last_key  # the query token is the last token of the episode
        if self.arm == "none":
            read = torch.zeros(batch, d, device=device)
        elif self.arm == "additive":
            denom = (norm * q).sum(-1, keepdim=True).clamp_min(0.1)
            read = torch.bmm(state, q.unsqueeze(-1)).squeeze(-1) / denom
        elif self.arm == "delta":
            read = torch.bmm(state, q.unsqueeze(-1)).squeeze(-1)
        else:
            a = torch.softmax(scale * torch.bmm(q.unsqueeze(1), mem_k.transpose(1, 2)), dim=-1)
            read = torch.bmm(a, mem_v).squeeze(1)
        return self.head(read)


# ---------------------------------------------------------------------------
# model: one controller, four write rules
# ---------------------------------------------------------------------------


class Lab(torch.nn.Module):
    def __init__(self, arm: str, width: int, seed: int = 0) -> None:
        super().__init__()
        if arm not in ARMS:
            raise ValueError(f"unknown arm {arm!r}")
        self.arm = arm
        self.width = width
        torch.manual_seed(seed)
        self.emb = torch.nn.Embedding(VOCAB, width)
        self.cell = torch.nn.GRUCell(width, width)
        self.key = torch.nn.Linear(width, width)
        self.val = torch.nn.Linear(width, width)
        self.qry = torch.nn.Linear(width, width)
        # the gate is shared by additive and delta on purpose: same parameters,
        # one term of difference. That is what makes the contrast controlled.
        self.gate = torch.nn.Linear(width, 1)
        self.head = torch.nn.Linear(2 * width, N_VALUES)
        if arm in ("slots", "slots_hard"):
            self.addr = torch.nn.Linear(width, width)
            self.scale = torch.nn.Parameter(torch.tensor(math.log(width) / 2))
        self.slots = max(2, width // 2)

    def param_count(self) -> int:
        return sum(p.numel() for p in self.parameters())

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        batch, length = tokens.shape
        d = self.width
        device = tokens.device
        h = torch.zeros(batch, d, device=device)
        if self.arm in ("additive", "delta"):
            state = torch.zeros(batch, d, d, device=device)
        elif self.arm in ("slots", "slots_hard"):
            mem_k = torch.zeros(batch, self.slots, d, device=device)
            mem_v = torch.zeros(batch, self.slots, d, device=device)
        logits = None
        for t in range(length):
            h = self.cell(self.emb(tokens[:, t]), h)
            k = F.normalize(self.key(h), dim=-1).unsqueeze(-1)  # [B, d, 1]
            v = self.val(h)  # [B, d]
            q = self.qry(h).unsqueeze(1)  # [B, 1, d]
            g = torch.sigmoid(self.gate(h)).unsqueeze(-1)  # [B, 1, 1]

            if self.arm == "none":
                # leakage null: nothing about the episode may survive to the
                # query step except the token itself.
                h = torch.zeros_like(h)
                read = torch.zeros(batch, d, device=device)
            elif self.arm == "gru":
                read = torch.zeros(batch, d, device=device)
            elif self.arm in ("additive", "delta"):
                read = read_matrix(state, q)
                state = write_matrix(state, k, v, g, delta=self.arm == "delta")
            else:
                scale = torch.exp(self.scale)
                logits_a = scale * torch.bmm(q, mem_k.transpose(1, 2))  # [B, 1, m]
                a = torch.softmax(logits_a, dim=-1)
                read = torch.bmm(a, mem_v).squeeze(1)
                logits_w = scale * torch.bmm(
                    self.addr(h).unsqueeze(1), mem_k.transpose(1, 2)
                )  # [B, 1, m]
                if self.arm == "slots":
                    # soft address: the write is spread over every slot
                    w = torch.softmax(logits_w, dim=-1) * g  # [B, 1, m]
                    wv = w.transpose(1, 2)  # [B, m, 1]
                else:  # slots_hard
                    # Same gate, same projections, same state: only the address
                    # is one slot instead of a distribution. An exact match
                    # (cos >= 0.9) means "this key is already stored", so the
                    # write rebinds it; otherwise take the first empty slot.
                    # Without the empty-slot rule a uniform-ish address keeps
                    # hitting slot 0 (measured 0.57 at k=4 in token mode).
                    addr = self.addr(h).unsqueeze(1)
                    best, matched = torch.bmm(addr, mem_k.transpose(1, 2)).max(dim=-1)
                    empty = (mem_k.norm(dim=-1) < 1e-6).float()  # [B, m]
                    first_empty = empty.argmax(dim=-1)  # [B]
                    hit = (best.squeeze(-1) >= 0.9) & (empty.sum(-1) < self.slots)
                    choice = torch.where(hit, matched.squeeze(-1), first_empty)
                    onehot = torch.nn.functional.one_hot(choice, self.slots).to(k.dtype)
                    wv = (onehot * g.squeeze(-1)).unsqueeze(-1)  # [B, m, 1]
                mem_k = (1 - wv) * mem_k + wv * (k.transpose(1, 2))
                mem_v = (1 - wv) * mem_v + wv * v.unsqueeze(1)
                # Normalise only slots that hold something. A plain normalize
                # rescales a g~0.01 write into a unit key, so every filler token
                # permanently "occupies" a slot (slots_hard sat at chance 0.061
                # because of exactly this).
                norm = mem_k.norm(dim=-1, keepdim=True)
                mem_k = torch.where(norm > 0.1, mem_k / norm.clamp_min(1e-6), mem_k)

            logits = self.head(torch.cat([h, read], dim=-1))
        assert logits is not None
        return logits  # [B, N_VALUES] at the final position


# ---------------------------------------------------------------------------
# one cell of the grid
# ---------------------------------------------------------------------------


def train_cell(
    arm: str,
    k: int,
    width: int,
    *,
    seed: int,
    steps: int,
    batch: int,
    lr: float,
    device: str,
    binding: str = "token",
    rebind: bool = False,
    eval_episodes: int = 512,
) -> Dict[str, float]:
    rng = random.Random(seed)
    torch.manual_seed(seed + 1)
    model_cls = TokenLab if binding == "token" else Lab
    model = model_cls(arm, width, seed=seed).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr)
    lossf = torch.nn.CrossEntropyLoss()
    model.train()
    curve: List[float] = []
    began = time.time()
    for step in range(steps):
        tokens, targets = make_batch(k, batch, rng, rebind=rebind)
        logits = model(tokens.to(device))
        loss = lossf(logits, targets.to(device))
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if (step + 1) % max(1, steps // 4) == 0:
            curve.append(round(float(loss.detach()), 4))
    model.eval()
    eval_rng = random.Random(seed + 7777)
    hits = 0
    with torch.no_grad():
        for _ in range(eval_episodes // 64):
            tokens, targets = make_batch(k, 64, eval_rng, rebind=rebind)
            pred = model(tokens.to(device)).argmax(dim=-1).cpu()
            hits += int((pred == targets).sum())
    return {
        "arm": arm,
        "k": k,
        "width": width,
        "seed": seed,
        "recall": round(hits / eval_episodes, 4),
        "loss_curve": curve,
        "params": model.param_count(),
        "state_floats": (
            width * width if arm not in ("slots", "slots_hard") else 2 * model.slots * width
        ),
        "binding": binding,
        "seconds": round(time.time() - began, 2),
    }


# ---------------------------------------------------------------------------
# grid + summary
# ---------------------------------------------------------------------------


def summarise(rows: Sequence[Dict[str, float]], thresholds: Sequence[float]) -> Dict:
    cells: Dict[Tuple[str, int, int], List[float]] = {}
    for row in rows:
        cells.setdefault((row["arm"], row["width"], row["k"]), []).append(row["recall"])
    summary: Dict[str, Dict] = {}
    for (arm, width, k), vals in sorted(cells.items()):
        summary.setdefault(f"{arm}@d{width}", {})[str(k)] = {
            "mean": round(statistics.fmean(vals), 4),
            "min": round(min(vals), 4),
            "seeds": len(vals),
            "holds_all_seeds": all(v >= thresholds[0] for v in vals),
        }
    capacity: Dict[str, Dict] = {}
    for key, per_k in summary.items():
        ks = sorted(int(k) for k in per_k)
        # capacity = largest k whose *mean* recalls stay >= bar from the start
        # (a gap at k=4 with k=8 recovered is not a capacity reading, it is noise)
        cap = 0
        for k in ks:
            if per_k[str(k)]["mean"] >= thresholds[0] and per_k[str(k)]["holds_all_seeds"]:
                cap = k
            else:
                break
        capacity[key] = {
            "capacity": cap,
            "holds_at": [k for k in ks if per_k[str(k)]["holds_all_seeds"]],
        }
    return {"cells": summary, "capacity": capacity}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--pairs", default="1,2,4,8,16")
    parser.add_argument("--widths", default="48,96")
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--steps", type=int, default=1200)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--bar", type=float, default=0.90)
    parser.add_argument(
        "--rebind",
        action="store_true",
        help="the queried key is bound twice and the later value is correct",
    )
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument(
        "--binding",
        default="token",
        choices=("token", "h"),
        help=(
            "token: keys/values come from embeddings (capacity); "
            "h: a GRU routes (credit assignment)"
        ),
    )
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--out", default="data/intelligence_reports/state_lab.json")
    args = parser.parse_args()

    arms = [a for a in args.arms.split(",") if a]
    pairs = [int(x) for x in args.pairs.split(",")]
    widths = [int(x) for x in args.widths.split(",")]
    if args.smoke:
        arms, pairs, widths = ["additive", "delta"], [1, 4], [32]
        args.steps, args.seeds = 150, 1
    if args.binding == "token" and "gru" in arms:
        arms = [a for a in arms if a != "gru"]

    began = time.time()
    rows: List[Dict[str, float]] = []
    total = len(arms) * len(pairs) * len(widths) * args.seeds
    done = 0
    for width in widths:
        for k in pairs:
            for arm in arms:
                recalls = []
                for seed in range(args.seeds):
                    row = train_cell(
                        arm,
                        k,
                        width,
                        seed=seed,
                        steps=args.steps,
                        batch=args.batch,
                        lr=args.lr,
                        binding=args.binding,
                        rebind=args.rebind,
                        device=args.device,
                    )
                    rows.append(row)
                    recalls.append(row["recall"])
                    done += 1
                    print(
                        f"[{done}/{total}] d={width} k={k:<2} {arm:<9} "
                        f"recall={row['recall']:.3f} ({row['seconds']}s)",
                        flush=True,
                    )
                if len(recalls) > 1:
                    print(
                        f"    -> d={width} k={k} {arm}: mean={statistics.fmean(recalls):.3f} "
                        f"spread={max(recalls) - min(recalls):.3f}",
                        flush=True,
                    )

    report = summarise(rows, [args.bar])
    baseline = {
        key: per_k
        for key, per_k in report["cells"].items()
        if key.startswith("none@")
    }
    recurrent = {
        key: per_k for key, per_k in report["cells"].items() if key.startswith("gru@")
    }
    leak = max(
        [c["mean"] for per_k in baseline.values() for c in per_k.values()] or [0.0]
    )
    delta_cap = {
        d: report["capacity"].get(f"delta@d{d}", {}).get("capacity", 0) for d in widths
    }
    additive_cap = {
        d: report["capacity"].get(f"additive@d{d}", {}).get("capacity", 0) for d in widths
    }
    verdict = {
        "chance": round(1 / N_VALUES, 4),
        "max_leak_null_recall": leak,
        "task_void": leak > 0.15,
        "recurrent_state": {
            key: {k: c["mean"] for k, c in per_k.items()} for key, per_k in recurrent.items()
        },
        "capacity_delta": delta_cap,
        "capacity_additive": additive_cap,
        "rule_effect_2x_at_widest": (
            delta_cap[max(widths)] >= 2 * additive_cap[max(widths)]
            if max(widths) in delta_cap and max(widths) in additive_cap
            else None
        ),
    }
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {
            "arms": arms,
            "pairs": pairs,
            "widths": widths,
            "seeds": args.seeds,
            "steps": args.steps,
            "batch": args.batch,
            "lr": args.lr,
            "bar": args.bar,
            "binding": args.binding,
            "rebind": args.rebind,
            "n_keys": N_KEYS,
            "n_values": N_VALUES,
        },
        "verdict": verdict,
        "summary": report,
        "rows": rows,
        "total_seconds": round(time.time() - began, 1),
    }
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("\ncapacity (largest k with mean recall >= %.2f, all seeds):" % args.bar)
    for key, cap in report["capacity"].items():
        print(f"  {key:<18} capacity={cap['capacity']:<3} holds_at={cap['holds_at']}")
    print(
        f"\nno-memory max recall={leak:.3f} "
        f"(chance {1 / N_VALUES:.4f}) void={verdict['task_void']}"
    )
    print(f"delta >= 2x additive at widest width: {verdict['rule_effect_2x_at_widest']}")
    print(f"\nwrote {path} in {out['total_seconds']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
