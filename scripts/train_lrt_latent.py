#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Minimal LRT-style training: learn a latent hidden->state projection.

LRT (Huang et al., Microsoft 2026) reuses a source-layer hidden state from the
previous position as recurrent memory, and TRAINS that recurrence via
interleaved parallel training. Our E1c showed raw hidden reuse scores 0/30
without training. This script adds ONE small trainable projection
``latent_proj: d -> d`` on top of the existing sweet adapter, trains ONLY that
projection with multi-fact sessions, and measures whether R4 (multi-write
coexistence) improves without breaking R1/fact.

Model: LRTGatedRMT extends GatedQwenRMT; forward accepts ``latent`` (the last
hidden of the teaching turn). When latent is given, state = latent_proj(latent)
and NO read/write memory tokens are prepended (LRT: no extra tokens). Otherwise
it falls back to the original GatedQwenRMT path.

Pre-registered (before run):
  * R4 (4-write coexistence) MUST rise from the sweet adapter's 6/30 to >=12/30
  * R1 (single write) must not regress below 24/30
  * fact held-out must not regress below 24/30
If any fails, record honestly; no threshold change, no extension.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import List, Tuple

import torch
from peft import LoraConfig, get_peft_model
from torch import nn
from transformers import AutoModelForCausalLM, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_multiwrite import multi_fact_session  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "data" / "models" / "qwen3-0.6b"
CORPUS = REPO / "data" / "core_corpus"


class LRTGatedRMT(GatedQwenRMT):
    def __init__(self, base, memory: int = 32):
        super().__init__(base, memory)
        d = base.config.hidden_size
        self.latent_proj = nn.Linear(d, d, bias=False)

    def forward(self, ids, state=None, latent=None, gate_on: bool = True):
        if latent is not None:
            # LRT path: no extra memory tokens. The projected latent is added
            # to the FIRST real token embedding so it actually feeds the logits
            # (otherwise latent_proj gets no gradient from the CE loss).
            emb = self.base.get_input_embeddings()(ids)
            new_state = self.latent_proj(latent)  # [d]
            emb[:, 0, :] = emb[:, 0, :] + new_state.unsqueeze(0)
            out = self.base(inputs_embeds=emb, output_hidden_states=True, use_cache=False)
            hs = out.hidden_states[-1]
            logits = self.base.lm_head(hs)
            return logits, new_state
        return super().forward(ids, state)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessions", type=int, default=5000)
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--memory", type=int, default=32)
    p.add_argument("--max-len", type=int, default=96)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--synthetic-ratio", type=float, default=1.0)
    p.add_argument("--facts-per-session", type=int, default=3)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--save-every", type=int, default=100)
    p.add_argument(
        "--init-adapter",
        default=str(REPO / "data" / "artifacts" / "sweep" / "f3_packed" / "adapter.pt"),
    )
    p.add_argument("--save-dir", default=str(REPO / "data" / "models" / "angela_lrt_latent"))
    p.add_argument(
        "--adapter-dir", default=str(REPO / "data" / "artifacts" / "angela_lrt_latent_adapter")
    )
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "lrt_latent_train.json")
    )
    args = p.parse_args()

    tok = AutoTokenizer.from_pretrained(str(BASE), trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    sessions: List[List[Tuple[str, str]]] = []
    with (CORPUS / "sessions.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            turns = json.loads(line).get("turns") or []
            if turns:
                sessions.append([(str(u), str(a)) for u, a in turns])
            if len(sessions) >= args.sessions:
                break

    base = AutoModelForCausalLM.from_pretrained(
        str(BASE), torch_dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.init_adapter, map_location="cpu", weights_only=False)
    model = LRTGatedRMT(base, args.memory)
    model.load_state_dict(payload["state_dict"], strict=False)
    # Freeze everything except latent_proj.
    for name, param in model.named_parameters():
        param.requires_grad = name.startswith("latent_proj")
    model = model.to(torch.device(args.device))
    model.train()
    trainable = sum(v.numel() for v in model.parameters() if v.requires_grad)
    print(f"trainable params: {trainable}", flush=True)

    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=args.lr)
    rng = random.Random(20261210)
    began = time.time()
    for step in range(args.steps):
        opt.zero_grad()
        total = 0.0
        for _ in range(args.batch):
            # MUST be separate turns: each teaching turn injects the carried
            # latent, so the state actually accumulates across writes. A packed
            # single turn cannot teach cross-turn recurrence (GPT 2026-11-30).
            session = multi_fact_session(rng, args.facts_per_session, packed=False)
            # Teaching turns produce a latent; question turns read via latent.
            latent = None
            for turn_idx, (user, assistant) in enumerate(session[:6]):
                is_teach = "記住" in user
                ids = [sid] + enc(user)[: args.max_len // 2] + [eid]
                answer = enc(assistant)[: args.max_len // 2] + [eid]
                full = (ids + answer)[: args.max_len]
                x = torch.tensor([full[:-1]], dtype=torch.long, device=model.device)
                y = torch.tensor([full], dtype=torch.long, device=model.device)
                if is_teach:
                    # Recurrence must be differentiable for latent_proj to learn.
                    # Base/LoRA params are frozen (requires_grad=False), but the
                    # hidden still carries a graph to the input embeddings, so
                    # latent_proj(latent) has a grad_fn -- keep it, no .detach().
                    emb = base.get_input_embeddings()(x)
                    # Inject the CARRIED latent (not None after the first write)
                    # so this teaching turn continues the recurrence.
                    if latent is not None:
                        emb[:, 0, :] = emb[:, 0, :] + model.latent_proj(latent).unsqueeze(0)
                    out = base(inputs_embeds=emb, output_hidden_states=True, use_cache=False)
                    # Route the hidden through the TRAINABLE mem_write so the
                    # recurrence has a gradient path (frozen base alone has no
                    # grad_fn). latent_proj then learns a LRT-style latent.
                    latent = model.mem_write(out.hidden_states[-1][0, -1, :])
                    # The emb ALREADY has the carried latent injected; compute
                    # logits from it directly (calling model(x, latent=...) here
                    # would inject a SECOND time).
                    logits = base.lm_head(out.hidden_states[-1])
                else:
                    logits, state = model(x, latent=latent)
                begin = len(ids) - 1
                n = min(logits.shape[1] - begin, y.shape[1] - len(ids))
                total = total + nn.functional.cross_entropy(
                    logits[0, begin : begin + n].reshape(-1, logits.shape[-1]),
                    y[0, len(ids) : len(ids) + n].reshape(-1),
                )
        (total / args.batch).backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % 50 == 0:
            print(f"step {step} loss={(total / args.batch).item():.4f}", flush=True)
        if args.save_every and step and step % args.save_every == 0:
            save = Path(args.save_dir)
            save.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "memory": args.memory}, save / "model.pt")
            tok.save_pretrained(str(save))
            print(f"checkpoint saved at step {step}", flush=True)

    adapter = Path(args.adapter_dir)
    adapter.mkdir(parents=True, exist_ok=True)
    keep = {
        k: v
        for k, v in model.state_dict().items()
        if "lora_" in k or k.startswith("mem") or k.startswith("latent_proj")
    }
    torch.save(
        {
            "state_dict": keep,
            "base": "Qwen/Qwen3-0.6B",
            "memory": args.memory,
            "recipe": "LRT latent projection trained on multi-fact sessions",
        },
        adapter / "adapter.pt",
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "steps": args.steps,
                "trainable_params": trainable,
                "pre_registered": "R4>=12 (from 6), R1>=24, fact>=24",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("saved", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
