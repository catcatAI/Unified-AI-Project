#!/usr/bin/env python3
"""Oracle-slot diagnostic for RMT value decoding.

This is a diagnostic harness, not a training script. It compares memory arms:
zero memory, full memory, oracle-raw (one slot kept, others zeroed),
oracle-repeat (the kept slot copied into every slot), oracle-scale (one slot
kept, magnitude scaled to match the full state) and random-slot (a
deterministic wrong slot). It deliberately does not claim to implement token
copying: the current RMT state has no token-ID alignment for its fixed
write-memory positions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import subprocess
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
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_output(*args: str) -> str | None:
    """Return git output for this repo, or None when git metadata is unavailable."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def weight_identity(
    adapter_path: Path,
    adapter_sha: str,
    base_path: Path,
    base_weights: dict | None = None,
) -> dict:
    """Separate provenance (files on disk) from the weights actually used.

    The checkpoint is a full snapshot loaded over the base model with
    ``load_state_dict(strict=False)``, so at inference the effective weights
    come from the checkpoint. Base file hashes only record where the
    architecture/tokenizer came from and must never stand in for the weights
    that produced a result.
    """
    block = {
        "effective_weights_source": (
            f"{adapter_path} loaded over {base_path} via load_state_dict(strict=False)"
        ),
        "effective_weights_sha256": "unverified: not independently computed",
        "effective_weights_checkpoint_sha256": adapter_sha,
        "base_files_sha256": {
            "role": "provenance only; these are NOT the weights used at inference",
            "config.json": sha256_file(base_path / "config.json"),
        },
    }
    if base_weights:
        block["base_files_sha256"].update(base_weights)
    return block


def mask_state_to_slot(state: torch.Tensor, slots: int, memory: int, slot_index: int) -> torch.Tensor:
    """Return a copy with only one slot visible; never mutate the source state."""
    if slots < 1 or memory < 1:
        raise ValueError("slots and memory must be positive")
    if not 0 <= slot_index < slots:
        raise IndexError(f"slot_index {slot_index} outside [0, {slots})")
    if state.ndim != 3:
        raise ValueError(f"expected [batch, slots*memory, hidden], got {tuple(state.shape)}")
    if state.shape[1] != slots * memory:
        raise ValueError(
            f"state length {state.shape[1]} != slots*memory ({slots * memory})"
        )
    shaped = state.reshape(state.shape[0], slots, memory, state.shape[-1])
    mask = torch.zeros((1, slots, 1, 1), device=state.device, dtype=state.dtype)
    mask[:, slot_index] = 1
    return (shaped * mask).reshape_as(state)


def repeat_state_to_slots(
    state: torch.Tensor, slots: int, memory: int, slot_index: int
) -> torch.Tensor:
    """Return a copy with the selected slot's content repeated in every slot.

    This keeps the information content but changes the positional distribution
    and signal correlation, so it is a control, not a perfect oracle.
    """
    if not 0 <= slot_index < slots:
        raise IndexError(f"slot_index {slot_index} outside [0, {slots})")
    if state.ndim != 3 or state.shape[1] != slots * memory:
        raise ValueError(f"expected [batch, slots*memory, hidden], got {tuple(state.shape)}")
    shaped = state.reshape(state.shape[0], slots, memory, state.shape[-1])
    selected = shaped[:, slot_index : slot_index + 1]
    return selected.expand(-1, slots, -1, -1).reshape_as(state)


def scale_state_to_slot(
    state: torch.Tensor, slots: int, memory: int, slot_index: int, factor: float
) -> torch.Tensor:
    """Return a copy with only one slot visible, scaled by ``factor``."""
    if factor <= 0:
        raise ValueError("factor must be positive")
    return mask_state_to_slot(state, slots, memory, slot_index) * float(factor)


def choose_wrong_slot(
    seed: int, sample_index: int, fact_index: int, slots: int, gold_slot: int
) -> int | None:
    """Deterministic wrong-slot control; ``None`` when there is no other slot."""
    candidates = [slot for slot in range(slots) if slot != gold_slot]
    if not candidates:
        return None
    rng = random.Random(f"{seed}:{sample_index}:{fact_index}:random_slot")
    return rng.choice(candidates)


def state_stats(state: torch.Tensor, full_state: torch.Tensor, slots: int, memory: int) -> dict:
    """Per-arm slot count and signal magnitude, for magnitude-matched reads."""
    shaped = state.reshape(state.shape[0], slots, memory, state.shape[-1])
    nonzero = int((shaped.abs().sum(dim=(2, 3)) > 0).sum().item())
    norm = float(state.norm().item())
    full_norm = float(full_state.norm().item())
    return {
        "nonzero_slots": nonzero,
        "state_norm": norm,
        "state_norm_ratio_vs_full": (norm / full_norm) if full_norm else None,
    }


def answer_token_logprob(
    logits: torch.Tensor,
    target_ids: torch.Tensor,
    answer_start: int,
    value_token_count: int | None = None,
) -> dict:
    """Teacher-forced value likelihood, with EOS reported separately when known."""
    if logits.ndim != 3 or target_ids.ndim != 2 or target_ids.shape[0] != logits.shape[0]:
        raise ValueError("logits must be [B,T,V] and target_ids [B,T]")
    count = target_ids.shape[1] - answer_start
    if count <= 0 or answer_start >= logits.shape[1]:
        raise ValueError("answer span is empty or outside logits")
    count = min(count, logits.shape[1] - answer_start)
    span_logits = logits[:, answer_start : answer_start + count].float()
    span_targets = target_ids[:, answer_start : answer_start + count]
    log_probs = F.log_softmax(span_logits, dim=-1)
    selected = log_probs.gather(-1, span_targets.unsqueeze(-1)).squeeze(-1)
    result = {
        "tokens": count,
        "mean_logprob": float(selected.mean().item()),
        "mean_nll": float((-selected).mean().item()),
        "all_tokens_argmax": bool((span_logits.argmax(-1) == span_targets).all().item()),
    }
    if value_token_count is not None:
        if value_token_count < 1 or value_token_count >= count:
            raise ValueError("value_token_count must leave exactly one EOS target in the span")
        value_selected = selected[:, :value_token_count]
        eos_selected = selected[:, value_token_count]
        value_logits = span_logits[:, :value_token_count]
        value_targets = span_targets[:, :value_token_count]
        result.update({
            "value_tokens": value_token_count,
            "value_mean_logprob": float(value_selected.mean().item()),
            "value_mean_nll": float((-value_selected).mean().item()),
            "value_all_tokens_argmax": bool((value_logits.argmax(-1) == value_targets).all().item()),
            "eos_logprob": float(eos_selected.mean().item()),
            "eos_argmax": bool((span_logits[:, value_token_count].argmax(-1) == span_targets[:, value_token_count]).all().item()),
        })
    return result


def _normalise(text: str) -> str:
    return text.strip().strip("。！？!? ，,、：:「」『』 ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--facts", type=int, default=4)
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--max-gen", type=int, default=24)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True,
                        help="Must be explicit because the trained adapter may depend on this initialization.")
    parser.add_argument("--device", choices=("xpu", "cpu", "cuda"), default="xpu")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.samples < 1 or args.facts < 1:
        parser.error("--samples and --facts must be >= 1")
    if args.facts > args.slots:
        parser.error("--facts cannot exceed --slots in this single-session diagnostic")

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
        base, memory=args.memory, slots=args.slots, slot_rule="round_robin",
        empty_init=args.empty_init, key_channel=True,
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
    del payload  # release the 2.4 GB CPU checkpoint copy before moving the model
    model.to(device).eval()
    tokenizer = AutoTokenizer.from_pretrained(str(base_path), trust_remote_code=True)
    start_id = tokenizer.convert_tokens_to_ids("<|im_start|>")
    eos_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    if start_id is None or eos_id is None:
        raise RuntimeError("Qwen chat boundary tokens were not found")
    encode = lambda value: tokenizer.encode(value, add_special_tokens=False)

    rng = random.Random(SEED)
    attrs = list(ATTRS)
    arms = ["zero_memory", "full_memory", "oracle_raw", "oracle_repeat", "oracle_scale"]
    if args.slots > 1:
        arms.append("random_slot")
    metrics = {
        arm: {
            "free_contains": 0, "free_exact": 0, "free_empty": 0,
            "teacher_forced_value": [], "teacher_forced_legacy": [],
            "teacher_forced_eos": [], "n": 0,
        }
        for arm in arms
    }
    records = []

    def run_teacher(state, question: str, gold: str, key: torch.Tensor) -> dict:
        prefix = [start_id] + encode(question) + [eos_id]
        answer = encode(gold) + [eos_id]
        full = prefix + answer
        input_ids = torch.tensor([full[:-1]], dtype=torch.long, device=device)
        target_ids = torch.tensor([full[1:]], dtype=torch.long, device=device)
        with torch.inference_mode():
            logits, _ = model(input_ids, state, write=False, fact_key=key)
        # logits at index len(prefix)-1 predict the first answer token.
        # Separate the gold value tokens from the trailing EOS target.
        return answer_token_logprob(
            logits, target_ids, len(prefix) - 1, value_token_count=len(answer) - 1
        )

    def run_generation(state, question: str, key: torch.Tensor) -> dict:
        prefix = [start_id] + encode(question) + [eos_id]
        generated = list(prefix)
        stop_reason = "max_gen"
        with torch.inference_mode():
            for _ in range(args.max_gen):
                ids = torch.tensor([generated], dtype=torch.long, device=device)
                logits, _ = model(ids, state, write=False, fact_key=key)
                nxt = int(logits[0, -1].argmax().item())
                generated.append(nxt)
                if nxt == eos_id:
                    stop_reason = "eos"
                    break
        answer_ids = generated[len(prefix):]
        return {
            "text": tokenizer.decode(answer_ids, skip_special_tokens=True).strip(),
            "token_count": len(answer_ids) - int(stop_reason == "eos"),
            "stop_reason": stop_reason,
            "eos_first_token": bool(stop_reason == "eos" and len(answer_ids) == 1),
        }

    for sample_index in range(args.samples):
        # Reset session-local metadata explicitly; the production class still
        # has shared module metadata, which is tracked separately as a known bug.
        model._write_count = 0
        model.slot_keys.zero_()
        model.slot_lru.zero_()
        state = None
        facts = []
        slot_by_fact = []
        seen_fact_ids = set()
        while len(facts) < args.facts:
            subject = entity(rng)
            relation = rng.choice(attrs)
            fact_id = (subject, relation)
            if fact_id in seen_fact_ids:
                continue
            seen_fact_ids.add(fact_id)
            gold = rng.choice(ATTRS[relation])
            teach = f"記住：{subject}的{relation}是{gold}。"
            key = make_fact_key(teach, base.config.hidden_size)
            if key is None:
                raise RuntimeError(f"fact-key parser rejected teach prompt: {teach}")
            teach_ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]
            with torch.inference_mode():
                _, state = model(
                    torch.tensor([teach_ids[:-1]], dtype=torch.long, device=device),
                    state, fact_key=key,
                )
            slot = int(model.last_written_slot)
            facts.append((subject, relation, gold))
            slot_by_fact.append(slot)

        for fact_index, (subject, relation, gold) in enumerate(facts):
            question = f"{subject}的{relation}是什麼？"
            key = make_fact_key(question, base.config.hidden_size)
            if key is None:
                raise RuntimeError(f"fact-key parser rejected ask prompt: {question}")
            gold_slot = slot_by_fact[fact_index]
            wrong_slot = choose_wrong_slot(SEED, sample_index, fact_index, args.slots, gold_slot)
            states = {
                "zero_memory": torch.zeros_like(state),
                "full_memory": state,
                "oracle_raw": mask_state_to_slot(state, args.slots, args.memory, gold_slot),
                "oracle_repeat": repeat_state_to_slots(state, args.slots, args.memory, gold_slot),
                "oracle_scale": scale_state_to_slot(
                    state, args.slots, args.memory, gold_slot, factor=float(args.slots)
                ),
            }
            if wrong_slot is not None:
                states["random_slot"] = mask_state_to_slot(
                    state, args.slots, args.memory, wrong_slot
                )
            item = {
                "sample": sample_index,
                "fact_index": fact_index,
                "subject": subject,
                "relation": relation,
                "gold": gold,
                "slot": gold_slot,
                "random_slot_kept": wrong_slot,
                "arms": {},
            }
            for arm, arm_state in states.items():
                tf = run_teacher(arm_state, question, gold, key)
                generation = run_generation(arm_state, question, key)
                generated = generation["text"]
                exact = _normalise(generated) == _normalise(gold)
                contains = gold in generated
                metrics[arm]["free_contains"] += int(contains)
                metrics[arm]["free_exact"] += int(exact)
                metrics[arm]["free_empty"] += int(not generated)
                metrics[arm]["teacher_forced_value"].append(tf["value_mean_logprob"])
                metrics[arm]["teacher_forced_legacy"].append(tf["mean_logprob"])
                metrics[arm]["teacher_forced_eos"].append(tf["eos_logprob"])
                metrics[arm]["n"] += 1
                item["arms"][arm] = {
                    "generated": generated,
                    "free_contains_gold": contains,
                    "free_exact_match": exact,
                    "free_empty": not bool(generated),
                    "generation": generation,
                    "teacher_forced": tf,
                    **state_stats(arm_state, state, args.slots, args.memory),
                }
            records.append(item)

    summary = {}
    for arm, values in metrics.items():
        value_scores = values["teacher_forced_value"]
        legacy_scores = values["teacher_forced_legacy"]
        eos_scores = values["teacher_forced_eos"]
        n = max(1, values["n"])
        summary[arm] = {
            "free_generation_contains_gold": f"{values['free_contains']}/{values['n']}",
            "free_generation_exact_match": f"{values['free_exact']}/{values['n']}",
            "free_generation_empty": f"{values['free_empty']}/{values['n']}",
            "teacher_forced_value_mean_logprob": sum(value_scores) / max(1, len(value_scores)),
            "teacher_forced_eos_mean_logprob": sum(eos_scores) / max(1, len(eos_scores)),
            "teacher_forced_legacy_value_plus_eos_mean_logprob": sum(legacy_scores) / max(1, len(legacy_scores)),
            "n": values["n"],
        }

    if device.type == "xpu" and torch.xpu.is_available():
        device_name = torch.xpu.get_device_name(0)
    elif device.type == "cuda" and torch.cuda.is_available():
        device_name = torch.cuda.get_device_name(0)
    else:
        device_name = platform.processor() or "cpu"
    base_config = json.loads((base_path / "config.json").read_text(encoding="utf-8"))
    commit = git_output("rev-parse", "HEAD")
    dirty = git_output("status", "--porcelain")
    adapter_sha = sha256_file(adapter_path)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "oracle slot diagnostic; not a copy-head test",
        "seed": SEED,
        "samples": args.samples,
        "facts_per_sample": args.facts,
        "adapter": str(adapter_path),
        "adapter_sha256": adapter_sha,
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "weight_identity": weight_identity(
            adapter_path,
            adapter_sha,
            base_path,
            {p.name: sha256_file(p) for p in sorted(base_path.glob("*.safetensors"))},
        ),
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "device": str(device),
        "empty_init": args.empty_init,
        "read_policy": "write=False for teacher-forced and free-generation queries",
        "xpu_available": bool(hasattr(torch, "xpu") and torch.xpu.is_available()),
        "run_manifest": {
            "cli": sys.argv,
            "seed": SEED,
            "samples": args.samples,
            "facts_per_sample": args.facts,
            "queries": args.samples * args.facts,
            "memory": args.memory,
            "slots": args.slots,
            "slot_rule": "round_robin",
            "key_channel": True,
            "max_gen": args.max_gen,
            "empty_init": args.empty_init,
            "device": str(device),
            "device_name": device_name,
            "oracle_arms": {
                "oracle_raw": "keep gold slot, zero the rest",
                "oracle_repeat": "copy gold slot into every slot",
                "oracle_scale": {
                    "factor": float(args.slots),
                    "note": "single slot scaled to match the full state magnitude",
                },
                "random_slot": "deterministic wrong slot, never the gold slot",
            },
            "read_architecture": {
                "read_address": bool(getattr(model, "read_address", False)),
                "hard_read": bool(getattr(model, "hard_read", False)),
                "slot_rule": "round_robin",
                "key_channel": True,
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
        "copy_alignment": {
            "implemented": False,
            "reason": "RMT stores fixed-length projected hidden states, not source token IDs or per-position token alignment.",
        },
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
