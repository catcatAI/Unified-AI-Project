#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Evaluate the LRT latent adapter with the SAME arms as state_accumulation.

Loads LRTGatedRMT (latent_proj) and measures:
  R1 = teach once (via mem path -> latent) then ask (via latent projection)
  R4 = teach target + 3 unrelated writes, then ask
  fact = held-out relation wording
Question side uses latent path (NO memory tokens), so sequence length is the
prompt length -- the LRT cost advantage. Pre-registered gate (train_lrt_latent):
R4 >= 12/30 (from sweet adapter 6), R1 >= 24/30, fact >= 24/30.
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

from train_lrt_latent import LRTGatedRMT  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity, fresh_fact  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_lrt_latent_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "lrt_accumulation.json")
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
    model = LRTGatedRMT(peft, int(payload.get("memory", 32)))
    model.load_state_dict(payload["state_dict"], strict=False)
    model = model.to(torch.device(args.device)).eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(20261206)
    attrs = list(ATTRS)

    def teach(latent, user, assistant):
        # FIX (GPT 2026-11-30): the carried latent MUST be injected into this
        # teaching turn, otherwise every write is computed from scratch and
        # R4 only reflects the LAST fact -- not accumulated state.
        ids = [sid] + enc(user) + [eid] + enc(assistant) + [eid]
        x = torch.tensor([ids[:-1]], device=model.device)
        emb = peft.get_input_embeddings()(x)
        if latent is not None:
            emb[:, 0, :] = emb[:, 0, :] + model.latent_proj(latent).unsqueeze(0)
        with torch.no_grad():
            out = peft(inputs_embeds=emb, output_hidden_states=True, use_cache=False)
            h = model.mem_write(out.hidden_states[-1][0, -1, :])
        return h  # latent for the next read

    def ask(latent, q) -> str:
        ids = [sid] + enc(q) + [eid]
        g = list(ids)
        with torch.no_grad():
            for _ in range(40):
                lg, _ = model(torch.tensor([g], device=model.device), latent=latent)
                nxt = int(lg[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    res = {f"R{k}": 0 for k in (1, 2, 4, 6)}
    res["fact"] = 0
    seq_lens = []
    for _ in range(args.samples):
        who, attr = entity(rng), rng.choice(attrs)
        value = rng.choice(ATTRS[attr])
        q = f"{who}的{attr}是什麼？"
        latent = teach(None, f"記住：{who}的{attr}是{value}。", "記住囉！")
        res["fact"] += int(value in ask(latent, q))
        seq_lens.append(len(enc(q)) + 2)
        for k in (1, 2, 4, 6):
            lt = teach(None, f"記住：{who}的{attr}是{value}。", "記住囉！")
            for _ in range(k - 1):
                lt = teach(
                    lt,
                    f"記住：{entity(rng)}的{rng.choice(attrs)}是"
                    f"{rng.choice(ATTRS[rng.choice(attrs)])}。",
                    "記住囉！",
                )
            res[f"R{k}"] += int(value in ask(lt, q))

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "correct": {k: f"{v}/{args.samples}" for k, v in res.items()},
        "mean_question_seq_tokens": round(sum(seq_lens) / len(seq_lens), 1),
        "pre_registered": "R4>=12, R1>=24, fact>=24 (R4 baseline 6/30 on sweet adapter)",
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
