#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Isolate WHY duty-day state failed: single write vs repeated writes.

duty-day 1-day smoke showed B(state) 0/9 vs A(history) 4/9, and the state
produced values NOT in the taught candidate set ('粉紅'/'粉紅色'), i.e. content
corruption, not merely choosing a wrong candidate. This probe separates:
  R1 : teach ONE fact, ask immediately (known ~25/30 from earlier gates)
  Rk : teach ONE fact, then k-1 UNRELATED writes, then ask the first fact
       (k = 2, 4, 6 -> the duty-day has ~4 writes before quiz)
  CORR: teach a fact, then teach a CORRECTION with a different value, ask.
If Rk degrades sharply with k, the RMT write head OVERWRITES/INTERFERES across
turns -- a state-accumulation defect, which is fatal to the whole "durable
individual state" idea until fixed (and exactly GPT's "historical inertia").
Pre-registered: report each arm; no threshold tuning after seeing numbers.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import torch
from peft import LoraConfig, get_peft_model  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument(
        "--no-write-on-ask",
        action="store_true",
        help="read-only question turns: do not write/evict a slot while asking (default: historical write)",
    )
    p.add_argument(
        "--key-mode",
        choices=("proj", "content"),
        default="proj",
        help="slot address key: proj (historical) or content (the written fact itself)",
    )
    p.add_argument(
        "--read-address",
        action="store_true",
        help="weight slots by query-key attention at read time",
    )
    p.add_argument(
        "--empty-init",
        choices=("zeros", "mem"),
        default="zeros",
        help="empty-slot read init: zeros (historical) or mem (avoids NaN backward)",
    )
    p.add_argument(
        "--hard-read",
        action="store_true",
        help="one-hot the learned slot weights (read only the top-1 slot)",
    )
    p.add_argument(
        "--recency-read",
        action="store_true",
        help="add a learned per-age vector to each slot's read",
    )
    p.add_argument(
        "--recency-order",
        action="store_true",
        help="present the read slots newest-first (write order unchanged)",
    )
    p.add_argument(
        "--version-read",
        action="store_true",
        help="use the learned per-age vector in the read address key (needs --read-address)",
    )
    p.add_argument(
        "--version-top1",
        action="store_true",
        help="read only the newest slot (models externalising older memories)",
    )
    p.add_argument(
        "--two-tier",
        action="store_true",
        help="hot slots + retrieval slots filled from an external store of evicted memories",
    )
    p.add_argument("--hot-slots", type=int, default=2)
    p.add_argument(
        "--two-tier-dedup",
        action="store_true",
        help="version-aware retrieval: keep only the newest of near-identical stored entries",
    )
    p.add_argument(
        "--two-tier-dedup-hot",
        action="store_true",
        help="retrieval also skips entries superseded by a version still hot",
    )
    p.add_argument(
        "--label-dims",
        type=int,
        default=0,
        help="reserve the last N memory dims as an in-container label area (time in dim -1)",
    )
    p.add_argument(
        "--dump-write-keys",
        default=None,
        help="optional path: save raw write-block means (CORR original/corrected + unrelated facts)",
    )
    p.add_argument(
        "--slot-rule",
        choices=("content", "round_robin", "round_robin_hit", "fifo"),
        default="content",
        help=(
            "write rule: content addressing (current), round_robin (pre-2026-12-01), "
            "or round_robin_hit (round-robin plus hit-overwrite)"
        ),
    )
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "state_accumulation.json"),
    )
    args = p.parse_args()

    base = AutoModelForCausalLM.from_pretrained(
        args.base, dtype=torch.float32, trust_remote_code=True
    )
    peft = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.adapter, map_location="cpu", weights_only=False)
    rmt = GatedQwenRMT(
        peft,
        int(payload.get("memory", 32)),
        slots=int(payload.get("slots", 1)),
        key_mode=args.key_mode,
        read_address=args.read_address,
        empty_init=args.empty_init,
        hard_read=args.hard_read,
        slot_rule=args.slot_rule,
        recency_read=args.recency_read,
        recency_order=args.recency_order,
        version_read=args.version_read,
        version_top1=args.version_top1,
        two_tier=args.two_tier,
        hot_slots=args.hot_slots,
        two_tier_dedup=args.two_tier_dedup,
        two_tier_dedup_hot=args.two_tier_dedup_hot,
        label_dims=args.label_dims,
    )
    rmt.load_state_dict(payload["state_dict"], strict=False)
    rmt = rmt.to(torch.device(args.device))
    rmt.eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    start, eos = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(20261206)
    attrs = list(ATTRS)

    def write(state, u, a):
        t = [start] + enc(u) + [eos] + enc(a) + [eos]
        with torch.no_grad():
            _, state = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        return state, int(getattr(rmt, "last_written_slot", 0))

    def ask(state, q):
        """Return (answer text, read weights of the first question pass)."""
        ids = [start] + enc(q) + [eos]
        g = list(ids)
        first = None
        with torch.no_grad():
            for _ in range(40):
                logits, _ = rmt(
                    torch.tensor([g], device=rmt.device), state, write=not args.no_write_on_ask
                )
                if first is None:
                    first = getattr(rmt, "last_read_weights", None)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip(), first

    arms = {f"R{k}": {"hit": 0, "out_of_set": 0, "address_hit": 0} for k in (1, 2, 4, 6)}
    # old/new/neither splits a CORR failure into "read the superseded value"
    # (a recency problem) vs "read neither" (a decoding problem).
    arms["CORR"] = {
        "hit": 0,
        "out_of_set": 0,
        "address_hit": 0,
        "old": 0,
        "new": 0,
        "neither": 0,
    }
    key_dump = []
    for _ in range(args.samples):
        who = entity(rng)
        attr = rng.choice(attrs)
        value = rng.choice(ATTRS[attr])
        q = f"{who}的{attr}是什麼？"
        teach = f"記住：{who}的{attr}是{value}。"
        other_means = []

        for k in (1, 2, 4, 6):
            state, target_slot = write(None, teach, "記住囉！")
            for j in range(1, k):
                state, _ = write(
                    state,
                    f"記住：{entity(rng)}的{rng.choice(attrs)}是"
                    f"{rng.choice(ATTRS[rng.choice(attrs)])}。",
                    "記住囉！",
                )
                if k == 4:
                    other_means.append(rmt.last_write_mean[0].clone())
            got, weights = ask(state, q)
            arms[f"R{k}"]["hit"] += int(value in got)
            arms[f"R{k}"]["out_of_set"] += int(got.strip() not in ATTRS[attr])
            arms[f"R{k}"]["address_hit"] += int(
                weights is not None and int(weights.argmax()) == target_slot
            )

        # correction arm: teach v1, then correct to v2, ask
        v1 = rng.choice(ATTRS[attr])
        v2 = rng.choice([x for x in ATTRS[attr] if x != v1])
        state, _ = write(None, f"記住：{who}的{attr}是{v1}。", "記住囉！")
        orig_mean = rmt.last_write_mean[0].clone()
        state, target_slot = write(state, f"更正：{who}的{attr}其實是{v2}。", "了解，已更正。")
        corr_mean = rmt.last_write_mean[0].clone()
        if args.dump_write_keys:
            key_dump.append(
                {
                    "corr_orig": orig_mean,
                    "corr_new": corr_mean,
                    "others": (
                        torch.stack(other_means)
                        if other_means
                        else torch.empty(0, orig_mean.shape[-1])
                    ),
                }
            )
        got, weights = ask(state, q)
        arms["CORR"]["hit"] += int(v2 in got)
        arms["CORR"]["out_of_set"] += int(got.strip() not in ATTRS[attr])
        arms["CORR"]["old"] += int(v1 in got and v2 not in got)
        arms["CORR"]["new"] += int(v2 in got)
        arms["CORR"]["neither"] += int(v1 not in got and v2 not in got)
        arms["CORR"]["address_hit"] += int(
            weights is not None and int(weights.argmax()) == target_slot
        )

    if args.dump_write_keys:
        target = Path(args.dump_write_keys)
        target.parent.mkdir(parents=True, exist_ok=True)
        torch.save(key_dump, target)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        # Which switches produced this report. Without this a reader cannot
        # tell the historical arm from a read-only/content-key rerun.
        "config": {
            "key_mode": args.key_mode,
            "read_address": args.read_address,
            "empty_init": args.empty_init,
            "no_write_on_ask": args.no_write_on_ask,
            "hard_read": args.hard_read,
            "slot_rule": args.slot_rule,
            "recency_read": args.recency_read,
            "recency_order": args.recency_order,
            "version_read": args.version_read,
            "version_top1": args.version_top1,
            "two_tier": args.two_tier,
            "hot_slots": args.hot_slots,
            "two_tier_dedup": args.two_tier_dedup,
            "two_tier_dedup_hot": args.two_tier_dedup_hot,
            "label_dims": args.label_dims,
        },
        "arms": {
            k: {
                "hit": f"{v['hit']}/{args.samples}",
                "answer_outside_taught_set": f"{v['out_of_set']}/{args.samples}",
                **(
                    {"read_address_top1": f"{v['address_hit']}/{args.samples}"}
                    if args.read_address
                    else {}
                ),
                **(
                    {
                        "answer_has_old_value": f"{v['old']}/{args.samples}",
                        "answer_has_new_value": f"{v['new']}/{args.samples}",
                        "answer_has_neither": f"{v['neither']}/{args.samples}",
                    }
                    if k == "CORR"
                    else {}
                ),
            }
            for k, v in arms.items()
        },
        "note": "Rk = one target fact + (k-1) unrelated writes; CORR = teach then correct",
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
