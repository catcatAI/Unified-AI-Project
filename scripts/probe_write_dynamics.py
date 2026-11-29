#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Is write OVERWRITING or ACCUMULATING? (cheap, no training)

multiwrite improved R2 (1->12) and removed out-of-set corruption, but R4 only
2->7. Hypothesis: `new_state = mem_write(write_hidden)` RECOMPUTES all 32 slots
from the current turn -- so a second write replaces the first rather than
appending. More training makes the replacement smarter, but it never becomes a
true multi-fact container. This probe measures state geometry directly:

  s1 = write(fact A) from zero state
  s2 = write(fact B) FROM s1
  cos(s1, s2) and ||s2 - s1|| / ||s1||  -> overwrite vs accumulate
  per-slot: how many of 32 rows changed materially (> 0.1 relative)
  also: does the state for A appear unchanged when B is written to a DIFFERENT
        slot (we cannot target slots; we just measure the natural dynamics).

Pre-registered reading: cos(s1,s2) < 0.3 and >24/32 slots change => OVERWRITE
dominates; then more training is the wrong lever and a write mechanism change
(append/addressing, e.g. MEMORYLLM-style) is needed. cos > 0.8 => accumulate;
then more training IS reasonable. Report numbers, no tuning.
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
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_multiwrite_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=20)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "write_dynamics.json"),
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
    rmt = GatedQwenRMT(peft, int(payload.get("memory", 32)))
    rmt.load_state_dict(payload["state_dict"], strict=False)
    rmt = rmt.to(torch.device(args.device))
    rmt.eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    start, eos = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(20261209)
    attrs = list(ATTRS)

    def write(state, u, a):
        t = [start] + enc(u) + [eos] + enc(a) + [eos]
        with torch.no_grad():
            _, s = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        return s

    cos_vals, rel_diffs, changed_slots = [], [], []
    for _ in range(args.samples):
        who, attr = entity(rng), rng.choice(attrs)
        v = rng.choice(ATTRS[attr])
        s1 = write(None, f"記住：{who}的{attr}是{v}。", "記住囉！")
        who2, attr2 = entity(rng), rng.choice(attrs)
        v2 = rng.choice(ATTRS[attr2])
        s2 = write(s1, f"記住：{who2}的{attr2}是{v2}。", "記住囉！")
        # flatten for cosine (per batch item 0)
        a, b = s1[0].flatten(), s2[0].flatten()
        cos = torch.nn.functional.cosine_similarity(a, b, dim=0).item()
        rel = ((b - a).norm() / (a.norm() + 1e-8)).item()
        row_rel = (s2[0] - s1[0]).norm(dim=1) / (s1[0].norm(dim=1) + 1e-8)
        changed = int((row_rel > 0.1).sum().item())
        cos_vals.append(cos)
        rel_diffs.append(rel)
        changed_slots.append(changed)

    n = len(cos_vals)
    mean_cos = sum(cos_vals) / n
    mean_rel = sum(rel_diffs) / n
    mean_changed = sum(changed_slots) / n
    overwrite_dominates = mean_cos < 0.3 and mean_changed > 24
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "samples": n,
        "mean_cos_s1_s2": round(mean_cos, 4),
        "mean_relative_change": round(mean_rel, 4),
        "mean_slots_changed_gt_0.1": round(mean_changed, 1),
        "total_slots": int(payload.get("memory", 32)),
        "overwrite_dominates": overwrite_dominates,
        "pre_registered": "cos<0.3 AND >24/32 slots changed => OVERWRITE; else accumulate",
        "lever_if_overwrite": "change write mechanism (append/addressing), more training won't fix",
        "lever_if_accumulate": "more training is reasonable",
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
