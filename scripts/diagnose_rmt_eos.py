#!/usr/bin/env python3
"""P4: why does a non-empty RMT state produce an immediate EOS?

Read-only diagnostic. It teaches one fact, then inspects the *first-step*
logits after the ask prefix under three read arms (zero state, full state with
the fact key, full state without the key) and two input assemblies (the current
harness prefix and a chat-formatted prefix with the assistant marker). It also
records state value statistics. Nothing is written back into the model or the
checkpoint, and no generation is scored here.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import random
import sys
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

REPO = Path(__file__).resolve().parent.parent
SEED = 20261214
sys.path.insert(0, str(REPO / "scripts"))
from probe_rmt_oracle_decode import git_output, sha256_file  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def state_statistics(state: torch.Tensor, slots: int, memory: int) -> dict:
    """Value ranges, non-finite counts and per-slot norms of a memory state."""
    shaped = state.reshape(state.shape[0], slots, memory, state.shape[-1])
    return {
        "min": float(state.min().item()),
        "max": float(state.max().item()),
        "absmax": float(state.abs().max().item()),
        "mean": float(state.mean().item()),
        "std": float(state.std().item()),
        "nan_count": int(torch.isnan(state).sum().item()),
        "inf_count": int(torch.isinf(state).sum().item()),
        "slot_norms": [float(slot.norm().item()) for slot in shaped[0]],
    }


def first_step_distribution(logits: torch.Tensor, tokenizer, eos_id: int, top_k: int = 10) -> dict:
    """Summarise the next-token distribution: top-k, EOS probability/rank, entropy."""
    logits = logits.float()
    if not torch.isfinite(logits).all():
        return {"non_finite_logits": True}
    probs = torch.softmax(logits, dim=-1)
    top = torch.topk(probs, k=top_k)
    eos_prob = float(probs[eos_id].item())
    eos_rank = int((probs > probs[eos_id]).sum().item()) + 1
    p = probs.double()
    entropy = float(-(p * torch.log(p.clamp_min(1e-300))).sum().item())
    argmax_id = int(top.indices[0].item())
    return {
        "argmax": {
            "id": argmax_id,
            "text": tokenizer.decode([argmax_id], skip_special_tokens=False),
            "prob": float(top.values[0].item()),
        },
        "top_k": [
            {
                "id": int(i),
                "text": tokenizer.decode([int(i)], skip_special_tokens=False),
                "prob": float(v),
            }
            for v, i in zip(top.values.tolist(), top.indices.tolist())
        ],
        "eos_id": eos_id,
        "eos_prob": eos_prob,
        "eos_rank": eos_rank,
        "entropy": entropy,
        "logit_eos": float(logits[eos_id].item()),
        "logit_max": float(logits.max().item()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True)
    parser.add_argument("--device", choices=("xpu", "cpu", "cuda"), default="xpu")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    adapter_path = Path(args.adapter).expanduser().resolve()
    base_path = Path(args.base).expanduser().resolve()
    out_path = Path(args.out).expanduser().resolve()
    if not adapter_path.is_file():
        parser.error(f"adapter not found: {adapter_path}")
    if not (base_path / "config.json").is_file():
        parser.error(f"base model config not found: {base_path / 'config.json'}")
    if out_path.exists():
        parser.error(f"refusing to overwrite existing result: {out_path}")
    if args.device == "xpu" and not (hasattr(torch, "xpu") and torch.xpu.is_available()):
        parser.error("XPU requested but torch.xpu.is_available() is False")

    device = torch.device(args.device)
    base = AutoModelForCausalLM.from_pretrained(
        str(base_path), torch_dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    model = GatedQwenRMT(
        base,
        memory=args.memory,
        slots=args.slots,
        slot_rule="round_robin",
        empty_init=args.empty_init,
        key_channel=True,
    )
    payload = torch.load(adapter_path, map_location="cpu", weights_only=False)
    stored_memory = int(payload.get("memory", args.memory))
    stored_slots = int(payload.get("slots", args.slots))
    if stored_memory != args.memory or stored_slots != args.slots:
        raise RuntimeError(
            f"adapter architecture mismatch: checkpoint memory={stored_memory}, slots={stored_slots}; "
            f"requested memory={args.memory}, slots={args.slots}. Stop; do not reshape the checkpoint."
        )
    loaded = model.load_state_dict(payload["state_dict"], strict=False)
    del payload
    model.to(device).eval()
    tokenizer = AutoTokenizer.from_pretrained(str(base_path), trust_remote_code=True)
    start_id = tokenizer.convert_tokens_to_ids("<|im_start|>")
    eos_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    pad_id = tokenizer.pad_token_id
    if start_id is None or eos_id is None:
        raise RuntimeError("Qwen chat boundary tokens were not found")
    encode = lambda value: tokenizer.encode(value, add_special_tokens=False)

    rng = random.Random(SEED)
    attrs = list(ATTRS)
    records = []
    for sample_index in range(args.samples):
        model._write_count = 0
        model.slot_keys.zero_()
        model.slot_lru.zero_()
        state = None
        subject = entity(rng)
        relation = rng.choice(attrs)
        gold = rng.choice(ATTRS[relation])
        teach = f"記住：{subject}的{relation}是{gold}。"
        key = make_fact_key(teach, base.config.hidden_size)
        teach_ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
        with torch.inference_mode():
            _, state = model(
                torch.tensor([teach_ids[:-1]], dtype=torch.long, device=device),
                state,
                fact_key=key,
            )
        gold_slot = int(model.last_written_slot)

        question = f"{subject}的{relation}是什麼？"
        ask_key = make_fact_key(question, base.config.hidden_size)
        variants = {
            "harness": [start_id] + encode(question) + [eos_id],
            "chat_assistant": (
                [start_id]
                + encode("user\n" + question)
                + [eos_id]
                + encode("\n")
                + [start_id]
                + encode("assistant\n")
            ),
        }
        arms = {
            "zero_memory": (torch.zeros_like(state), ask_key),
            "full_memory": (state, ask_key),
            "full_no_key": (state, None),
        }
        item = {
            "sample": sample_index,
            "subject": subject,
            "relation": relation,
            "gold": gold,
            "gold_slot": gold_slot,
            "state_statistics": state_statistics(state, args.slots, args.memory),
            "variants": {},
        }
        for variant_name, prefix in variants.items():
            item["variants"][variant_name] = {
                "prompt": tokenizer.decode(prefix, skip_special_tokens=False),
                "input_ids": prefix,
                "arms": {},
            }
            for arm_name, (arm_state, arm_key) in arms.items():
                input_ids = torch.tensor([prefix], dtype=torch.long, device=device)
                with torch.inference_mode():
                    logits, _ = model(input_ids, arm_state, write=False, fact_key=arm_key)
                item["variants"][variant_name]["arms"][arm_name] = first_step_distribution(
                    logits[0, -1], tokenizer, eos_id
                )
        records.append(item)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "P4 root-cause diagnosis of immediate EOS under a non-empty RMT state",
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "stop_control": {
            "eos_token_id": eos_id,
            "pad_token_id": pad_id,
            "min_new_tokens": 0,
            "stop_sequences": [],
            "note": "the probe loop stops only when the model itself emits <|im_end|>",
        },
        "run_manifest": {
            "cli": sys.argv,
            "seed": SEED,
            "samples": args.samples,
            "memory": args.memory,
            "slots": args.slots,
            "empty_init": args.empty_init,
            "device": str(device),
            "device_name": (
                torch.xpu.get_device_name(0) if device.type == "xpu" else platform.processor()
            ),
            "code_commit": git_output("rev-parse", "HEAD") or "unknown",
            "code_dirty": bool(git_output("status", "--porcelain")),
            "script_sha256": sha256_file(Path(__file__).resolve()),
        },
        "model_load_missing_keys": loaded.missing_keys,
        "model_load_unexpected_keys": loaded.unexpected_keys,
        "records": records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for item in records:
        print(f"sample {item['sample']} gold={item['gold']} slot={item['gold_slot']}")
        for variant, vdata in item["variants"].items():
            for arm, adata in vdata["arms"].items():
                if "argmax" not in adata:
                    print(f"  {variant:15s} {arm:12s} NON-FINITE LOGITS")
                    continue
                print(
                    f"  {variant:15s} {arm:12s} argmax={adata['argmax']['text']!r:12s}"
                    f" p={adata['argmax']['prob']:.3f} eos_p={adata['eos_prob']:.3f}"
                    f" eos_rank={adata['eos_rank']} H={adata['entropy']:.2f}"
                )
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
