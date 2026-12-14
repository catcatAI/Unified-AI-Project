#!/usr/bin/env python3
"""P5: matched controls for the single-fact identifiability experiment.

Six read conditions per sample (see RMT_P5_CONTROLS_PREREG_2026-12-14.md):
zero, target_only, target_plus_distractors (full), the same four-fact state
masked to the target slot (oracle) and to a deterministic wrong slot (random),
and distractors_only (the target fact was never written).

Every write scenario re-initialises the state and slot metadata. Reads are
write=False. Read-only diagnostic: no model or checkpoint change.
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
TARGET_DISTRACTORS = 3
DISTRACTORS = 4  # the distractors-only control writes all four, matching four-slot occupancy
sys.path.insert(0, str(REPO / "scripts"))
from probe_rmt_oracle_decode import (  # noqa: E402
    _normalise,
    choose_wrong_slot,
    git_output,
    mask_state_to_slot,
    sha256_file,
    state_stats,
    weight_identity,
)
from probe_rmt_single_fact import rank_candidates, value_logprob  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def teach_fact(model, state, teach: str, key, device, start_id, eos_id, encode):
    """Write one fact turn into the state (write path untouched)."""
    teach_ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
    with torch.inference_mode():
        _, new_state = model(
            torch.tensor([teach_ids[:-1]], dtype=torch.long, device=device),
            state,
            fact_key=key,
        )
    return new_state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--max-gen", type=int, default=24)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True)
    parser.add_argument("--device", choices=("xpu", "cpu", "cuda"), default="xpu")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.slots < max(1 + TARGET_DISTRACTORS, DISTRACTORS):
        parser.error(
            f"--slots must be >= {max(1 + TARGET_DISTRACTORS, DISTRACTORS)} for the matched controls"
        )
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
        target_key = make_fact_key(target_teach, base.config.hidden_size)
        question = f"{subject}的{relation}是什麼？"
        ask_key = make_fact_key(question, base.config.hidden_size)
        if target_key is None or ask_key is None:
            raise RuntimeError("fact-key parser rejected a generated prompt")
        distractor_teaches = []
        seen = {(subject, relation)}
        while len(distractor_teaches) < DISTRACTORS:
            d_subject = entity(rng)
            d_relation = rng.choice(attrs)
            if (d_subject, d_relation) in seen:
                continue
            seen.add((d_subject, d_relation))
            d_gold = rng.choice(ATTRS[d_relation])
            distractor_teaches.append(f"記住：{d_subject}的{d_relation}是{d_gold}。")

        candidates = list(ATTRS[relation])
        prefix = [start_id] + encode(question) + [eos_id]

        def build_state(facts):
            model._write_count = 0
            model.slot_keys.zero_()
            model.slot_lru.zero_()
            state = None
            slots = []
            for teach in facts:
                key = make_fact_key(teach, base.config.hidden_size)
                state = teach_fact(model, state, teach, key, device, start_id, eos_id, encode)
                slots.append(int(model.last_written_slot))
            return state, slots

        target_state, target_slots = build_state([target_teach])
        multi_state, multi_slots = build_state(
            [target_teach] + distractor_teaches[:TARGET_DISTRACTORS]
        )
        distractor_state, _ = build_state(distractor_teaches)
        target_slot = multi_slots[0]
        wrong_slot = choose_wrong_slot(SEED, sample_index, 0, args.slots, target_slot)
        if wrong_slot is None:
            raise RuntimeError("no wrong slot available; increase --slots")

        reads = {
            "zero": torch.zeros_like(multi_state),
            "target_only": target_state,
            "target_plus_distractors": multi_state,
            "target_plus_distractors_oracle": mask_state_to_slot(
                multi_state, args.slots, args.memory, target_slot
            ),
            "target_plus_distractors_random": mask_state_to_slot(
                multi_state, args.slots, args.memory, wrong_slot
            ),
            "distractors_only": distractor_state,
        }
        item = {
            "sample": sample_index,
            "subject": subject,
            "relation": relation,
            "gold": gold,
            "target_slot": target_slot,
            "random_slot_kept": wrong_slot,
            "distractor_teaches": distractor_teaches,
            "conditions": {},
        }
        for name, read_state in reads.items():
            scores = {}
            details = {}
            for candidate in candidates:
                cand_ids = encode(candidate)
                full = prefix + cand_ids
                with torch.inference_mode():
                    logits, _ = model(
                        torch.tensor([full[:-1]], dtype=torch.long, device=device),
                        read_state,
                        write=False,
                        fact_key=ask_key,
                    )
                scored = value_logprob(
                    logits,
                    torch.tensor([full[1:]], dtype=torch.long, device=device),
                    len(prefix) - 1,
                    len(cand_ids),
                )
                scores[candidate] = scored["mean_logprob"]
                details[candidate] = scored
            ranking = rank_candidates(scores, gold)

            generated_ids = list(prefix)
            stop_reason = "max_gen"
            with torch.inference_mode():
                for _ in range(args.max_gen):
                    ids = torch.tensor([generated_ids], dtype=torch.long, device=device)
                    logits, _ = model(ids, read_state, write=False, fact_key=ask_key)
                    nxt = int(logits[0, -1].argmax().item())
                    generated_ids.append(nxt)
                    if nxt == eos_id:
                        stop_reason = "eos"
                        break
            answer_ids = generated_ids[len(prefix) :]
            generated = tokenizer.decode(answer_ids, skip_special_tokens=True).strip()
            item["conditions"][name] = {
                "candidate_scores": details,
                "ranking": ranking,
                "free_generation": {
                    "text": generated,
                    "exact_match": generated == gold,
                    "normalized_match": _normalise(generated) == _normalise(gold),
                    "contains_gold": gold in generated,
                    "empty": not bool(generated),
                    "token_count": len(answer_ids) - int(stop_reason == "eos"),
                    "stop_reason": stop_reason,
                },
                **state_stats(read_state, multi_state, args.slots, args.memory),
            }
        records.append(item)

    summary = {}
    for condition in records[0]["conditions"]:
        rows = [r["conditions"][condition] for r in records]
        ranks = [row["ranking"]["gold_rank"] for row in rows]
        summary[condition] = {
            "top1_is_gold": f"{sum(row['ranking']['top1_is_gold'] for row in rows)}/{len(rows)}",
            "mean_gold_rank": sum(ranks) / len(ranks),
            "mrr": sum(1.0 / rank for rank in ranks) / len(ranks),
            "gold_mean_logprob": sum(
                row["candidate_scores"][r["gold"]]["mean_logprob"] for r, row in zip(records, rows)
            )
            / len(rows),
            "free_exact_match": f"{sum(row['free_generation']['exact_match'] for row in rows)}/{len(rows)}",
            "free_normalized_match": f"{sum(row['free_generation']['normalized_match'] for row in rows)}/{len(rows)}",
            "free_contains_gold": f"{sum(row['free_generation']['contains_gold'] for row in rows)}/{len(rows)}",
            "free_empty": f"{sum(row['free_generation']['empty'] for row in rows)}/{len(rows)}",
            "mean_nonzero_slots": sum(row["nonzero_slots"] for row in rows) / len(rows),
            "n": len(rows),
        }

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "P5 matched-control dry run for single-fact identifiability",
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "weight_identity": weight_identity(adapter_path, sha256_file(adapter_path), base_path),
        "chance": {"top1": 0.2, "mean_rank": 3.0, "mrr": 1 / 5 + 1 / 10 + 1 / 15 + 1 / 20 + 1 / 25},
        "summary": summary,
        "run_manifest": {
            "cli": sys.argv,
            "seed": SEED,
            "samples": args.samples,
            "distractors": DISTRACTORS,
            "memory": args.memory,
            "slots": args.slots,
            "max_gen": args.max_gen,
            "empty_init": args.empty_init,
            "device": str(device),
            "device_name": (
                torch.xpu.get_device_name(0) if device.type == "xpu" else platform.processor()
            ),
            "code_commit": git_output("rev-parse", "HEAD") or "unknown",
            "code_dirty": bool(git_output("status", "--porcelain")),
            "script_sha256": sha256_file(Path(__file__).resolve()),
            "determinism_note": "XPU repeats are not bitwise identical (~1e-6..1e-4); compare beyond that scale.",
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
