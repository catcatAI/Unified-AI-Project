#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""E1b — amortized cost of internal state (C_total = C_write + C_read + C_update).

E1 (fair) found: one-off use of internal RMT state is MORE expensive than full
context (C_write paid every time, 64 mem tokens re-expanded). But GPT's point:
if a state is written once and reused N times, C_write amortizes. This probe
measures that directly, with a pre-registered crossover test.

Design (same model/adapter, same taught fact):
  C_write = one teaching forward (writes state) -- paid ONCE.
  C_read  = one question forward with carried state -- paid PER USE.
  Baseline B = external summary prepended to each question (no write), paid
              PER USE.

Measure wall-clock and CPU time per stage; compute cumulative cost after 1,
10, 50, 100 reuses. Pre-registered crossover (written before run):
  internal state becomes cheaper than B only if
      C_write + N*C_read < N*C_baseline   for some N <= 100
  i.e. N* > C_write/(C_baseline - C_read) when C_baseline > C_read.
If no crossover within 100 reuses, the amortization hypothesis is NOT
supported -- record honestly, do not extend N post hoc.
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

from train_qwen_rmt_fact import fresh_fact  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=20)
    p.add_argument("--reuses", type=int, default=100)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "amortized_cost.json"),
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
    rng = random.Random(20261203)

    def one_forward(ids, state=None):
        with torch.no_grad():
            logits, new_state = rmt(torch.tensor([ids], device=rmt.device), state)
        _ = logits  # force completion
        return new_state

    write_times, read_times, baseline_times = [], [], []
    for _ in range(args.samples):
        session, _value = fresh_fact(rng, diverse=True, heldout=True)
        teach, ask = session[0], session[1]

        # C_write: one teaching forward, paid once
        t_ids = [start] + enc(teach[0]) + [eos] + enc(teach[1]) + [eos]
        t0 = time.perf_counter()
        state = one_forward(t_ids[:-1], None)  # write + captured state in ONE timed forward
        write_times.append(time.perf_counter() - t0)

        # C_read: question with carried state, paid per use
        q_ids = [start] + enc(ask[0]) + [eos]
        t0 = time.perf_counter()
        one_forward(q_ids, state)
        read_times.append(time.perf_counter() - t0)

        # B baseline: external summary prepended, no write, paid per use
        b_ids = [start] + enc(f"已知：{teach[0]}") + [eos] + q_ids
        t0 = time.perf_counter()
        one_forward(b_ids, None)
        baseline_times.append(time.perf_counter() - t0)

    mean_write = sum(write_times) / len(write_times)
    mean_read = sum(read_times) / len(read_times)
    mean_base = sum(baseline_times) / len(baseline_times)
    # Crossover: mean_write + N*mean_read < N*mean_base
    crossover = None
    if mean_base > mean_read:
        n_star = mean_write / (mean_base - mean_read)
        if n_star <= args.reuses:
            crossover = round(n_star, 1)
    cumulative = {
        str(n): {
            "internal_state_s": round(mean_write + n * mean_read, 3),
            "external_summary_s": round(n * mean_base, 3),
            "internal_cheaper": (mean_write + n * mean_read) < n * mean_base,
        }
        for n in (1, 10, 50, args.reuses)
    }
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "mean_C_write_s": round(mean_write, 4),
        "mean_C_read_s": round(mean_read, 4),
        "mean_C_baseline_s": round(mean_base, 4),
        "cumulative": cumulative,
        "crossover_reuse_N": crossover,
        "amortization_supported": crossover is not None,
        "pre_registered": "crossover N* <= 100 (N* = C_write/(C_baseline - C_read))",
        "note": "one_forward only measures compute, not answer quality; E1 already showed quality gap",
        "seconds": round(sum(write_times) + sum(read_times) + sum(baseline_times), 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
