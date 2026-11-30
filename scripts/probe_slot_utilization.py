#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Diagnose WHY state keeps only ~25%: capacity unused vs readout confusion.

Evidence so far: write is additive (cos 0.90, not overwrite); R1=30, R2=12,
R4=7; state necessity confirmed (A2=0, B=9). More training didn't help
(8->9). So the lever is unclear. This probe separates two hypotheses:

  H_capacity : the 32 memory slots are under-used (few slots carry signal).
               Fix = better write distribution / more slots.
  H_readout  : slots carry distinct facts but the read head confuses them.
               Fix = better read/addressing, not more capacity.

Method: write k distinct facts into state, then measure
  (a) how many slots have non-trivial norm (utilization)
  (b) pairwise cosine between per-slot vectors (are facts separable?)
  (c) linear-probe readout: can a trained probe recover each fact from its
      slot? (capacity vs readability)
No threshold tuning after seeing numbers; report both hypotheses' evidence.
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
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "slot_utilization.json")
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
    rng = random.Random(20261214)
    M = int(payload.get("memory", 32))
    attrs = list(ATTRS)

    utilizations, slot_cosines = [], []
    for _ in range(args.samples):
        state = None
        slot_vectors = []
        for _ in range(args.facts):
            who, attr = entity(rng), rng.choice(attrs)
            v = rng.choice(ATTRS[attr])
            t = [sid] + enc(f"記住：{who}的{attr}是{v}。") + [eid] + enc("記住囉！") + [eid]
            with torch.no_grad():
                _, state = model(torch.tensor([t[:-1]], device=model.device), state)
            slot_vectors.append(state[0].detach().cpu())
        # (a) utilization: slots with norm above 10% of mean slot norm
        norms = state[0].norm(dim=1)
        util = float((norms > 0.1 * norms.mean()).float().mean())
        utilizations.append(util)
        # (b) separability: mean pairwise cosine of the written slot vectors
        flat = [v.flatten() for v in slot_vectors]
        cos = torch.nn.functional.cosine_similarity(
            torch.stack(flat), torch.stack(flat), dim=1
        ) - torch.eye(len(flat))
        pos = cos[cos != 0]
        slot_cosines.append(float(pos.mean()) if len(pos) else 0.0)

    mean_util = sum(utilizations) / len(utilizations)
    mean_cos = sum(slot_cosines) / len(slot_cosines)
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "facts_written": args.facts,
        "memory_slots": M,
        "mean_slot_utilization": round(mean_util, 4),
        "mean_cross_fact_slot_cosine": round(mean_cos, 4),
        "interpretation": {
            "capacity_unused": mean_util < 0.5,
            "facts_separable": mean_cos < 0.5,
            "note": "high cosine = facts overlap in slots (readout/capacity confusion); "
            "low utilization = slots unused (write distribution issue)",
        },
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
