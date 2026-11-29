#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Fix the state bottleneck: supervise WRITE with natural facts, not 36-char codes.

The previous adapter trained `mem_readout` to emit a 36-character alphabet, so
its state became a code register and broke natural Q&A. This script removes
that auxiliary CE: the state is trained only through the LANGUAGE head, by
BPTT from a teaching turn into a later question that needs the taught value.

Pre-registered integrated gate (written before the run):
  teach a fresh natural fact -> ask with the carried state (real / zero /
  random / none). PASS iff real >= 12/30, real - max(zero,random) >= 8,
  and zero <= 5/30. `none` is a control: if it already answers, the state
  is not needed and the gate is meaningless.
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
from train_qwen_rmt import QwenRMT  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "data" / "models" / "qwen3-0.6b"
CORPUS = REPO / "data" / "core_corpus"
ATTRS = {
    "最喜歡的顏色": ("藍色", "紅色", "綠色", "黃色", "紫色"),
    "出生的城市": ("巴黎", "東京", "倫敦", "台北", "柏林"),
    "最喜歡的水果": ("蘋果", "香蕉", "葡萄", "芒果", "橘子"),
    "工作": ("工程師", "醫生", "老師", "畫家", "廚師"),
}


def entity(rng: random.Random) -> str:
    a = "ZKBRMVTLNS"
    b = "aeiou"
    return "".join(rng.choice(a) + rng.choice(b) for _ in range(3)).capitalize()


def fresh_fact(rng: random.Random) -> Tuple[List[Tuple[str, str]], str]:
    who = entity(rng)
    attr = rng.choice(list(ATTRS))
    value = rng.choice(ATTRS[attr])
    teach = f"記住：{who}的{attr}是{value}。"
    ask = f"{who}的{attr}是什麼？"
    return [(teach, "記住囉！"), (ask, value)], value


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessions", type=int, default=477000)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--memory", type=int, default=32)
    p.add_argument("--max-len", type=int, default=256)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--synthetic-ratio", type=float, default=0.25)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="xpu")
    p.add_argument("--save-every", type=int, default=500)
    p.add_argument("--save-dir", default=str(REPO / "data" / "models" / "angela_qwen_rmt_fact"))
    p.add_argument(
        "--adapter-dir", default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_adapter")
    )
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_fact.json")
    )
    args = p.parse_args()

    tok = AutoTokenizer.from_pretrained(str(BASE), trust_remote_code=True)
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    start_id = tok.convert_tokens_to_ids("<|im_start|>")
    eos_id = tok.convert_tokens_to_ids("<|im_end|>")

    sessions = []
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
    model = QwenRMT(base, args.memory).to(torch.device(args.device))
    model.train()
    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=args.lr)

    rng = random.Random(20261129)
    began = time.time()
    facts_seen = 0
    for step in range(args.steps):
        opt.zero_grad()
        total = 0.0
        for _ in range(args.batch):
            if rng.random() < args.synthetic_ratio:
                session, _ = fresh_fact(rng)
                facts_seen += 1
            else:
                session = sessions[rng.randrange(len(sessions))]
            state = None
            for turn_idx, (user, assistant) in enumerate(session[:4]):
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
        if step % 100 == 0:
            print(
                f"step {step} loss={(total / args.batch).item():.4f} facts={facts_seen}", flush=True
            )
        if args.save_every and step and step % args.save_every == 0:
            save = Path(args.save_dir)
            save.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "memory": args.memory}, save / "model.pt")
            tok.save_pretrained(str(save))
            print(f"checkpoint saved at step {step}", flush=True)

    def integrated(mode: str, samples: int) -> Tuple[int, list]:
        hits, shown = 0, []
        for _ in range(samples):
            session, value = fresh_fact(rng)
            model.eval()
            with torch.no_grad():
                teach, ask = session[0], session[1]
                t = torch.tensor(
                    [[start_id] + enc(teach[0]) + [eos_id] + enc(teach[1]) + [eos_id]],
                    device=model.device,
                )
                _, state = model(t[:, :-1], None)
                if mode == "zero":
                    state = torch.zeros_like(state)
                elif mode == "random":
                    state = torch.randn_like(state)
                elif mode == "none":
                    state = None
                q = torch.tensor([[start_id] + enc(ask[0]) + [eos_id]], device=model.device)
                gen = list(q[0])
                fixed = state
                for _ in range(48):
                    logits, _ = model(torch.tensor([gen], device=model.device), fixed)
                    nxt = int(logits[0, -1].argmax())
                    gen.append(nxt)
                    if nxt == eos_id:
                        break
            got = tok.decode(gen[len(q[0]) :], skip_special_tokens=True).strip()
            ok = value in got
            hits += int(ok)
            if len(shown) < 4:
                shown.append({"gold": value, "got": got[:100], "ok": ok})
        model.train()
        return hits, shown

    real, samples = integrated("real", 30)
    zero, _ = integrated("zero", 30)
    rnd, _ = integrated("random", 30)
    none, _ = integrated("none", 30)
    gate_pass = real >= 12 and real - max(zero, rnd) >= 8 and zero <= 5
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": "Qwen3-0.6B + RMT state, WRITE supervised by natural-language facts",
        "steps": args.steps,
        "facts_seen": facts_seen,
        "memory": args.memory,
        "seconds": round(time.time() - began, 1),
        "integrated_ablation": {
            "real": real,
            "zero": zero,
            "random": rnd,
            "none_control": none,
            "delta": real - max(zero, rnd),
        },
        "gate_pass": gate_pass,
        "pre_registered": "real>=12/30, delta>=8, zero<=5/30",
        "samples": samples,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    adapter = Path(args.adapter_dir)
    adapter.mkdir(parents=True, exist_ok=True)
    keep = {k: v for k, v in model.state_dict().items() if "lora_" in k or k.startswith("mem")}
    torch.save(
        {
            "state_dict": keep,
            "base": "Qwen/Qwen3-0.6B",
            "memory": args.memory,
            "recipe": "natural-fact BPTT write supervision; no 36-char readout CE",
        },
        adapter / "adapter.pt",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
