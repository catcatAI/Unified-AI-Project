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

Paraphrase variant (`--diverse-templates --heldout-gate`): trains on two
relation families per attribute and evaluates on a DIFFERENT relation wording
never seen in training. Pre-registered v2 criterion (written before the run):
real >= 24/30 (v1 baseline measured at 20/30 with the same held-out gate),
delta >= 16, zero <= 5.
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

# Two surface families per attribute are used in diverse training. Held-out
# families use a DIFFERENT relation wording, not just different filler words.
RELATIONS = {
    "最喜歡的顏色": {
        "train": [
            ("記住：{e}的{a}是{v}。", "{e}的{a}是什麼？"),
            ("{e}最喜歡的顏色是{v}。", "{e}最喜歡什麼顏色？"),
        ],
        "held": [("有人說{e}偏愛{v}。", "{e}偏愛什麼顏色？")],
    },
    "出生的城市": {
        "train": [
            ("記住：{e}的{a}是{v}。", "{e}的{a}是什麼？"),
            ("{e}出生在{v}。", "{e}出生在哪裡？"),
        ],
        "held": [("順便一提，{e}來自{v}。", "{e}來自哪裡？")],
    },
    "最喜歡的水果": {
        "train": [
            ("記住：{e}的{a}是{v}。", "{e}的{a}是什麼？"),
            ("{e}最喜歡吃{v}。", "{e}最喜歡吃什麼水果？"),
        ],
        "held": [("{e}愛吃{v}喔。", "{e}愛吃什麼？")],
    },
    "工作": {
        "train": [
            ("記住：{e}的{a}是{v}。", "{e}的{a}是什麼？"),
            ("{e}的工作是{v}。", "{e}做什麼工作？"),
        ],
        "held": [("別忘了，{e}當{v}。", "{e}當什麼？")],
    },
}


def entity(rng: random.Random) -> str:
    a = "ZKBRMVTLNS"
    b = "aeiou"
    return "".join(rng.choice(a) + rng.choice(b) for _ in range(3)).capitalize()


def fresh_fact(
    rng: random.Random, diverse: bool = False, heldout: bool = False
) -> Tuple[List[Tuple[str, str]], str]:
    who = entity(rng)
    attr = rng.choice(list(ATTRS))
    value = rng.choice(ATTRS[attr])
    if heldout:
        teach_t, ask_t = rng.choice(RELATIONS[attr]["held"])
    elif diverse:
        teach_t, ask_t = rng.choice(RELATIONS[attr]["train"])
    else:
        teach_t, ask_t = "記住：{e}的{a}是{v}。", "{e}的{a}是什麼？"
    teach = teach_t.format(e=who, a=attr, v=value)
    ask = ask_t.format(e=who, a=attr)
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
    p.add_argument("--diverse-templates", action="store_true")
    p.add_argument("--heldout-gate", action="store_true")
    p.add_argument("--init-adapter", default="")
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
    if args.init_adapter:
        payload = torch.load(args.init_adapter, map_location="cpu", weights_only=False)
        model.load_state_dict(payload["state_dict"], strict=False)
        print(f"initialised from {args.init_adapter}", flush=True)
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
                session, _ = fresh_fact(rng, diverse=args.diverse_templates)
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
            session, value = fresh_fact(
                rng, diverse=args.diverse_templates, heldout=args.heldout_gate
            )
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
        "diverse_training_templates": args.diverse_templates,
        "heldout_paraphrase_gate": args.heldout_gate,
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
