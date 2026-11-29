#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Verify the uploaded Qwen+RMT adapter by re-running the state ablation.

Loads ONLY the small adapter (LoRA + memory/write/read parameters) on top of
the public base model, then measures held-out recall with real / zero / random
state. This is the reproduction recipe referenced by the HF model card.

Usage:
    python scripts/verify_qwen_rmt_adapter.py --samples 30
    python scripts/verify_qwen_rmt_adapter.py \
        --base Qwen/Qwen3-0.6B \
        --adapter data/artifacts/angela_qwen_rmt_adapter/adapter.pt
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Tuple

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_qwen_rmt import QwenRMT  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DEFAULT_ADAPTER = REPO / "data" / "artifacts" / "angela_qwen_rmt_adapter" / "adapter.pt"
DEFAULT_BASE = REPO / "data" / "models" / "qwen3-0.6b"
LORA = LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM")


def build(base_id: str, adapter_path: Path):
    tok_dir = adapter_path.parent
    if not (tok_dir / "tokenizer.json").exists():
        tok_dir = Path(base_id)  # adapter-only directory: use the base tokenizer
    tok = AutoTokenizer.from_pretrained(str(tok_dir), trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(
        base_id, dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(base, LORA)
    model = QwenRMT(base, 32)
    payload = torch.load(adapter_path, map_location="cpu", weights_only=False)
    shipped = payload["state_dict"]
    # The base weights come from the public checkpoint; only LoRA + memory
    # parameters are shipped. Accept missing base keys, but require EVERY
    # trainable key to be present (otherwise the verification is meaningless).
    loaded = model.load_state_dict(shipped, strict=False)
    expected = {k for k in model.state_dict() if "lora_" in k or k.startswith("mem")}
    missing = expected - set(shipped)
    if missing or loaded.unexpected_keys:
        raise RuntimeError(
            f"adapter mismatch: missing={sorted(missing)[:3]} "
            f"unexpected={loaded.unexpected_keys[:3]}"
        )
    model.eval()
    return model, tok, payload


def recall(model, tok, mode: str, samples: int, rng: random.Random) -> Tuple[int, list]:
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    start = tok.convert_tokens_to_ids("<|im_start|>")
    eos = tok.convert_tokens_to_ids("<|im_end|>")
    hits, shown = 0, []
    for _ in range(samples):
        code = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(8))
        teach, ask = f"記住代號 {code}", "代號？"
        with torch.no_grad():
            t = torch.tensor(
                [[start] + enc(teach) + [eos] + enc("記住囉！") + [eos]], device=model.device
            )
            _, state = model(t[:, :-1], None)
            if mode == "zero":
                state = torch.zeros_like(state)
            elif mode == "random":
                state = torch.randn_like(state)
            q = torch.tensor([[start] + enc(ask) + [eos]], device=model.device)
            gen = list(q[0])
            for _ in range(48):
                logits, _ = model(torch.tensor([gen], device=model.device), state)
                nxt = int(logits[0, -1].argmax())
                gen.append(nxt)
                if nxt == eos:
                    break
        got = tok.decode(gen[len(q[0]) :], skip_special_tokens=True).strip().lstrip("。 ")
        ok = code in got
        hits += int(ok)
        if len(shown) < 3:
            shown.append({"gold": code, "got": got[:120], "ok": ok})
    return hits, shown


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adapter", default=str(DEFAULT_ADAPTER))
    p.add_argument("--base", default=str(DEFAULT_BASE))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--out", default="")
    args = p.parse_args()

    started = time.time()
    adapter = Path(args.adapter)
    model, tok, payload = build(args.base, adapter)
    model = model.to(torch.device(args.device))
    rng = random.Random(20261129)
    real, samples = recall(model, tok, "real", args.samples, rng)
    zero, _ = recall(model, tok, "zero", args.samples, rng)
    rnd, _ = recall(model, tok, "random", args.samples, rng)
    result = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": str(adapter),
        "base": args.base,
        "trainable_params": sum(v.numel() for v in payload["state_dict"].values()),
        "samples_per_mode": args.samples,
        "ablation": {"real": real, "zero": zero, "random": rnd, "delta": real - max(zero, rnd)},
        "gate_pass": args.samples >= 30 and real >= 8 and real - max(zero, rnd) >= 3,
        "note": (
            "gate threshold (>=8 and delta>=3) is defined for 30 samples; "
            "runs with fewer samples are smoke tests only"
            if args.samples < 30
            else "pre-registered 30-sample gate"
        ),
        "samples": samples,
        "seconds": round(time.time() - started, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return 0 if result["gate_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
