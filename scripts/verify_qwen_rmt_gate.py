#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Independent two-sided verification of the read-gate adapter.

Loads the SAVED adapter (not the in-memory training model), uses a DIFFERENT
seed from training, and measures BOTH sides with the gate ON:
  * fact held-out relation wording  (must stay >=24/30, v2 baseline 28/30)
  * frozen benchmark items (knowledge/math/code): non-empty AND correct
A one-sided fix (facts kept but frozen items word-salad, or frozen answered
but facts lost) fails. Pre-registered criterion is in train_qwen_rmt_gate.py.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))

from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402
from train_qwen_rmt_fact import fresh_fact  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402
from run_benchmarks import load_dataset, score_item  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--seed", type=int, default=20261201)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_gate_verify.json"),
    )
    args = p.parse_args()

    began = time.time()
    base = AutoModelForCausalLM.from_pretrained(
        args.base, dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.adapter, map_location="cpu", weights_only=False)
    model = GatedQwenRMT(
        base, int(payload.get("memory", 32)), slots=int(payload.get("slots", 1))
    )
    model.load_state_dict(payload["state_dict"], strict=False)
    model = model.to(torch.device(args.device))
    model.eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    eos = tok.convert_tokens_to_ids("<|im_end|>")
    rng = random.Random(args.seed)

    def gen(ids: list, state, max_new: int) -> str:
        g = list(ids)
        s = state
        with torch.no_grad():
            for _ in range(max_new):
                logits, s = model(torch.tensor([g], device=model.device), s)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    start = tok.convert_tokens_to_ids("<|im_start|>")
    facts = 0
    shown = []
    for _ in range(args.samples):
        session, value = fresh_fact(rng, diverse=True, heldout=True)
        teach, ask = session[0], session[1]
        with torch.no_grad():
            t = torch.tensor(
                [[start] + enc(teach[0]) + [eos] + enc(teach[1]) + [eos]], device=model.device
            )
            _, state = model(t[:, :-1], None)
        ids = [start] + enc(ask[0]) + [eos]
        got = gen(ids, state, 48)
        ok = value in got
        facts += int(ok)
        if len(shown) < 3:
            shown.append({"gold": value, "got": got[:80], "ok": ok})

    suites = {}
    for suite, limit in (("knowledge", 15), ("math", 40), ("code", 10)):
        items = [it for it in load_dataset() if it.suite == suite][:limit]
        ne = corr = 0
        for it in items:
            ids = [start] + enc(it.q) + [eos]
            got = gen(ids, None, 32)
            ne += int(bool(got))
            corr += int(score_item(it, got)[0])
        suites[suite] = {"n": len(items), "non_empty": ne, "correct": corr}

    all_ne = sum(s["non_empty"] for s in suites.values())
    all_corr = sum(s["correct"] for s in suites.values())
    gate_pass = facts >= 24 and all_ne > 0 and all_corr > 0
    result = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "seed": args.seed,
        "trainable_params": sum(v.numel() for v in payload["state_dict"].values()),
        "fact_heldout": f"{facts}/{args.samples}",
        "frozen": suites,
        "frozen_non_empty_total": f"{all_ne}/65",
        "frozen_correct_total": f"{all_corr}/65",
        "two_sided_gate_pass": gate_pass,
        "pre_registered": "fact>=24/30 AND non_empty>0 AND correct>0",
        "samples": shown,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0 if gate_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
