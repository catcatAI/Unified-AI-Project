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
        return state

    def ask(state, q) -> str:
        ids = [start] + enc(q) + [eos]
        g = list(ids)
        with torch.no_grad():
            for _ in range(40):
                logits, _ = rmt(
                    torch.tensor([g], device=rmt.device), state, write=not args.no_write_on_ask
                )
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    arms = {f"R{k}": {"hit": 0, "out_of_set": 0} for k in (1, 2, 4, 6)}
    arms["CORR"] = {"hit": 0, "out_of_set": 0}
    for _ in range(args.samples):
        who = entity(rng)
        attr = rng.choice(attrs)
        value = rng.choice(ATTRS[attr])
        q = f"{who}的{attr}是什麼？"
        teach = f"記住：{who}的{attr}是{value}。"

        for k in (1, 2, 4, 6):
            state = write(None, teach, "記住囉！")
            for j in range(1, k):
                state = write(
                    state,
                    f"記住：{entity(rng)}的{rng.choice(attrs)}是"
                    f"{rng.choice(ATTRS[rng.choice(attrs)])}。",
                    "記住囉！",
                )
            got = ask(state, q)
            arms[f"R{k}"]["hit"] += int(value in got)
            arms[f"R{k}"]["out_of_set"] += int(got.strip() not in ATTRS[attr])

        # correction arm: teach v1, then correct to v2, ask
        v1 = rng.choice(ATTRS[attr])
        v2 = rng.choice([x for x in ATTRS[attr] if x != v1])
        state = write(None, f"記住：{who}的{attr}是{v1}。", "記住囉！")
        state = write(state, f"更正：{who}的{attr}其實是{v2}。", "了解，已更正。")
        got = ask(state, q)
        arms["CORR"]["hit"] += int(v2 in got)
        arms["CORR"]["out_of_set"] += int(got.strip() not in ATTRS[attr])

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
        },
        "arms": {
            k: {
                "hit": f"{v['hit']}/{args.samples}",
                "answer_outside_taught_set": f"{v['out_of_set']}/{args.samples}",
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
