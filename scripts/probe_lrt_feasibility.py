#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""E1c — bounded feasibility of LRT-style state (reuse hidden, no mem tokens).

E1 fair found RMT's 64 extra memory tokens make the model sequence 2.7x longer
than full context. LRT (Microsoft 2026) suggests reusing hidden states the
decoder already produces instead of prepending fresh memory tokens. This probe
does NOT retrain: it takes the SAME adapter's base/LoRA and tests whether the
last hidden vector of a teaching turn can serve as a carried state at all.

Two arms, SAME model, SAME taught facts:
  RMT  : existing QwenRMT (32 read + 32 write mem tokens) -- known 22/30
  LRT  : no mem tokens; state = last hidden state of teaching forward, injected
         by ADDING it to the first real token embedding of the question.
         (zero new tokens -> sequence == prompt length, like A/B)

Pre-registered feasibility rule (before run): LRT is a candidate worth training
only if it answers >= 8/30 taught facts WITHOUT retraining (non-trivial signal
that hidden state carries content). If it scores near chance, record honestly:
"hidden-state reuse needs training; RMT's token expansion is currently the
only working carrier" -- do not claim LRT works.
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
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "lrt_feasibility.json"),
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
    rng = random.Random(20261204)
    emb = peft.get_input_embeddings()
    results = {"RMT": 0, "LRT_hidden": 0}
    token_costs = {"RMT": [], "LRT_hidden": []}

    for _ in range(args.samples):
        session, value = fresh_fact(rng, diverse=True, heldout=True)
        teach, ask = session[0], session[1]
        t_ids = [start] + enc(teach[0]) + [eos] + enc(teach[1]) + [eos]
        q_ids = [start] + enc(ask[0]) + [eos]

        # RMT arm: existing wrapper (64 mem tokens per forward)
        with torch.no_grad():
            _, state = rmt(torch.tensor([t_ids[:-1]], device=rmt.device), None)
            g = list(q_ids)
            for _ in range(40):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        got_rmt = tok.decode(g[len(q_ids) :], skip_special_tokens=True).strip()
        results["RMT"] += int(value in got_rmt)
        token_costs["RMT"].append(len(q_ids) + 2 * int(payload.get("memory", 32)))

        # LRT arm: no memory tokens. Use last hidden of the teaching forward as
        # a state vector, added to the question's first token embedding.
        with torch.no_grad():
            t = torch.tensor([t_ids], device=rmt.device)
            out = peft(input_ids=t, output_hidden_states=True, use_cache=False)
            hidden = out.hidden_states[-1][0, -1, :].detach()  # [d]
            q = torch.tensor([q_ids], device=rmt.device)
            q_emb = emb(q)  # [1, n, d]
            q_emb[0, 0, :] = q_emb[0, 0, :] + hidden  # inject state, ZERO new tokens
            g2 = list(q_ids)
            for _ in range(40):
                if len(g2) == len(q_ids):
                    qq = emb(torch.tensor([g2], device=rmt.device))
                    qq[0, 0, :] = qq[0, 0, :] + hidden
                    logits = peft(inputs_embeds=qq).logits
                else:
                    logits = peft(input_ids=torch.tensor([g2], device=rmt.device)).logits
                nxt = int(logits[0, -1].argmax())
                g2.append(nxt)
                if nxt == eos:
                    break
        got_lrt = tok.decode(g2[len(q_ids) :], skip_special_tokens=True).strip()
        results["LRT_hidden"] += int(value in got_lrt)
        token_costs["LRT_hidden"].append(len(q_ids))  # no extra tokens

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "correct": {k: f"{v}/{args.samples}" for k, v in results.items()},
        "mean_model_seq_tokens": {k: round(sum(v) / len(v), 1) for k, v in token_costs.items()},
        "candidate_worth_training": results["LRT_hidden"] >= 8,
        "pre_registered": "LRT >= 8/30 without retraining => worth training; else needs training",
        "note": "no retraining: tests whether hidden state ALREADY carries fact content",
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
