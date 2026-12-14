#!/usr/bin/env python3
"""P5-F: position-balanced single-fact identifiability probe.

Implements RMT_P5F_POSITION_PREREG_2026-12-14.md. For each independent sample:

- write-order rotation: the same four facts are written in an order that puts
  the target fact at slot p (p = 0..3); each p re-initialises state and slot
  metadata, and the achieved target slot is asserted.
- read-time pure permutation: from the p=0 state, cyclically roll the slots
  (r = 0..3) at read time, so content is identical and only the position
  arrangement changes.
- controls: distractors_only (four distractors, no target) and zero state.

Metrics per condition: gold mean logprob, gold rank, top-1, first-step EOS
probability, nonzero slots and state norm. Free generation is intentionally not
run (known EOS collapse; the prereg excludes it).
"""

from __future__ import annotations

import argparse
import hashlib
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
from diagnose_rmt_eos import first_step_distribution  # noqa: E402
from probe_rmt_oracle_decode import (  # noqa: E402
    git_output,
    sha256_file,
    state_stats,
    weight_identity,
)
from probe_rmt_single_fact import rank_candidates, value_logprob  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def write_order_for_position(facts: list, target_index: int, position: int) -> list:
    """Rotate so the fact at target_index is the (position+1)-th write."""
    if not 0 <= position < len(facts):
        raise IndexError(f"position {position} outside [0, {len(facts)})")
    order = facts[target_index:] + facts[:target_index]
    if position == 0:
        return list(order)
    return order[-position:] + order[:-position]


def tensor_hash(tensor: torch.Tensor) -> str:
    data = tensor.detach().cpu().contiguous().numpy().tobytes()
    return hashlib.sha256(data).hexdigest()[:16]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True)
    parser.add_argument("--device", choices=("xpu", "cpu", "cuda"), default="xpu")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.slots != 4:
        parser.error("this probe is preregistered for exactly four slots")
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

    rng = random.Random(SEED)
    attrs = list(ATTRS)
    records = []
    for sample_index in range(args.samples):
        subject = entity(rng)
        relation = rng.choice(attrs)
        gold = rng.choice(ATTRS[relation])
        target_teach = f"記住：{subject}的{relation}是{gold}。"
        question = f"{subject}的{relation}是什麼？"
        ask_key = make_fact_key(question, base.config.hidden_size)
        if ask_key is None:
            raise RuntimeError("fact-key parser rejected the ask prompt")
        candidates = list(ATTRS[relation])
        prefix = [start_id] + encode(question) + [eos_id]

        distractors = []
        seen = {(subject, relation)}
        while len(distractors) < 4:
            d_subject = entity(rng)
            d_relation = rng.choice(attrs)
            if (d_subject, d_relation) in seen:
                continue
            seen.add((d_subject, d_relation))
            distractors.append(
                f"記住：{d_subject}的{d_relation}是{rng.choice(ATTRS[d_relation])}。"
            )

        def build_state(facts):
            model._write_count = 0
            model.slot_keys.zero_()
            model.slot_lru.zero_()
            state = None
            for teach in facts:
                key = make_fact_key(teach, base.config.hidden_size)
                ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
                with torch.inference_mode():
                    _, state = model(
                        torch.tensor([ids[:-1]], dtype=torch.long, device=device),
                        state,
                        fact_key=key,
                    )
            return state

        def read(state_tensor):
            scores, details = {}, {}
            ids = torch.tensor([prefix], dtype=torch.long, device=device)
            with torch.inference_mode():
                logits, _ = model(ids, state_tensor, write=False, fact_key=ask_key)
            first_step = first_step_distribution(logits[0, -1], tokenizer, eos_id)
            for candidate in candidates:
                cand_ids = encode(candidate)
                full = prefix + cand_ids
                with torch.inference_mode():
                    cand_logits, _ = model(
                        torch.tensor([full[:-1]], dtype=torch.long, device=device),
                        state_tensor,
                        write=False,
                        fact_key=ask_key,
                    )
                scored = value_logprob(
                    cand_logits,
                    torch.tensor([full[1:]], dtype=torch.long, device=device),
                    len(prefix) - 1,
                    len(cand_ids),
                )
                scores[candidate] = scored["mean_logprob"]
                details[candidate] = scored
            return {
                "candidate_scores": details,
                "ranking": rank_candidates(scores, gold),
                "first_step": {
                    "eos_prob": first_step.get("eos_prob"),
                    "eos_rank": first_step.get("eos_rank"),
                    "entropy": first_step.get("entropy"),
                    "argmax": first_step.get("argmax"),
                    "top_k": first_step.get("top_k"),
                },
            }

        item = {
            "sample": sample_index,
            "subject": subject,
            "relation": relation,
            "gold": gold,
            "target_teach": target_teach,
            "distractor_teaches": distractors,
            "question_position": {
                "read_block_positions": args.slots * args.memory,
                "question_first_position": args.slots * args.memory,
                "prefix_tokens": len(prefix),
            },
            "conditions": {},
        }

        facts = [target_teach] + distractors[:3]
        rotated_states = {}
        for position in range(args.slots):
            order = write_order_for_position(facts, 0, position)
            model._write_count = 0
            model.slot_keys.zero_()
            model.slot_lru.zero_()
            state = None
            achieved = []
            for teach in order:
                key = make_fact_key(teach, base.config.hidden_size)
                ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
                with torch.inference_mode():
                    _, state = model(
                        torch.tensor([ids[:-1]], dtype=torch.long, device=device),
                        state,
                        fact_key=key,
                    )
                achieved.append(int(model.last_written_slot))
            if achieved[position] != position:
                raise RuntimeError(
                    f"write-order rotation failed: target landed in slot {achieved[position]}, "
                    f"expected {position}"
                )
            rotated_states[position] = state
            shaped = state.reshape(args.slots, args.memory, -1)
            item["conditions"][f"write_order_p{position}"] = {
                "write_order": order,
                "achieved_slots": achieved,
                "slot_content_hashes": [tensor_hash(slot) for slot in shaped],
                **read(state),
            }

        base_state = rotated_states[0]
        shaped = base_state.reshape(1, args.slots, args.memory, -1)
        for roll in range(args.slots):
            rolled = torch.roll(shaped, shifts=roll, dims=1).reshape_as(base_state)
            item["conditions"][f"roll_r{roll}"] = read(rolled)

        distractors_state = build_state(distractors)
        item["conditions"]["distractors_only"] = read(distractors_state)
        item["conditions"]["zero"] = read(torch.zeros_like(base_state))
        records.append(item)

    summary = {}
    condition_names = records[0]["conditions"].keys()
    for condition in condition_names:
        rows = [r["conditions"][condition] for r in records]
        ranks = [row["ranking"]["gold_rank"] for row in rows]
        eos = [row["first_step"]["eos_prob"] for row in rows]
        summary[condition] = {
            "top1_is_gold": f"{sum(row['ranking']['top1_is_gold'] for row in rows)}/{len(rows)}",
            "mean_gold_rank": sum(ranks) / len(ranks),
            "mrr": sum(1.0 / rank for rank in ranks) / len(ranks),
            "mean_eos_prob": sum(eos) / len(eos),
            "n": len(rows),
        }

    adapter_sha = sha256_file(adapter_path)
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "P5-F position-balanced single-fact identifiability",
        "prereg": "docs/06-project-management/RMT_P5F_POSITION_PREREG_2026-12-14.md",
        "adapter": str(adapter_path),
        "adapter_sha256": adapter_sha,
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "weight_identity": weight_identity(adapter_path, adapter_sha, base_path),
        "chance": {"top1": 0.2, "mean_rank": 3.0, "mrr": 1 / 5 + 1 / 10 + 1 / 15 + 1 / 20 + 1 / 25},
        "summary": summary,
        "run_manifest": {
            "cli": sys.argv,
            "seed": SEED,
            "samples": args.samples,
            "memory": args.memory,
            "slots": args.slots,
            "empty_init": args.empty_init,
            "free_generation": "not run (prereg excludes it; known EOS collapse)",
            "device": str(device),
            "device_name": (
                torch.xpu.get_device_name(0) if device.type == "xpu" else platform.processor()
            ),
            "code_commit": git_output("rev-parse", "HEAD") or "unknown",
            "code_dirty": bool(git_output("status", "--porcelain")),
            "script_sha256": sha256_file(Path(__file__).resolve()),
            "prereg_sha256": sha256_file(
                REPO / "docs/06-project-management/RMT_P5F_POSITION_PREREG_2026-12-14.md"
            ),
            "state_init": {
                "empty_init": args.empty_init,
                "reset_per_condition": "write_count=0, slot_keys=0, slot_lru=0, state=None",
            },
        },
        "model_load_missing_keys": loaded.missing_keys,
        "model_load_unexpected_keys": loaded.unexpected_keys,
        "records": records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
