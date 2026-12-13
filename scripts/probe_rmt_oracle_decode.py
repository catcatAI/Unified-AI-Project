#!/usr/bin/env python3
"""Oracle-slot diagnostic for RMT value decoding.

This is a diagnostic harness, not a training script. It compares zero-memory,
full-memory, and oracle-selected single-slot reads. It deliberately does not
claim to implement token copying: the current RMT state has no token-ID
alignment for its fixed write-memory positions.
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
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


def answer_token_logprob(logits: torch.Tensor, target_ids: torch.Tensor, answer_start: int) -> dict:
    """Teacher-forced answer-token likelihood; logits predict the next token."""
    if logits.ndim != 3 or target_ids.ndim != 2 or target_ids.shape[0] != logits.shape[0]:
        raise ValueError("logits must be [B,T,V] and target_ids [B,T]")
    count = target_ids.shape[1] - answer_start
    if count <= 0 or answer_start >= logits.shape[1]:
        raise ValueError("answer span is empty or outside logits")
    count = min(count, logits.shape[1] - answer_start)
    log_probs = F.log_softmax(logits[:, answer_start : answer_start + count].float(), dim=-1)
    selected = log_probs.gather(-1, target_ids[:, answer_start : answer_start + count].unsqueeze(-1))
    return {
        "tokens": count,
        "mean_logprob": float(selected.mean().item()),
        "mean_nll": float((-selected).mean().item()),
        "all_tokens_argmax": bool(
            (logits[:, answer_start : answer_start + count].argmax(-1)
             == target_ids[:, answer_start : answer_start + count]).all().item()
        ),
    }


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
    arms = ("zero_memory", "full_memory", "oracle_slot")
    metrics = {
        arm: {"free_contains": 0, "teacher_forced": [], "n": 0}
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
        return answer_token_logprob(logits, target_ids, len(prefix) - 1)

    def run_generation(state, question: str, key: torch.Tensor) -> str:
        prefix = [start_id] + encode(question) + [eos_id]
        generated = list(prefix)
        with torch.inference_mode():
            for _ in range(args.max_gen):
                ids = torch.tensor([generated], dtype=torch.long, device=device)
                logits, _ = model(ids, state, write=False, fact_key=key)
                nxt = int(logits[0, -1].argmax().item())
                generated.append(nxt)
                if nxt == eos_id:
                    break
        return tokenizer.decode(generated[len(prefix):], skip_special_tokens=True).strip()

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
            oracle_state = mask_state_to_slot(state, args.slots, args.memory, slot_by_fact[fact_index])
            states = {
                "zero_memory": torch.zeros_like(state),
                "full_memory": state,
                "oracle_slot": oracle_state,
            }
            item = {
                "sample": sample_index,
                "fact_index": fact_index,
                "subject": subject,
                "relation": relation,
                "gold": gold,
                "slot": slot_by_fact[fact_index],
                "arms": {},
            }
            for arm, arm_state in states.items():
                tf = run_teacher(arm_state, question, gold, key)
                generated = run_generation(arm_state, question, key)
                exact = _normalise(generated) == _normalise(gold)
                contains = gold in generated
                metrics[arm]["free_contains"] += int(contains)
                metrics[arm]["teacher_forced"].append(tf["mean_logprob"])
                metrics[arm]["n"] += 1
                item["arms"][arm] = {
                    "generated": generated,
                    "free_contains_gold": contains,
                    "teacher_forced": tf,
                }
            records.append(item)

    summary = {}
    for arm, values in metrics.items():
        scores = values["teacher_forced"]
        summary[arm] = {
            "free_generation_contains_gold": f"{values['free_contains']}/{values['n']}",
            "teacher_forced_mean_logprob": sum(scores) / max(1, len(scores)),
            "n": values["n"],
        }

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "oracle slot diagnostic; not a copy-head test",
        "seed": SEED,
        "samples": args.samples,
        "facts_per_sample": args.facts,
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "base_weights_sha256": {
            p.name: sha256_file(p) for p in sorted(base_path.glob("*.safetensors"))
        },
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "device": str(device),
        "empty_init": args.empty_init,
        "read_policy": "write=False for teacher-forced and free-generation queries",
        "xpu_available": bool(hasattr(torch, "xpu") and torch.xpu.is_available()),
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
