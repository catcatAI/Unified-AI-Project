#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Personality storage comparison: where does a stable, high-reuse profile win?

User hypothesis (2026-12-01): personality is a small set of STABLE values used
EVERY turn -- exactly the case where E1b found internal state amortizes after
~8 reuses. Test four ways to store the same 8 personality fields:

  A full_prompt   : all fields in every prompt (plain LM)
  B summary_rag   : a short summary line prepended each time (plain LM)
  C rmt_state     : write once into RMT state, reuse N times (state path)
  D dict_lookup   : structured dict -> answer by key (pure Python, no model)

Measure per N in (1,10,50,100): cumulative wall-clock + answer correctness
(can the system state the correct value for a queried field). Same fields,
same seed, no training. Pre-registered reading:
  - if C wins on cost AND correctness >= A-1 field -> "state fits personality"
    hypothesis SUPPORTED
  - if C loses to D (dict) on both -> personality belongs in canonical state
    / config, NOT in model weights -- record honestly
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402

from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402

FIELDS = {
    "稱呼": "小 Angela",
    "核心特質": "溫和細心",
    "說話風格": "簡潔",
    "價值觀": "誠實優先",
    "節律": "晨間活躍",
    "權限": "只讀",
    "職務": "管家",
    "語氣": "禮貌",
}
QUERY = {k: f"我的{k}是什麼？" for k in FIELDS}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter", default=str(REPO / "data" / "artifacts" / "sweep" / "f3_packed" / "adapter.pt")
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--reuses", type=int, nargs="+", default=[1, 10, 50, 100])
    p.add_argument(
        "--max-gen",
        type=int,
        default=128,
        help="Qwen needs room to finish </think> before answering",
    )
    p.add_argument("--samples", type=int, default=8, help="fields to query per run")
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "personality_storage.json")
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
    rmt = rmt.to(torch.device(args.device)).eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (tok.convert_tokens_to_ids("<|im_start|>"), tok.convert_tokens_to_ids("<|im_end|>"))

    def gen_plain(prefix: list, q: str) -> tuple:
        ids = prefix + [sid] + enc(q) + [eid]
        g = list(ids)
        t0 = time.perf_counter()
        with torch.no_grad(), peft.disable_adapter():
            for _ in range(args.max_gen):
                logits = peft(input_ids=torch.tensor([g], device=rmt.device)).logits
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        dt = time.perf_counter() - t0
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip(), dt, len(ids)

    def gen_state(state, q: str) -> tuple:
        ids = [sid] + enc(q) + [eid]
        g = list(ids)
        t0 = time.perf_counter()
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        dt = time.perf_counter() - t0
        return (
            tok.decode(g[len(ids) :], skip_special_tokens=True).strip(),
            dt,
            len(ids) + 2 * int(payload.get("memory", 32)),
        )

    fields = list(FIELDS)[: args.samples]
    full_prefix = []
    for k, v in FIELDS.items():
        full_prefix += [sid] + enc(f"{k}：{v}") + [eid]
    summary = "；".join(f"{k}={v}" for k, v in FIELDS.items())
    sum_prefix = [sid] + enc(summary) + [eid]

    # one-time write of personality into state
    # FIX (2026-12-01): write each field in its OWN turn, as experiment B does.
    # A single mega-turn made the 32 write tokens over-couple and inflated the
    # state norm to 1442 (vs mem 4.41) -> language head saw noise, 0/8 was a
    # probe artifact, not "personality doesn't fit state".
    t0 = time.perf_counter()
    pstate = None
    for k, v in FIELDS.items():
        w = [sid] + enc(f"記住：{k}是{v}。") + [eid] + enc("記住囉！") + [eid]
        with torch.no_grad():
            _, pstate = rmt(torch.tensor([w[:-1]], device=rmt.device), pstate)
    write_cost = time.perf_counter() - t0
    print(f"state norm after per-field writes: {pstate.norm().item():.2f}", flush=True)

    arms = {}
    for name in ("A_full_prompt", "B_summary_rag", "C_rmt_state", "D_dict_lookup"):
        arms[name] = {"correct": 0, "latency": 0.0, "tokens": 0, "n": 0}
        for k in fields:
            q, gold = QUERY[k], FIELDS[k]
            if name == "A_full_prompt":
                got, dt, nt = gen_plain(full_prefix, q)
            elif name == "B_summary_rag":
                got, dt, nt = gen_plain(sum_prefix, q)
            elif name == "C_rmt_state":
                got, dt, nt = gen_state(pstate, q)
            else:  # D: pure dict, no model at all
                t0 = time.perf_counter()
                got = FIELDS.get(k, "")
                dt = time.perf_counter() - t0
                nt = 0
            arms[name]["correct"] += int(gold in got)
            arms[name]["latency"] += dt
            arms[name]["tokens"] += nt
            arms[name]["n"] += 1

    for a in arms.values():
        a["accuracy"] = f"{a['correct']}/{a['n']}"
        a["mean_latency_s"] = round(a["latency"] / a["n"], 5)
        a["mean_tokens"] = round(a["tokens"] / a["n"], 1)
        del a["correct"], a["latency"], a["tokens"], a["n"]

    # amortized cumulative latency: write once (C) + read N times
    cumulative = {}
    for N in args.reuses:
        cumulative[str(N)] = {
            name: round((write_cost if name == "C_rmt_state" else 0.0) + N * a["mean_latency_s"], 4)
            for name, a in arms.items()
        }
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "personality_write_cost_s": round(write_cost, 4),
        "arms": arms,
        "cumulative_latency_by_reuse": cumulative,
        "pre_registered": "C wins cost AND accuracy>=A-1 => hypothesis supported; "
        "C loses to D on both => personality belongs in config, not weights",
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
