#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Correct the measurement: absolute-state cosine vs per-slot delta cosine.

freebuff caught (2026-11-30): probe_slot_utilization stored the WHOLE state
after each write and called it "cross-fact slot cosine". Because state is
recursive (state_k = f(prompt_k, state_{k-1})), that number (~0.77) measures
accumulated drift, NOT whether distinct facts occupy distinct slots. The
"representation overlap" root cause was built on a misnamed quantity.

This probe outputs BOTH, with honest names:
  absolute_state_cosine : cosine between whole state vectors after writes
                          (expected high by recurrence, NOT a separability test)
  per_slot_delta_cosine : cosine between the WRITE INCREMENTS mapped into the
                          per-slot matrix [memory, d] (the real separability
                          question: do different facts push different slots?)
  slot_norm_cv          : coefficient of variation of per-slot norms after
                          writes (are writes concentrated or uniform?)

No threshold tuning, no training. Read-only diagnosis.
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
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "slot_separability.json")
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

    abs_cosines, delta_cosines, slot_cvs = [], [], []
    for _ in range(args.samples):
        state = None
        full_states, slot_deltas = [], []
        for _ in range(args.facts):
            who, attr = entity(rng), rng.choice(attrs)
            v = rng.choice(ATTRS[attr])
            t = [sid] + enc(f"記住：{who}的{attr}是{v}。") + [eid] + enc("記住囉！") + [eid]
            with torch.no_grad():
                prev = state
                _, state = model(torch.tensor([t[:-1]], device=model.device), state)
            full_states.append(state[0].detach().cpu().flatten())
            if prev is not None:
                # the increment in the SAME shape as the per-slot state matrix
                slot_deltas.append((state[0] - prev[0]).detach().cpu().flatten())

        # (a) absolute whole-state cosine (accumulated drift, not separability)
        if len(full_states) >= 2:
            fs = torch.stack(full_states)
            ac = torch.nn.functional.cosine_similarity(fs[:, None, :], fs[None, :, :], dim=-1)
            ac = ac[~torch.eye(len(fs), dtype=torch.bool)]
            abs_cosines.append(float(ac.mean()))

        # (b) per-write-increment cosine (the real "distinct facts" question)
        if len(slot_deltas) >= 2:
            ds = torch.stack(slot_deltas)
            dc = torch.nn.functional.cosine_similarity(ds[:, None, :], ds[None, :, :], dim=-1)
            dc = dc[~torch.eye(len(ds), dtype=torch.bool)]
            delta_cosines.append(float(dc.mean()))

        # (c) per-slot norm CV after all writes (are slots used unevenly?)
        norms = state[0].norm(dim=1)
        slot_cvs.append(float((norms.std() / (norms.mean() + 1e-8)).item()))

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "facts_written": args.facts,
        "absolute_state_cosine": (
            round(sum(abs_cosines) / len(abs_cosines), 4) if abs_cosines else None
        ),
        "write_increment_cosine": (
            round(sum(delta_cosines) / len(delta_cosines), 4) if delta_cosines else None
        ),
        "per_slot_norm_cv": round(sum(slot_cvs) / len(slot_cvs), 4),
        "honest_note": (
            "absolute_state_cosine is high by recurrence and is NOT a test of "
            "whether distinct facts are separable; write_increment_cosine is."
        ),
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
