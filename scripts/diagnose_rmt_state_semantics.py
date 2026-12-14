#!/usr/bin/env python3
"""P4-B: isolate the teach termination semantics behind the EOS preference.

Four teach variants share the same checkpoint, sample, fact key, write path and
read path; only the trailing acknowledgement differs:

- A_original: the exact P4 baseline input (final EOS dropped)
- A_full:     same text, but the final turn-end marker is fed as a token
- B_no_ack:   acknowledgement removed (sequence ends at the teach turn marker)
- C_neutral:  acknowledgement replaced by a neutral 5-token sentence
- D_negated:  acknowledgement replaced by an opposite-meaning 5-token sentence

For each variant it records the first-step distribution after the ask prefix,
the gold teacher-forced value logprob, and state statistics (norm, absmax,
cosine/L2 distance to the A_full state). Read-only: nothing is written back.
"""

from __future__ import annotations

import argparse
import json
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
from diagnose_rmt_eos import first_step_distribution, state_statistics  # noqa: E402
from probe_rmt_oracle_decode import git_output, sha256_file  # noqa: E402
from probe_rmt_single_fact import value_logprob  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402

ACK = "記住囉！"
NEUTRAL = "好的，我知道了。"
NEGATED = "我忘記了！"


def build_teach_ids(
    start_id: int, eos_id: int, encode, teach: str, tail: str | None, final_eos: bool
) -> list[int]:
    """Teach turn plus an optional acknowledgement; final_eos controls the last marker."""
    ids = [start_id] + encode(teach) + [eos_id]
    if tail is not None:
        ids += encode(tail)
        if final_eos:
            ids += [eos_id]
    return ids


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
    if start_id is None or eos_id is None:
        raise RuntimeError("Qwen chat boundary tokens were not found")
    encode = lambda value: tokenizer.encode(value, add_special_tokens=False)

    groups = {
        "A_original": (ACK, False),
        "A_full": (ACK, True),
        "B_no_ack": (None, True),
        "C_neutral": (NEUTRAL, True),
        "D_negated": (NEGATED, True),
    }

    rng = random.Random(SEED)
    attrs = list(ATTRS)
    records = []
    repeat_check = None
    for sample_index in range(args.samples):
        subject = entity(rng)
        relation = rng.choice(attrs)
        gold = rng.choice(ATTRS[relation])
        teach = f"記住：{subject}的{relation}是{gold}。"
        teach_key = make_fact_key(teach, base.config.hidden_size)
        if teach_key is None:
            raise RuntimeError(f"fact-key parser rejected teach prompt: {teach}")
        question = f"{subject}的{relation}是什麼？"
        ask_key = make_fact_key(question, base.config.hidden_size)
        if ask_key is None:
            raise RuntimeError(f"fact-key parser rejected ask prompt: {question}")
        prefix = [start_id] + encode(question) + [eos_id]

        item = {
            "sample": sample_index,
            "subject": subject,
            "relation": relation,
            "gold": gold,
            "groups": {},
        }
        reference_state = None
        for group_name, (tail, final_eos) in groups.items():
            teach_ids = build_teach_ids(start_id, eos_id, encode, teach, tail, final_eos)
            model._write_count = 0
            model.slot_keys.zero_()
            model.slot_lru.zero_()
            state = None
            with torch.inference_mode():
                _, state = model(
                    torch.tensor([teach_ids], dtype=torch.long, device=device),
                    state,
                    fact_key=teach_key,
                )
            stats = state_statistics(state, args.slots, args.memory)
            if reference_state is None:
                stats["cosine_to_A_full"] = None
                stats["l2_to_A_full"] = None
                reference_state = state.clone()
            else:
                stats["cosine_to_A_full"] = float(
                    torch.nn.functional.cosine_similarity(
                        state.flatten(), reference_state.flatten(), dim=0
                    ).item()
                )
                stats["l2_to_A_full"] = float((state - reference_state).norm().item())

            input_ids = torch.tensor([prefix], dtype=torch.long, device=device)
            with torch.inference_mode():
                logits, _ = model(input_ids, state, write=False, fact_key=ask_key)
            first_step = first_step_distribution(logits[0, -1], tokenizer, eos_id)

            gold_ids = encode(gold)
            full_ids = prefix + gold_ids
            with torch.inference_mode():
                gold_logits, _ = model(
                    torch.tensor([full_ids[:-1]], dtype=torch.long, device=device),
                    state,
                    write=False,
                    fact_key=ask_key,
                )
            gold_scored = value_logprob(
                gold_logits,
                torch.tensor([full_ids[1:]], dtype=torch.long, device=device),
                len(prefix) - 1,
                len(gold_ids),
            )
            gold_in_top = (
                any(
                    entry["text"] and entry["text"] in gold for entry in first_step.get("top_k", [])
                )
                if "top_k" in first_step
                else None
            )
            item["groups"][group_name] = {
                "teach_input_ids": teach_ids,
                "teach_input_tokens": len(teach_ids),
                "state": stats,
                "first_step": first_step,
                "gold_in_top10": gold_in_top,
                "gold_value_logprob": gold_scored,
            }

            if sample_index == 0 and group_name == "A_full":
                repeat_state = None
                model._write_count = 0
                model.slot_keys.zero_()
                model.slot_lru.zero_()
                with torch.inference_mode():
                    _, repeat_state = model(
                        torch.tensor([teach_ids], dtype=torch.long, device=device),
                        repeat_state,
                        fact_key=teach_key,
                    )
                    repeat_logits, _ = model(input_ids, repeat_state, write=False, fact_key=ask_key)
                repeat_first = first_step_distribution(repeat_logits[0, -1], tokenizer, eos_id)
                repeat_check = {
                    "group": group_name,
                    "sample": sample_index,
                    "eos_prob_identical": repeat_first.get("eos_prob")
                    == first_step.get("eos_prob"),
                    "state_identical": bool(torch.equal(repeat_state, state)),
                    "eos_prob_first": first_step.get("eos_prob"),
                    "eos_prob_repeat": repeat_first.get("eos_prob"),
                }
        records.append(item)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "P4-B teach termination-semantics isolation",
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "groups": {
            name: {"tail": tail, "final_eos": final_eos}
            for name, (tail, final_eos) in groups.items()
        },
        "tail_token_counts": {
            "ack": len(encode(ACK)),
            "neutral": len(encode(NEUTRAL)),
            "negated": len(encode(NEGATED)),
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
        "determinism_check": repeat_check,
        "model_load_missing_keys": loaded.missing_keys,
        "model_load_unexpected_keys": loaded.unexpected_keys,
        "records": records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    for item in records:
        print(f"sample {item['sample']} gold={item['gold']}")
        for name, data in item["groups"].items():
            fs = data["first_step"]
            if "argmax" not in fs:
                print(f"  {name:11s} NON-FINITE LOGITS")
                continue
            print(
                f"  {name:11s} tok={data['teach_input_tokens']:3d}"
                f" eos_p={fs['eos_prob']:.3f} eos_rank={fs['eos_rank']:3d} H={fs['entropy']:.2f}"
                f" argmax={fs['argmax']['text']!r:10s} gold_in_top10={data['gold_in_top10']}"
                f" gold_lp={data['gold_value_logprob']['mean_logprob']:.2f}"
                f" cos={data['state']['cosine_to_A_full'] if data['state']['cosine_to_A_full'] is None else round(data['state']['cosine_to_A_full'], 3)}"
            )
    print(f"determinism_check: {repeat_check}")
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
