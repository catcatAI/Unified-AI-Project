#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""E1: compare three memory mechanisms on the SAME taught-fact questions.

DUTY_LIFE_PLAN E1 proposed using frozen knowledge items; that is corrected
here honestly: frozen knowledge needs NO memory, so it cannot measure memory
mechanisms. We use teach->recall questions instead (held-out relation wording,
so it is not the training template). Three mechanisms, SAME model weights:

  A  full history in context : raw teaching turn + reply + question, no state
  B  external summary (RAG)  : a one-line summary + question, no state
  C  internal RMT state      : teaching turn writes state, question carries
                               ONLY the state (no history tokens)

Measured per mechanism: input tokens, wall-clock latency, correctness.
Pre-registered reading (before run): C's input tokens must be clearly BELOW A
(e.g. < 60%) while correctness does not collapse (C correct >= 0.7 * A), else
the "internal state saves context cost" hypothesis is NOT supported -- record
it honestly, do not tune thresholds.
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
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

from train_qwen_rmt_fact import fresh_fact  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--seed", type=int, default=20261202)
    p.add_argument("--max-gen", type=int, default=40)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "memory_mechanisms.json"),
    )
    args = p.parse_args()

    began = time.time()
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
    start = tok.convert_tokens_to_ids("<|im_start|>")
    eos = tok.convert_tokens_to_ids("<|im_end|>")
    rng = random.Random(args.seed)

    def gen(model, ids: list, state, disable_lora: bool = False) -> str:
        g = list(ids)
        s = state
        ctx = model.disable_adapter() if disable_lora else torch.no_grad()
        with ctx:
            for _ in range(args.max_gen):
                if isinstance(model, GatedQwenRMT):
                    logits, s = model(torch.tensor([g], device=model.device), s)
                else:
                    logits = model(input_ids=torch.tensor([g], device=model.device)).logits
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    # A/B use the base with LoRA disabled: a plain LM whose ONLY difference
    # from C is memory mechanism (C is the same weights + RMT state).
    plain = peft
    report = {
        k: {"correct": 0, "tokens": [], "seq_tokens": [], "latency": [], "samples": []}
        for k in ("A_full_context", "B_external_summary", "C_internal_state")
    }
    mem_extra = 2 * int(payload.get("memory", 32))  # read_mem + write_mem per forward

    for _ in range(args.samples):
        session, value = fresh_fact(rng, diverse=True, heldout=True)
        teach, ask = session[0], session[1]
        who_attr = ask[0].replace("是什麼", "").replace("呢", "").strip("？?")

        # A: full history in context (no state)
        ids_a = (
            [start] + enc(teach[0]) + [eos] + enc(teach[1]) + [eos] + [start] + enc(ask[0]) + [eos]
        )
        t0 = time.perf_counter()
        got_a = gen(rmt, ids_a, None)  # same adapter, no carried state
        la = time.perf_counter() - t0

        # B: one-line external summary in context (no state)
        summary = f"已知：{teach[0]}"
        ids_b = [start] + enc(summary) + [eos] + [start] + enc(ask[0]) + [eos]
        t0 = time.perf_counter()
        got_b = gen(rmt, ids_b, None)  # same adapter, no carried state
        lb = time.perf_counter() - t0

        # C: internal RMT state; question carries no history tokens.
        # FAIRNESS: include the state-write forward in C's cost (GPT's note).
        t0 = time.perf_counter()
        with torch.no_grad():
            t = torch.tensor(
                [[start] + enc(teach[0]) + [eos] + enc(teach[1]) + [eos]], device=rmt.device
            )
            _, state = rmt(t[:, :-1], None)  # C_write
        write_latency = time.perf_counter() - t0
        ids_c = [start] + enc(ask[0]) + [eos]
        t0 = time.perf_counter()
        got_c = gen(rmt, ids_c, state)
        lc = time.perf_counter() - t0 + write_latency  # total = write + read

        for key, got, ids, lat, extra in (
            ("A_full_context", got_a, ids_a, la, 0),
            ("B_external_summary", got_b, ids_b, lb, 0),
            ("C_internal_state", got_c, ids_c, lc, mem_extra),
        ):
            report[key]["correct"] += int(value in got)
            report[key]["tokens"].append(len(ids))
            report[key]["seq_tokens"].append(len(ids) + extra)
            report[key]["latency"].append(lat)
            if len(report[key]["samples"]) < 3:
                report[key]["samples"].append({"gold": value, "got": got[:80]})

    summary = {}
    for key, r in report.items():
        summary[key] = {
            "correct": f"{r['correct']}/{args.samples}",
            "mean_prompt_tokens": round(sum(r["tokens"]) / args.samples, 1),
            "mean_model_seq_tokens": round(sum(r["seq_tokens"]) / args.samples, 1),
            "mean_latency_s": round(sum(r["latency"]) / args.samples, 3),
            "samples": r["samples"],
        }
    ta = summary["A_full_context"]["mean_model_seq_tokens"]
    tc = summary["C_internal_state"]["mean_model_seq_tokens"]
    ca = report["A_full_context"]["correct"]
    cc = report["C_internal_state"]["correct"]
    supported = tc < 0.6 * ta and cc >= 0.7 * ca
    text = json.dumps(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "samples": args.samples,
            "seed": args.seed,
            "mechanisms": summary,
            "model_seq_token_ratio_C_over_A": round(tc / ta, 3) if ta else None,
            "saves_context_hypothesis_supported": supported,
            "pre_registered": "C actual model-seq tokens < 60% of A AND C correct >= 70% of A",
            "note_why": "prompt tokens hid that RMT adds 2*memory tokens per forward; measure real seq",
            "fairness": "A/B/C all use the same adapter; C latency includes the state-write forward (write+read); A/B include history in input",
            "note": "frozen knowledge items were rejected for this comparison: they need no memory",
            "core_score_changed": False,
            "seconds": round(time.time() - began, 1),
        },
        ensure_ascii=False,
        indent=2,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(
        json.dumps(
            {k: {kk: vv for kk, vv in v.items() if kk != "samples"} for k, v in summary.items()},
            ensure_ascii=False,
            indent=2,
        )
    )
    print("supported:", supported)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
