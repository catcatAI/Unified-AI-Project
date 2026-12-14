#!/usr/bin/env python3
"""P4-C: is the EOS preference content-dependent or a readout degeneracy?

Same checkpoint, sample, ask prefix and fact key throughout. Only the state
written before the read changes:

- fact_x1 / x0.5 / x0.25 / x0.1: the correct fact state, scaled at read time
  (dose-response; scaling is a read-input manipulation, not a model change)
- wrong_fact_x1: a different fact was taught (different subject), same slot rule
- neutral_key_x1: a neutral sentence was taught while passing the ask key at
  write time (isolates write-block content from the key channel)
- zero: no memory

Read-only: nothing is written back into the model or the checkpoint.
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
from diagnose_rmt_state_semantics import ACK, build_teach_ids  # noqa: E402
from probe_rmt_oracle_decode import git_output, sha256_file  # noqa: E402
from probe_rmt_single_fact import value_logprob  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402

SCALES = (1.0, 0.5, 0.25, 0.1)
NEUTRAL_TEXT = "今天天氣很好。"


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

    rng = random.Random(SEED)
    attrs = list(ATTRS)
    records = []
    for sample_index in range(args.samples):
        subject = entity(rng)
        relation = rng.choice(attrs)
        gold = rng.choice(ATTRS[relation])
        other_subject = entity(rng)
        other_relation = rng.choice(attrs)
        other_gold = rng.choice(ATTRS[other_relation])

        teach = f"記住：{subject}的{relation}是{gold}。"
        teach_key = make_fact_key(teach, base.config.hidden_size)
        question = f"{subject}的{relation}是什麼？"
        ask_key = make_fact_key(question, base.config.hidden_size)
        if teach_key is None or ask_key is None:
            raise RuntimeError("fact-key parser rejected a generated prompt")
        prefix = [start_id] + encode(question) + [eos_id]

        wrong_teach = f"記住：{other_subject}的{other_relation}是{other_gold}。"
        writes = {
            "fact": (teach, teach_key),
            "wrong_fact": (wrong_teach, make_fact_key(wrong_teach, base.config.hidden_size)),
            "neutral_key": (NEUTRAL_TEXT, ask_key),
        }

        item = {
            "sample": sample_index,
            "subject": subject,
            "relation": relation,
            "gold": gold,
            "other_fact": {
                "subject": other_subject,
                "relation": other_relation,
                "gold": other_gold,
            },
            "reads": {},
        }
        states = {}
        for write_name, (text, key) in writes.items():
            model._write_count = 0
            model.slot_keys.zero_()
            model.slot_lru.zero_()
            state = None
            teach_ids = build_teach_ids(start_id, eos_id, encode, text, ACK, True)
            with torch.inference_mode():
                _, state = model(
                    torch.tensor([teach_ids], dtype=torch.long, device=device),
                    state,
                    fact_key=key,
                )
            states[write_name] = state

        read_conditions = {}
        for scale in SCALES:
            read_conditions[f"fact_x{scale:g}"] = states["fact"] * scale
        read_conditions["wrong_fact_x1"] = states["wrong_fact"]
        read_conditions["neutral_key_x1"] = states["neutral_key"]
        read_conditions["zero"] = torch.zeros_like(states["fact"])

        for name, read_state in read_conditions.items():
            input_ids = torch.tensor([prefix], dtype=torch.long, device=device)
            with torch.inference_mode():
                logits, _ = model(input_ids, read_state, write=False, fact_key=ask_key)
            first_step = first_step_distribution(logits[0, -1], tokenizer, eos_id)

            gold_ids = encode(gold)
            full_ids = prefix + gold_ids
            with torch.inference_mode():
                gold_logits, _ = model(
                    torch.tensor([full_ids[:-1]], dtype=torch.long, device=device),
                    read_state,
                    write=False,
                    fact_key=ask_key,
                )
            gold_scored = value_logprob(
                gold_logits,
                torch.tensor([full_ids[1:]], dtype=torch.long, device=device),
                len(prefix) - 1,
                len(gold_ids),
            )
            stats = state_statistics(read_state, args.slots, args.memory)
            item["reads"][name] = {
                "state_norm": float(read_state.norm().item()),
                "state_absmax": stats["absmax"],
                "first_step": first_step,
                "gold_in_top10": (
                    any(
                        entry["text"] and entry["text"] in gold
                        for entry in first_step.get("top_k", [])
                    )
                    if "top_k" in first_step
                    else None
                ),
                "gold_value_logprob": gold_scored,
            }
        records.append(item)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "P4-C state-content and magnitude isolation for the EOS preference",
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "scales": list(SCALES),
        "neutral_text": NEUTRAL_TEXT,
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
            "determinism_note": "XPU repeats are not bitwise identical (~1e-6); no repeat claim is made.",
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
        print(f"sample {item['sample']} gold={item['gold']}")
        for name, data in item["reads"].items():
            fs = data["first_step"]
            if "argmax" not in fs:
                print(f"  {name:15s} NON-FINITE LOGITS")
                continue
            print(
                f"  {name:15s} norm={data['state_norm']:8.1f} eos_p={fs['eos_prob']:.3f}"
                f" eos_rank={fs['eos_rank']:3d} H={fs['entropy']:.2f}"
                f" argmax={fs['argmax']['text']!r:10s} gold_top10={data['gold_in_top10']}"
                f" gold_lp={data['gold_value_logprob']['mean_logprob']:.2f}"
            )
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
