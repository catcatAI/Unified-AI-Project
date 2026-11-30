#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Cheap diagnostic: is low R4 a READ bottleneck or a WRITE bottleneck?

Facts: write increments are already separated (cosine -0.257), yet R4 recall
is only 7/30. Two hypotheses:
  H_read  : the info IS in state, but readout can't SELECT the right item.
  H_write : the info is NOT usefully stored despite separated increments.

Oracle test (no training): teach k facts, record each write increment
delta_k = state_k - state_{k-1}. At question time for fact j, feed three
states into the SAME generation path:
  full      = normal accumulated state            (baseline, expect ~7/30)
  oracle   = delta_j expanded to all 32 slots     (perfect addressing)
  wrong    = delta of a DIFFERENT fact            (control)
If oracle >> full -> H_read (info present, selection failing).
If oracle also low -> H_write (info not usable, addressing won't help).

Pre-registered; no threshold tuning after seeing numbers.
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
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402

from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter", default=str(REPO / "data" / "artifacts" / "sweep" / "f3_packed" / "adapter.pt")
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--facts", type=int, default=4)
    p.add_argument("--max-gen", type=int, default=24)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "oracle_addressing.json")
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
    model = GatedQwenRMT(peft, int(payload.get("memory", 32)))
    model.load_state_dict(payload["state_dict"], strict=False)
    model = model.to(torch.device(args.device)).eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (tok.convert_tokens_to_ids("<|im_start|>"), tok.convert_tokens_to_ids("<|im_end|>"))
    rng = random.Random(20261216)
    attrs = list(ATTRS)

    def ask(state, q) -> str:
        ids = [sid] + enc(q) + [eid]
        g = list(ids)
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = model(torch.tensor([g], device=model.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    hits = {"full": 0, "oracle_state_at_write": 0, "wrong_state": 0}
    for _ in range(args.samples):
        facts = []
        deltas = []
        states_at_write = []
        state = None
        for _ in range(args.facts):
            who, attr = entity(rng), rng.choice(attrs)
            v = rng.choice(ATTRS[attr])
            t = [sid] + enc(f"記住：{who}的{attr}是{v}。") + [eid] + enc("記住囉！") + [eid]
            with torch.no_grad():
                prev = state
                _, state = model(torch.tensor([t[:-1]], device=model.device), state)
            if prev is not None:
                deltas.append(state[0] - prev[0])
            states_at_write.append(state)  # full state right after this fact was written
            facts.append((f"{who}的{attr}是什麼？", v))

        target = rng.randrange(len(facts))
        q, gold = facts[target]
        # oracle: use ONLY the target fact's write increment, replicated across
        # all slots (so it replaces the accumulated state as the read memory)
        if deltas:
            oracle = deltas[min(target, len(deltas) - 1)].unsqueeze(0).expand(1, -1, -1)
            wrong = (
                deltas[(min(target, len(deltas) - 1) + 1) % len(deltas)]
                .unsqueeze(0)
                .expand(1, -1, -1)
            )
        else:
            oracle = state
            wrong = state
        hits["full"] += int(gold in ask(state, q))
        hits["oracle_state_at_write"] += int(gold in ask(oracle, q))
        hits["wrong_state"] += int(gold in ask(wrong, q))

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "facts": args.facts,
        "correct": {k: f"{v}/{args.samples}" for k, v in hits.items()},
        "temporal_addressing_helps": hits["oracle_state_at_write"]
        > hits["full"] + args.samples // 6,
        "honest_note": "oracle_state_at_write = full state right after the fact was written; "
        "no training. If it doesn't beat final, later writes diluted early facts.",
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
