#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Root-cause fix: teach the RMT write head to keep MULTIPLE facts.

Diagnosis (state_accumulation.json): current adapter R1 (write once) works,
but R2/R4/R6 (one extra unrelated write) collapse with answers outside the
taught set. Cause: training sessions had exactly ONE teach->ask pair, so the
write head never learned to preserve earlier content across writes.

This script trains from the gate adapter with MULTI-FACT sessions:
  teach fact A -> teach fact B -> teach fact C -> ask A -> ask B -> ask C
so CE on each question forces the state to carry all three facts simultaneously.
Same model/recipe as train_qwen_rmt_gate; only the synthetic session shape
changes. Pre-registered two-sided gate (before run):
  * R1 (single write) must NOT regress below 24/30
  * R4 (+3 unrelated writes) must improve from the current 1/3 baseline to
    >= 12/30 (a real signal that multi-write interference was reduced)
  * out-of-set answers at R4 must drop
If either side fails, report honestly; no post-hoc threshold change.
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
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "data" / "models" / "qwen3-0.6b"
CORPUS = REPO / "data" / "core_corpus"


def multi_fact_session(rng: random.Random, k: int, packed: bool = False):
    attrs = list(ATTRS)
    facts = []
    for _ in range(k):
        who, attr = entity(rng), rng.choice(attrs)
        value = rng.choice(ATTRS[attr])
        facts.append((who, attr, value))
    turns: List[Tuple[str, str]] = []
    if packed:
        # User's "one datum carries multiple features": one teaching turn with
        # all k facts joined, then the same k questions.
        joined = "；".join(f"{who}的{attr}是{value}" for who, attr, value in facts) + "。"
        turns.append((f"記住：{joined}", "記住囉！"))
    else:
        for who, attr, value in facts:
            turns.append((f"記住：{who}的{attr}是{value}。", "記住囉！"))
    for who, attr, value in facts:
        turns.append((f"{who}的{attr}是什麼？", value))
    return turns


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessions", type=int, default=477000)
    p.add_argument("--steps", type=int, default=3000)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--memory", type=int, default=32)
    p.add_argument(
        "--slots",
        type=int,
        default=1,
        help="state slots; >1 = non-decaying per-slot writes (keeps earlier facts)",
    )
    p.add_argument("--max-len", type=int, default=256)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--synthetic-ratio", type=float, default=0.3)
    p.add_argument("--facts-per-session", type=int, default=3)
    p.add_argument(
        "--packed", action="store_true", help="teach all facts in ONE turn (multi-feature datum)"
    )
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="xpu")
    p.add_argument("--save-every", type=int, default=500)
    p.add_argument(
        "--init-adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument(
        "--save-dir", default=str(REPO / "data" / "models" / "angela_qwen_rmt_multiwrite")
    )
    p.add_argument(
        "--adapter-dir",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_multiwrite_adapter"),
    )
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "multiwrite_train.json"),
    )
    args = p.parse_args()

    tok = AutoTokenizer.from_pretrained(str(BASE), trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    start_id, eos_id = (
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
    for param in base.parameters():
        param.requires_grad = False
    model = GatedQwenRMT(base, args.memory, slots=args.slots)
    if args.init_adapter and Path(args.init_adapter).is_file():
        payload = torch.load(args.init_adapter, map_location="cpu", weights_only=False)
        model.load_state_dict(payload["state_dict"], strict=False)
    model = model.to(torch.device(args.device))
    model.train()
    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=args.lr)

    rng = random.Random(20261207)
    began = time.time()
    for step in range(args.steps):
        opt.zero_grad()
        total = 0.0
        for _ in range(args.batch):
            if rng.random() < args.synthetic_ratio:
                session = multi_fact_session(rng, args.facts_per_session, packed=args.packed)
            else:
                session = sessions[rng.randrange(len(sessions))]
            state = None
            for user, assistant in session[:6]:
                ids = [start_id] + enc(user)[: args.max_len // 2] + [eos_id]
                answer = enc(assistant)[: args.max_len // 2] + [eos_id]
                full = (ids + answer)[: args.max_len]
                x = torch.tensor([full[:-1]], dtype=torch.long, device=model.device)
                y = torch.tensor([full], dtype=torch.long, device=model.device)
                logits, state = model(x, state)
                begin = len(ids) - 1
                n = min(logits.shape[1] - begin, y.shape[1] - len(ids))
                total = total + nn.functional.cross_entropy(
                    logits[0, begin : begin + n].reshape(-1, logits.shape[-1]),
                    y[0, len(ids) : len(ids) + n].reshape(-1),
                )
        (total / args.batch).backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % 200 == 0:
            print(f"step {step} loss={(total / args.batch).item():.4f}", flush=True)
        if args.save_every and step and step % args.save_every == 0:
            save = Path(args.save_dir)
            save.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "memory": args.memory}, save / "model.pt")
            tok.save_pretrained(str(save))
            print(f"checkpoint saved at step {step}", flush=True)

    # Save the small adapter (include mem_gate)
    adapter = Path(args.adapter_dir)
    adapter.mkdir(parents=True, exist_ok=True)
    keep = {k: v for k, v in model.state_dict().items() if "lora_" in k or k.startswith("mem")}
    torch.save(
        {
            "state_dict": keep,
            "base": "Qwen/Qwen3-0.6B",
            "memory": args.memory,
            "slots": args.slots,
            "recipe": "multi-fact sessions: write k facts, then ask all k",
        },
        adapter / "adapter.pt",
    )
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "steps": args.steps,
        "facts_per_session": args.facts_per_session,
        "packed": args.packed,
        "slots": args.slots,
        "pre_registered": "R1 >= 24/30 AND R4 >= 12/30 (R4 baseline 1/3) AND out-of-set drops",
        "note": "evaluation via scripts/probe_state_accumulation.py on the saved adapter",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
