#!/usr/bin/env python3
"""Single-fact identifiability diagnostic for RMT value decoding.

One fact is taught, then the same subject/relation is asked with a fixed set of
candidate values. Each candidate is scored by its teacher-forced value-token
log-likelihood only (EOS/turn terminator excluded), under zero, full, oracle-raw
and random-slot states. Free generation is recorded separately.

This is a diagnostic harness, not a training script, and it does not claim to
implement token copying.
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
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

REPO = Path(__file__).resolve().parent.parent
SEED = 20261214
sys.path.insert(0, str(REPO / "scripts"))
from probe_rmt_oracle_decode import (  # noqa: E402
    choose_wrong_slot,
    git_output,
    mask_state_to_slot,
    sha256_file,
    state_stats,
    weight_identity,
)
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def value_logprob(
    logits: torch.Tensor, target_ids: torch.Tensor, answer_start: int, value_token_count: int
) -> dict:
    """Mean and total logprob over the candidate value tokens only (no EOS)."""
    if logits.ndim != 3 or target_ids.ndim != 2:
        raise ValueError("logits must be [B,T,V] and target_ids [B,T]")
    if value_token_count < 1 or answer_start < 0:
        raise ValueError("value span must be non-empty")
    count = min(value_token_count, logits.shape[1] - answer_start)
    span_logits = logits[:, answer_start : answer_start + count].float()
    span_targets = target_ids[:, answer_start : answer_start + count]
    log_probs = F.log_softmax(span_logits, dim=-1)
    selected = log_probs.gather(-1, span_targets.unsqueeze(-1)).squeeze(-1)
    return {
        "tokens": count,
        "mean_logprob": float(selected.mean().item()),
        "total_logprob": float(selected.sum().item()),
    }


def rank_candidates(scores: dict[str, float], gold: str) -> dict:
    """Rank gold by mean logprob; rank 1 = best, ties count strictly-better only."""
    if gold not in scores:
        raise KeyError(f"gold {gold!r} missing from candidate scores")
    better = sum(1 for value, score in scores.items() if value != gold and score > scores[gold])
    best_other = max((score for value, score in scores.items() if value != gold), default=None)
    return {
        "gold_rank": 1 + better,
        "top1_is_gold": better == 0,
        "margin_vs_best_other": (scores[gold] - best_other) if best_other is not None else None,
        "order": sorted(scores, key=scores.get, reverse=True),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--max-gen", type=int, default=24)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True)
    parser.add_argument("--device", choices=("xpu", "cpu", "cuda"), default="xpu")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.samples < 1:
        parser.error("--samples must be >= 1")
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
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA requested but torch.cuda.is_available() is False")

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
    arms = ["zero_memory", "full_memory", "oracle_raw"]
    if args.slots > 1:
        arms.append("random_slot")
    metrics = {
        arm: {"ranks": [], "top1": 0, "free_exact": 0, "free_contains": 0, "free_empty": 0, "n": 0}
        for arm in arms
    }
    records = []

    for sample_index in range(args.samples):
        model._write_count = 0
        model.slot_keys.zero_()
        model.slot_lru.zero_()
        state = None
        subject = entity(rng)
        relation = rng.choice(attrs)
        gold = rng.choice(ATTRS[relation])
        candidates = list(ATTRS[relation])
        if gold not in candidates:
            raise RuntimeError(f"gold {gold!r} not in candidate set for {relation!r}")
        teach = f"記住：{subject}的{relation}是{gold}。"
        key = make_fact_key(teach, base.config.hidden_size)
        if key is None:
            raise RuntimeError(f"fact-key parser rejected teach prompt: {teach}")
        teach_ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
        with torch.inference_mode():
            _, state = model(
                torch.tensor([teach_ids[:-1]], dtype=torch.long, device=device),
                state,
                fact_key=key,
            )
        gold_slot = int(model.last_written_slot)
        wrong_slot = choose_wrong_slot(SEED, sample_index, 0, args.slots, gold_slot)
        states = {
            "zero_memory": torch.zeros_like(state),
            "full_memory": state,
            "oracle_raw": mask_state_to_slot(state, args.slots, args.memory, gold_slot),
        }
        if wrong_slot is not None:
            states["random_slot"] = mask_state_to_slot(state, args.slots, args.memory, wrong_slot)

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
            "candidates": candidates,
            "gold_slot": gold_slot,
            "random_slot_kept": wrong_slot,
            "arms": {},
        }
        for arm, arm_state in states.items():
            scores = {}
            candidate_details = {}
            for candidate in candidates:
                cand_ids = encode(candidate)
                full = prefix + cand_ids
                input_ids = torch.tensor([full[:-1]], dtype=torch.long, device=device)
                target_ids = torch.tensor([full[1:]], dtype=torch.long, device=device)
                with torch.inference_mode():
                    logits, _ = model(input_ids, arm_state, write=False, fact_key=ask_key)
                scored = value_logprob(logits, target_ids, len(prefix) - 1, len(cand_ids))
                scores[candidate] = scored["mean_logprob"]
                candidate_details[candidate] = scored
            ranking = rank_candidates(scores, gold)

            generated_ids = list(prefix)
            stop_reason = "max_gen"
            with torch.inference_mode():
                for _ in range(args.max_gen):
                    ids = torch.tensor([generated_ids], dtype=torch.long, device=device)
                    logits, _ = model(ids, arm_state, write=False, fact_key=ask_key)
                    nxt = int(logits[0, -1].argmax().item())
                    generated_ids.append(nxt)
                    if nxt == eos_id:
                        stop_reason = "eos"
                        break
            answer_ids = generated_ids[len(prefix) :]
            generated = tokenizer.decode(answer_ids, skip_special_tokens=True).strip()
            exact = generated.strip() == gold
            contains = gold in generated

            metrics[arm]["ranks"].append(ranking["gold_rank"])
            metrics[arm]["top1"] += int(ranking["top1_is_gold"])
            metrics[arm]["free_exact"] += int(exact)
            metrics[arm]["free_contains"] += int(contains)
            metrics[arm]["free_empty"] += int(not generated)
            metrics[arm]["n"] += 1
            item["arms"][arm] = {
                "candidate_scores": candidate_details,
                "ranking": ranking,
                "generated": generated,
                "free_exact_match": exact,
                "free_contains_gold": contains,
                "free_empty": not bool(generated),
                "generation": {
                    "token_count": len(answer_ids) - int(stop_reason == "eos"),
                    "stop_reason": stop_reason,
                    "eos_first_token": bool(stop_reason == "eos" and len(answer_ids) == 1),
                },
                **state_stats(arm_state, state, args.slots, args.memory),
            }
        records.append(item)

    summary = {}
    for arm, values in metrics.items():
        ranks = values["ranks"]
        n = max(1, values["n"])
        summary[arm] = {
            "top1_is_gold": f"{values['top1']}/{values['n']}",
            "mean_gold_rank": (sum(ranks) / len(ranks)) if ranks else None,
            "rank_counts": [ranks.count(r) for r in range(1, 6)],
            "free_generation_exact_match": f"{values['free_exact']}/{values['n']}",
            "free_generation_contains_gold": f"{values['free_contains']}/{values['n']}",
            "free_generation_empty": f"{values['free_empty']}/{values['n']}",
            "n": values["n"],
        }

    base_config = json.loads((base_path / "config.json").read_text(encoding="utf-8"))
    commit = git_output("rev-parse", "HEAD")
    dirty = git_output("status", "--porcelain")
    adapter_sha = sha256_file(adapter_path)
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "single-fact candidate ranking; identifiability, not generation",
        "seed": SEED,
        "samples": args.samples,
        "adapter": str(adapter_path),
        "adapter_sha256": adapter_sha,
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "weight_identity": weight_identity(adapter_path, adapter_sha, base_path),
        "read_policy": "write=False for candidate scoring and free generation",
        "run_manifest": {
            "cli": sys.argv,
            "seed": SEED,
            "samples": args.samples,
            "facts_per_sample": 1,
            "candidates_per_query": 5,
            "chance_top1": 0.2,
            "memory": args.memory,
            "slots": args.slots,
            "slot_rule": "round_robin",
            "key_channel": True,
            "max_gen": args.max_gen,
            "empty_init": args.empty_init,
            "device": str(device),
            "device_name": (
                torch.xpu.get_device_name(0) if device.type == "xpu" else platform.processor()
            ),
            "read_architecture": {
                "read_address": bool(getattr(model, "read_address", False)),
                "hard_read": bool(getattr(model, "hard_read", False)),
            },
            "adapter_checkpoint": {"memory": stored_memory, "slots": stored_slots},
            "base_config": base_config,
            "code_commit": commit if commit else "unknown",
            "code_dirty": None if dirty is None else bool(dirty),
            "probe_sha256": sha256_file(Path(__file__).resolve()),
            "python_executable": sys.executable,
            "platform": platform.platform(),
        },
        "model_load_missing_keys": loaded.missing_keys,
        "model_load_unexpected_keys": loaded.unexpected_keys,
        "arms": summary,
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
