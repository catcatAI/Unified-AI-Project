#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βγ] [A] [L3-L5]
# LAYER: learning
# =============================================================================
"""probe_slot_memory_write_rule: the §6 grid, run on the production class.

Why this exists
---------------
``state_lab`` §6 showed that at k=8, with one controller and one state budget,
the write rule decided the score: a softmax-over-slots write held 0.231 and a
one-slot content write held 0.963. That grid used the lab's own model classes.
The production core (``ai.core.stateful_decoder.SlotMemoryCore``) now carries
the same switch, and the first attempt to measure it end to end failed for a
reason that had nothing to do with the write rule: the round-7 char-level task
never learned to spell a value at all (dev exact 0.001 after 100 epochs), so
"what goes into a slot" could not separate the two arms.

This script removes that confound instead of guessing around it. It keeps

* the **task**: ``state_lab.make_batch`` itself is imported, not re-implemented,
  so the episodes, the key/value/filler layout and the query position are
  identical to the grid that produced 0.231 / 0.963;
* the **readout shape**: ``state_lab`` scores a single token - the value in
  ``[B, N_VALUES]`` at the query position - so no decoding is involved;
* the **training budget**: the same ``AdamW``, gradient clip, batch and step
  count as ``state_lab.train_cell``;

and changes exactly one thing: which class holds the store. ``blend`` and
``content`` are the production ``SlotMemoryCore``; ``ablated`` is the same class
with ``memory=False`` (every parameter kept, read forced to zero, no writes), so
"the store is what answered" is measured rather than assumed.

Pre-registered before the run (do not move these afterwards)
------------------------------------------------------------
* chance = 1 / ``N_VALUES`` = 0.0625 (an answer can only be one of 16 values).
* **primary gate**: at k=8, ``content - blend >= 0.15`` on **both** seeds
  (the §6 gate; a single seed is not a result).
* **usable bar**: ``content`` at k=8 reaches **0.60** - below that the rule is
  merely less bad, and calling it a fix would be an overclaim.
* k=4 is a **control on the instrument**, not a result: if ``blend`` cannot hold
  4 facts here either, the task/budget is wrong and the k=8 comparison means
  nothing; that outcome is reported as a void grid, not as a finding.
* no per-arm tuning. Same width, slots, steps, lr and seed for every arm. If an
  arm fails, it does not get a second setting.

Result, as run (2026-12-01) - recorded next to the gate, not after the fact
-------------------------------------------------------------------------
The store geometry in the first launch was wrong (``slots = 8`` with k = 8 means
24 writes into 8 slots, so a single-slot rule must overwrite a fact inside the
episode); no ``content`` cell had run when that was caught, and the fix is the
``geometry()`` note above. With the instrument's geometry:

* gate FAILED: worst-seed ``content - blend`` = -0.023 (needed >= +0.15);
  ``content`` at k=8 bottomed at 0.209 (usable bar 0.60).
* ``blend`` reached 0.2324 at k=8, and ``state_lab``'s ``slots`` got 0.231 on the
  same cell - the probe reproduces the instrument.
* all three arms are within 0.011 of each other (k=8: 0.216 / 0.227 / 0.224),
  so the store is not being used at all, by either rule.
* why (measured, see ``store_shape``): ``content`` does address 13.6 distinct
  slots, but the query-time read is flat - ``attention_max`` 0.028 against a
  uniform 1/48 = 0.021, entropy 3.852 against 3.871, and the learned multiplier
  drifts *down* from 4.0 to 2.49. Forcing the read sharp (``--read-scale 800``)
  gives ``attention_max`` 0.996 and recall 0.199: by then the write gate has
  closed and the slots are empty (occupied 4.5/48, mean key norm 0.054).

The read prior and the write strength are therefore the binding constraint on
this class, not the write rule. ``--read-scale`` exists for that diagnosis only;
it is not part of the grid and must not be used to re-open the gate.

Usage::

    ./.venv/bin/python scripts/probe_slot_memory_write_rule.py --smoke
    ./.venv/bin/python scripts/probe_slot_memory_write_rule.py \\
        --pairs 4,8 --seeds 2 --steps 1200 --width 96
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import state_lab as lab  # noqa: E402  (the task, imported so it cannot drift)

ARMS = ("ablated", "blend", "content")
EMB = 32


def geometry(width: int) -> Dict[str, int]:
    """Store size taken from the instrument, not from the product defaults.

    The first launch of this probe used ``slots=8`` with k=8. That is not a
    write-rule cell: an episode at k=8 is ``8 * (2 + 2 filler) + 2 = 34`` long
    and 32 of those positions are key/value/filler tokens before the query, all
    of which write. A single-slot rule therefore must overwrite a fact within
    the episode no matter how good the rule is - it would have failed on
    **capacity**, and the number would have been read as "the content rule does
    not help". No content cell had finished, so nothing was reported from it.

    ``state_lab`` sizes the store as ``slots = width // 2`` with ``slot_dim =
    value_dim = width`` (2 * 48 * 96 = 9,216 state floats at width 96). These
    are exactly those numbers, so the only remaining difference from the §6 grid
    is the class holding the store.
    """
    return {"slots": max(2, width // 2), "slot_dim": width, "value_dim": width}


GATE_K = 8
GATE_MARGIN = 0.15
GATE_USABLE = 0.60
CHANCE = 1.0 / 16.0


def _torch() -> Any:
    import torch

    return torch


def build_core(
    rule: str,
    width: int,
    seed: int,
    device: str,
    *,
    normalize_keys: bool = False,
    read_uses_sqrt: bool = True,
    write_gate_bias: Optional[float] = None,
) -> Any:
    """The production core, one switch. ``ablated`` keeps every parameter."""
    from ai.core.stateful_decoder import SlotMemoryCore

    memory = rule != "ablated"
    size = geometry(width)
    core = SlotMemoryCore(
        lab.VOCAB,
        hidden=width,
        emb=EMB,
        chunk_seconds=60.0,
        seed=seed,
        device=device,
        slots=size["slots"],
        slot_dim=size["slot_dim"],
        value_dim=size["value_dim"],
        memory=memory,
        write_rule="blend" if rule == "ablated" else rule,
        normalize_keys=normalize_keys,
        read_uses_sqrt=read_uses_sqrt,
    )
    if write_gate_bias is not None:
        with _torch().no_grad():
            core.write_gate.bias.fill_(float(write_gate_bias))
    return core


def query_logits(core: Any, tokens: Any) -> Any:
    """``[B, N_VALUES]`` at the query position.

    ``ai_step`` reads before it writes, so this is the store's answer to the
    query key, not one contaminated by the query key's own write. Slicing the
    value range makes the objective identical to ``state_lab``'s head.
    """
    logits, _ = core.ai_step(tokens, core.init_state(int(tokens.shape[0])))
    return logits[:, -1, lab.VAL0 : lab.VAL0 + lab.N_VALUES]


def store_shape(core: Any, tokens: Any) -> Dict[str, float]:
    """Occupancy read off ``slot_k``: how many addresses the store really holds.

    A write that spreads a softmax over every slot leaves every slot non-zero but
    they are all scaled copies of one mixture, so "occupied" is not "addressed".
    Two slots count as distinct only if their keys differ by cosine >= 0.9 - the
    same threshold the content rule uses to decide a hit.

    It also reports how *focused* the read is at the query position. A store that
    holds the value but reads a uniform mixture of 48 slots cannot return it, and
    the trainer's cheapest move is then to ignore the store altogether - which
    looks exactly like "the write rule does not help". ``attention_max`` of
    ``1 / slots`` is a flat read; ``read_scale`` is the learned multiplier
    (``exp(log_read_scale)``) that is supposed to make it sharp.
    """
    torch = _torch()
    with torch.no_grad():
        _, state, trace = core.ai_step(
            tokens, core.init_state(int(tokens.shape[0])), return_trace=True
        )
        keys = state.tensors["slot_k"]
        # memory=False leaves no attention to inspect, and there is nothing to
        # report for it: a disabled store does not read.
        raw = None if trace is None else trace.get("attention")
        attention = None if raw is None else raw[:, -1, :]
        if attention is None:
            peak = keys.new_zeros(0)
            entropy = keys.new_zeros(0)
        else:
            peak = attention.max(dim=-1).values
            entropy = -(attention.clamp_min(1e-9).log() * attention).sum(dim=-1)
        norms = keys.norm(dim=-1)
        unit = torch.nn.functional.normalize(keys, dim=-1)
        similarity = torch.bmm(unit, unit.transpose(1, 2))
        eye = torch.eye(core.slots, dtype=torch.bool).unsqueeze(0)
        off_diagonal = torch.where(~eye, similarity, torch.full_like(similarity, -1.0))
        nearest = off_diagonal.max(dim=-1).values
        distinct = (norms > 1e-6) & (nearest < 0.9)
    return {
        "occupied_slots": float((norms > 1e-6).sum(dim=-1).float().mean()),
        "distinct_keys": float(distinct.sum(dim=-1).float().mean()),
        "mean_key_norm": float(norms.mean()),
        "attention_max": float(peak.mean()) if peak.numel() else 0.0,
        "attention_entropy": float(entropy.mean()) if entropy.numel() else 0.0,
        "read_scale": (
            float(torch.exp(core.log_read_scale)) if hasattr(core, "log_read_scale") else 0.0
        ),
    }


# ANGELA-MATRIX: [L3] [βγ] [A] [L3]
def train_cell(
    rule: str,
    k: int,
    *,
    seed: int,
    steps: int,
    batch: int,
    lr: float,
    width: int,
    device: str,
    read_scale: Optional[float] = None,
    normalize_keys: bool = False,
    read_uses_sqrt: bool = True,
    write_gate_bias: Optional[float] = None,
    eval_episodes: int = 512,
) -> Dict[str, Any]:
    """One (arm, k, seed) cell. Mirrors ``state_lab.train_cell`` step for step."""
    torch = _torch()
    rng = random.Random(seed)
    torch.manual_seed(seed + 1)
    core = build_core(
        rule,
        width,
        seed,
        device,
        normalize_keys=normalize_keys,
        read_uses_sqrt=read_uses_sqrt,
        write_gate_bias=write_gate_bias,
    )
    if read_scale is not None:
        # Exploration only: the read multiplier is an initialisation prior, and
        # this overrides it for one cell without touching the production file.
        import math as _math

        with torch.no_grad():
            core.log_read_scale.fill_(_math.log(read_scale))
    opt = torch.optim.AdamW(core.parameters(), lr=lr)
    lossf = torch.nn.CrossEntropyLoss()
    core.train()
    curve: List[float] = []
    began = time.time()
    for step in range(steps):
        tokens, targets = lab.make_batch(k, batch, rng)
        logits = query_logits(core, tokens.to(device))
        loss = lossf(logits, targets.to(device))
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(core.parameters(), 1.0)
        opt.step()
        if (step + 1) % max(1, steps // 4) == 0:
            curve.append(round(float(loss.detach()), 4))

    core.eval()
    eval_rng = random.Random(seed + 7777)
    hits = 0
    first_tokens: Optional[Any] = None
    with torch.no_grad():
        for _ in range(eval_episodes // 64):
            tokens, targets = lab.make_batch(k, 64, eval_rng)
            pred = query_logits(core, tokens.to(device)).argmax(dim=-1).cpu()
            hits += int((pred == targets).sum())
            if first_tokens is None:
                first_tokens = tokens.to(device)
        shape = store_shape(core, first_tokens)
    return {
        "recall": round(hits / float(eval_episodes), 4),
        "loss_curve": curve,
        "store": {name: round(value, 3) for name, value in shape.items()},
        "param_count": int(core.parameter_count()),
        "write_rule": getattr(core, "write_rule", "n/a"),
        "read_scale_init": read_scale,
        "seconds": round(time.time() - began, 1),
    }


def run(args: argparse.Namespace) -> Dict[str, Any]:
    import torch  # noqa: F401  (fail early with a clear message)

    device = args.device
    ks = [int(part) for part in str(args.pairs).split(",") if part.strip()]
    cells: List[Dict[str, Any]] = []
    for rule in [arm.strip() for arm in args.arms.split(",") if arm.strip()]:
        if rule not in ARMS:
            raise SystemExit(f"unknown arm {rule!r}; choose from {ARMS}")
        for k in ks:
            for offset in range(args.seeds):
                seed = args.seed + offset
                cell = train_cell(
                    rule,
                    k,
                    seed=seed,
                    steps=args.steps,
                    batch=args.batch,
                    lr=args.lr,
                    width=args.width,
                    device=device,
                    read_scale=args.read_scale,
                    normalize_keys=args.normalize_keys,
                    read_uses_sqrt=not args.no_sqrt,
                    write_gate_bias=args.write_gate_bias,
                )
                cell.update({"arm": rule, "k": k, "seed": seed})
                cells.append(cell)
                print(
                    f"  {rule:8s} k={k:<2d} seed={seed} recall={cell['recall']:.4f} "
                    f"distinct={cell['store']['distinct_keys']:.1f} "
                    f"occupied={cell['store']['occupied_slots']:.1f} ({cell['seconds']}s)",
                    flush=True,
                )

    def mean_of(rule: str, k: int, field: str = "recall") -> Optional[float]:
        values = [c[field] for c in cells if c["arm"] == rule and c["k"] == k]
        return round(sum(values) / len(values), 4) if values else None

    def min_of(rule: str, k: int, field: str = "recall") -> Optional[float]:
        values = [c[field] for c in cells if c["arm"] == rule and c["k"] == k]
        return round(min(values), 4) if values else None

    summary: Dict[str, Any] = {}
    for k in ks:
        summary[f"k={k}"] = {f"{rule}_mean": mean_of(rule, k) for rule in ARMS}
        summary[f"k={k}"]["blend_min"] = min_of("blend", k)
        summary[f"k={k}"]["content_min"] = min_of("content", k)

    gate: Dict[str, Any] = {"k": GATE_K, "margin": GATE_MARGIN, "usable_bar": GATE_USABLE}
    diffs = [
        c["recall"] - b["recall"]
        for c in cells
        for b in cells
        if c["arm"] == "content"
        and b["arm"] == "blend"
        and c["k"] == GATE_K == b["k"]
        and c["seed"] == b["seed"]
    ]
    content_k = [c["recall"] for c in cells if c["arm"] == "content" and c["k"] == GATE_K]
    blend_k = [c["recall"] for c in cells if c["arm"] == "blend" and c["k"] == GATE_K]
    if diffs:
        gate["content_minus_blend_per_seed"] = [round(d, 4) for d in diffs]
        gate["worst_seed_diff"] = round(min(diffs), 4)
        gate["passes_margin"] = bool(min(diffs) >= GATE_MARGIN)
    else:
        gate["passes_margin"] = None
    if content_k:
        gate["content_k8_min"] = round(min(content_k), 4)
        gate["passes_usable"] = bool(min(content_k) >= GATE_USABLE)
    else:
        gate["passes_usable"] = None
    gate["instrument_control"] = {
        "k": 4,
        "blend_mean": mean_of("blend", 4),
        "note": "blend must hold 4 facts here, else the grid is void (see the docstring)",
    }

    return {
        "task": "state_lab.make_batch (imported, not re-implemented)",
        "class": "ai.core.stateful_decoder.SlotMemoryCore",
        "chance": CHANCE,
        "config": {
            "arms": ARMS,
            "pairs": ks,
            "seeds": args.seeds,
            "seed0": args.seed,
            "steps": args.steps,
            "batch": args.batch,
            "lr": args.lr,
            "width": args.width,
            **geometry(args.width),
            "emb": EMB,
            "device": device,
            "read_scale_override": args.read_scale,
            "normalize_keys": args.normalize_keys,
            "read_uses_sqrt": not args.no_sqrt,
            "write_gate_bias": args.write_gate_bias,
        },
        "cells": cells,
        "summary": summary,
        "gate": gate,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="The state_lab §6 write-rule comparison, on the production core."
    )
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--pairs", default="4,8")
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--steps", type=int, default=1200)
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--lr", type=float, default=3e-3)
    parser.add_argument("--width", type=int, default=96)
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--read-scale",
        type=float,
        default=None,
        help="override the read multiplier init (exploration, not part of the grid)",
    )
    parser.add_argument(
        "--normalize-keys",
        action="store_true",
        help="renormalise slot keys after each write, lab slots_hard style",
    )
    parser.add_argument(
        "--no-sqrt",
        action="store_true",
        help="do not divide the read score by sqrt(slot_dim) (lab has no sqrt)",
    )
    parser.add_argument(
        "--write-gate-bias",
        type=float,
        default=None,
        help="override write_gate.bias init (exploration); default -2.0",
    )
    parser.add_argument(
        "--out", default="data/intelligence_reports/slot_write_rule_production.json"
    )
    parser.add_argument("--smoke", action="store_true", help="30 steps, 1 seed, k=4 only")
    args = parser.parse_args(argv)

    if args.smoke:
        args.steps = 30
        args.seeds = 1
        args.pairs = "4"

    print("SLOT MEMORY WRITE-RULE PROBE (production core)", flush=True)
    report = run(args)
    path = Path(args.out)
    if not path.is_absolute():
        path = REPO_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 60)
    for key, row in report["summary"].items():
        print(
            f"{key}: blend={row.get('blend_mean')} content={row.get('content_mean')} "
            f"ablated={row.get('ablated_mean')}"
        )
    gate = report["gate"]
    print(
        f"gate: worst-seed content-blend = {gate.get('worst_seed_diff')} "
        f"(need >= {GATE_MARGIN}) -> {gate.get('passes_margin')}"
    )
    print(
        f"usable: content k=8 min = {gate.get('content_k8_min')} "
        f"(need >= {GATE_USABLE}) -> {gate.get('passes_usable')}"
    )
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
