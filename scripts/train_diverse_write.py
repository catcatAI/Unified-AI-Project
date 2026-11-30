#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Fix the located root cause: make different facts write to different subspaces.

Diagnosis (slot_utilization 30 items): slots fully used (1.0) but cross-fact
slot cosine 0.77 -> facts overlap, readout can't separate them. More training
didn't help (R4 7->4). So the lever is WRITE REPRESENTATION DIVERSITY, not
capacity or more steps.

Minimal change: NO architecture change. Add a diversity (decorrelation)
penalty to the CE loss: for a session with k teaching turns, collect the state
delta of each turn (new_state - prev_state); penalize pairwise cosine between
deltas so distinct facts are pushed to distinct directions.

Pre-registered before run (both must hold):
  * cross-fact slot cosine (probe_slot_utilization) < 0.5  (from 0.77)
  * R4 (probe_state_accumulation) >= 12/30                 (from 6/30)
If either fails, record honestly; no threshold change.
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
from probe_duty_day import make_day  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "data" / "models" / "qwen3-0.6b"
CORPUS = REPO / "data" / "core_corpus"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessions", type=int, default=5000)
    p.add_argument("--steps", type=int, default=400)
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--memory", type=int, default=32)
    p.add_argument("--max-len", type=int, default=128)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--diversity-weight", type=float, default=0.1)
    p.add_argument("--synthetic-ratio", type=float, default=0.7)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--save-every", type=int, default=100)
    p.add_argument(
        "--init-adapter",
        default=str(REPO / "data" / "artifacts" / "sweep" / "f3_packed" / "adapter.pt"),
    )
    p.add_argument("--save-dir", default=str(REPO / "data" / "models" / "angela_diverse_write"))
    p.add_argument(
        "--adapter-dir", default=str(REPO / "data" / "artifacts" / "angela_diverse_write_adapter")
    )
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "diverse_write_train.json")
    )
    args = p.parse_args()

    tok = AutoTokenizer.from_pretrained(str(BASE), trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (tok.convert_tokens_to_ids("<|im_start|>"), tok.convert_tokens_to_ids("<|im_end|>"))
    real: List[List[Tuple[str, str]]] = []
    with (CORPUS / "sessions.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            turns = json.loads(line).get("turns") or []
            if turns:
                real.append([(str(u), str(a)) for u, a in turns])
            if len(real) >= args.sessions:
                break

    base = AutoModelForCausalLM.from_pretrained(
        str(BASE), torch_dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.init_adapter, map_location="cpu", weights_only=False)
    model = GatedQwenRMT(base, args.memory)
    model.load_state_dict(payload["state_dict"], strict=False)
    for prm in base.parameters():
        prm.requires_grad = False
    model = model.to(torch.device(args.device))
    model.train()
    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=args.lr)

    rng = random.Random(20261215)
    began = time.time()
    for step in range(args.steps):
        opt.zero_grad()
        ce_total = 0.0
        div_total = 0.0
        for _ in range(args.batch):
            if rng.random() < args.synthetic_ratio:
                events, quiz = make_day(rng)
                session = [(u, a) for u, a in events if u] + quiz
            else:
                session = real[rng.randrange(len(real))]
            state = None
            deltas = []
            for user, assistant in session[:8]:
                ids = [sid] + enc(user)[: args.max_len // 2] + [eid]
                answer = enc(assistant)[: args.max_len // 2] + [eid]
                full = (ids + answer)[: args.max_len]
                x = torch.tensor([full[:-1]], dtype=torch.long, device=model.device)
                y = torch.tensor([full], dtype=torch.long, device=model.device)
                prev = state
                logits, state = model(x, state)
                if prev is not None and "記住" in user and len(deltas) < 6:
                    deltas.append((state[0] - prev[0]).flatten())  # write direction
                begin = len(ids) - 1
                n = min(logits.shape[1] - begin, y.shape[1] - len(ids))
                ce_total = ce_total + nn.functional.cross_entropy(
                    logits[0, begin : begin + n].reshape(-1, logits.shape[-1]),
                    y[0, len(ids) : len(ids) + n].reshape(-1),
                )
            # decorrelate distinct write directions
            if len(deltas) >= 2:
                stack = torch.stack(deltas)
                cos = nn.functional.cosine_similarity(stack[:, None, :], stack[None, :, :], dim=-1)
                mask = ~torch.eye(len(deltas), dtype=torch.bool, device=cos.device)
                div_total = cos[mask].mean()
        loss = ce_total / args.batch + args.diversity_weight * div_total
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % 100 == 0:
            print(
                f"step {step} ce={(ce_total/args.batch).item():.4f} " f"div={div_total.item():.4f}",
                flush=True,
            )
        if args.save_every and step and step % args.save_every == 0:
            save = Path(args.save_dir)
            save.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "memory": args.memory}, save / "model.pt")
            tok.save_pretrained(str(save))
            print(f"checkpoint saved at step {step}", flush=True)

    adapter = Path(args.adapter_dir)
    adapter.mkdir(parents=True, exist_ok=True)
    keep = {k: v for k, v in model.state_dict().items() if "lora_" in k or k.startswith("mem")}
    torch.save(
        {
            "state_dict": keep,
            "base": "Qwen/Qwen3-0.6B",
            "memory": args.memory,
            "recipe": "CE + write-direction decorrelation penalty",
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
                "diversity_weight": args.diversity_weight,
                "pre_registered": "cross-fact cosine <0.5 (from 0.77) AND R4 >=12/30 (from 6)",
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
