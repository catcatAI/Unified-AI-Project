#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Diagnose why QwenRMTStep gives EMPTY answers on frozen items (0/65).

Three falsifiable hypotheses, all on the EXISTING frozen items:
  H1 EOS too early: first generated token is <|im_end|> (no answer at all).
  H2 prompt mismatch: train format vs bare "Question: ...\nAnswer:" vs chat
     template changes the first token / non-empty rate.
  H3 adapter/mem overwrote language: compare
       full  = QwenRMT (LoRA + mem write/read)      <- currently 0/65
       lora  = PEFT base, LoRA on, NO mem tokens   <- isolates LoRA
       base  = PEFT base with adapter DISABLED     <- pure pretrained Qwen
  If `base` answers and `full` empties, the loss is in our trained delta, not
  in scale. If `base` also empties, the frozen item format is the problem.

This script is a DIAGNOSTIC: it does not touch core_control.json, the gate, or
the published 0.00.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from ai.core.qwen_rmt_step import QwenRMTStep  # noqa: E402
from run_benchmarks import load_dataset  # noqa: E402


def build_prompts(core, question: str) -> dict:
    tok = core._tok
    start, eos = core.start_id, core.eos_id
    train = [start] + core.encode(question) + [eos]
    bare = core.encode(f"Question: {question}\nAnswer:")
    try:
        chat = tok.apply_chat_template([{"role": "user", "content": question}], tokenize=True)
    except Exception:
        chat = train
    return {"train": train, "bare": bare, "chat": list(chat)}


def first_token(core, arm: str, ids: list, state) -> int:
    import torch

    t = torch.tensor([ids], dtype=torch.long, device=core.device)
    with torch.no_grad():
        if arm == "full":
            logits, _ = core._model(t[:, :-1], state)
        elif arm == "lora":
            logits = core._model.base(input_ids=t).logits
        else:  # base: adapter disabled
            with core._model.base.disable_adapter():
                logits = core._model.base(input_ids=t).logits
    return int(logits[0, -1].argmax())


def generate(core, arm: str, ids: list, state, max_gen: int) -> str:
    import torch

    gen = list(ids)
    state_in = state
    for _ in range(max_gen):
        t = torch.tensor([gen], dtype=torch.long, device=core.device)
        with torch.no_grad():
            if arm == "full":
                logits, state_in = core._model(t[:, :-1], state_in)
            elif arm == "lora":
                logits = core._model.base(input_ids=t).logits
            else:
                with core._model.base.disable_adapter():
                    logits = core._model.base(input_ids=t).logits
        nxt = int(logits[0, -1].argmax())
        gen.append(nxt)
        if nxt == core.eos_id:
            break
    return core.decode(gen[len(ids) :]).strip()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--suite", default="knowledge")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--max-gen", type=int, default=24)
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "qwen_empty_diagnosis.json")
    )
    args = p.parse_args()

    began = time.time()
    core = QwenRMTStep(args.adapter, args.base, device=args.device)
    items = [it for it in load_dataset() if it.suite == args.suite]
    if args.limit:
        items = items[: args.limit]

    arms = ("full", "lora", "base")
    formats = ("train", "bare")
    report = {}
    for arm in arms:
        report[arm] = {}
        for fmt in formats:
            firsts, answers = [], []
            for it in items:
                ids = build_prompts(core, it.q)[fmt]
                state = core.init_state()
                tensor_state = core.attach_state(state).tensors["h"]
                firsts.append(first_token(core, arm, ids, tensor_state))
                answers.append(generate(core, arm, ids, tensor_state, args.max_gen))
            eos_hits = sum(int(t == core.eos_id) for t in firsts)
            non_empty = sum(int(bool(a)) for a in answers)
            report[arm][fmt] = {
                "n": len(items),
                "first_is_eos": f"{eos_hits}/{len(items)}",
                "non_empty": f"{non_empty}/{len(items)}",
                "mean_chars": round(sum(len(a) for a in answers) / len(items), 1),
                "samples": [a[:80] for a in answers[:3]],
            }
            print(
                f"{arm:4s} {fmt:5s} first_eos={eos_hits:2d}/{len(items)} "
                f"non_empty={non_empty:2d}/{len(items)}",
                flush=True,
            )

    text = json.dumps(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "suite": args.suite,
            "items": len(items),
            "arms": report,
            "H1": "first_is_eos high => EOS too early",
            "H3": "base answers but full empties => trained delta is the cause",
            "seconds": round(time.time() - began, 1),
        },
        ensure_ascii=False,
        indent=2,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
