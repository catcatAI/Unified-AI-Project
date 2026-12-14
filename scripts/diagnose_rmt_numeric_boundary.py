#!/usr/bin/env python3
"""Read-only numeric and behavioural boundary checks for the RMT EOS result.

Five checks on one fixed sample, no training and no model change:

1. repeat the same read on XPU twice -> how large is the floating-point spread?
2. run the same read on CPU -> does the EOS preference depend on the hardware path?
3. logit lens over all layers at the answer position -> where does EOS start winning?
4. permute the state's slot order (same content, different position) -> positional bias?
5. full-logit decomposition, zero vs full state -> is EOS specifically up, or is
   everything else down?

The last-layer reconstruction is checked against the model's own forward logits
before any lens number is trusted.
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
from diagnose_rmt_eos import first_step_distribution  # noqa: E402
from probe_rmt_oracle_decode import git_output, sha256_file  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--base", default=str(REPO / "data/models/qwen3-0.6b"))
    parser.add_argument("--memory", type=int, default=32)
    parser.add_argument("--slots", type=int, default=4)
    parser.add_argument("--empty-init", choices=("zeros", "mem"), required=True)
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
    if not (hasattr(torch, "xpu") and torch.xpu.is_available()):
        parser.error("these checks require XPU")

    xpu = torch.device("xpu")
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
    model.to(xpu).eval()
    tokenizer = AutoTokenizer.from_pretrained(str(base_path), trust_remote_code=True)
    start_id = tokenizer.convert_tokens_to_ids("<|im_start|>")
    eos_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    encode = lambda value: tokenizer.encode(value, add_special_tokens=False)

    rng = random.Random(SEED)
    subject = entity(rng)
    relation = rng.choice(list(ATTRS))
    gold = rng.choice(ATTRS[relation])
    teach = f"記住：{subject}的{relation}是{gold}。"
    teach_key = make_fact_key(teach, base.config.hidden_size)
    question = f"{subject}的{relation}是什麼？"
    ask_key = make_fact_key(question, base.config.hidden_size)
    prefix = [start_id] + encode(question) + [eos_id]
    teach_ids = [start_id] + encode(teach) + [eos_id] + encode("記住囉！") + [eos_id]

    model._write_count = 0
    model.slot_keys.zero_()
    model.slot_lru.zero_()
    with torch.inference_mode():
        _, state = model(
            torch.tensor([teach_ids[:-1]], dtype=torch.long, device=xpu),
            None,
            fact_key=teach_key,
        )
    zero_state = torch.zeros_like(state)

    def read(state_tensor, device=xpu):
        ids = torch.tensor([prefix], dtype=torch.long, device=device)
        st = state_tensor.to(device)
        with torch.inference_mode():
            logits, _ = model(ids, st, write=False, fact_key=ask_key)
        return logits[0, -1].float()

    # 1. repeat on XPU
    first = read(state)
    second = read(state)
    repeat_diff = (first - second).abs()
    repeat_check = {
        "max_abs_diff": float(repeat_diff.max().item()),
        "mean_abs_diff": float(repeat_diff.mean().item()),
        "eos_logit_first": float(first[eos_id].item()),
        "eos_logit_second": float(second[eos_id].item()),
        "argmax_same": int(first.argmax()) == int(second.argmax()),
    }

    # 2. CPU vs XPU (same checkpoint, input, fp32)
    model.to("cpu")
    cpu_logits = read(state, device=torch.device("cpu"))
    model.to(xpu)
    xpu_logits = read(state)
    hw_diff = (cpu_logits.cpu() - xpu_logits.cpu()).abs()
    hardware_check = {
        "max_abs_diff": float(hw_diff.max().item()),
        "mean_abs_diff": float(hw_diff.mean().item()),
        "xpu_eos_prob": float(torch.softmax(xpu_logits, -1)[eos_id].item()),
        "cpu_eos_prob": float(torch.softmax(cpu_logits, -1)[eos_id].item()),
        "xpu_argmax": tokenizer.decode([int(xpu_logits.argmax())], skip_special_tokens=False),
        "cpu_argmax": tokenizer.decode([int(cpu_logits.argmax())], skip_special_tokens=False),
    }

    # 3. logit lens at the answer position, zero vs full
    def layer_lens(state_tensor):
        ids = torch.tensor([prefix], dtype=torch.long, device=xpu)
        emb = model.base.get_input_embeddings()(ids)
        if model.key_channel and ask_key is not None:
            emb = emb.clone()
            emb[:, 0] = emb[:, 0] + ask_key.reshape(-1).to(emb.device, emb.dtype)
        b, n = ids.shape
        read_len = args.slots * args.memory
        with torch.inference_mode():
            gate = torch.sigmoid(model.mem_gate(emb[:, 0, :])).unsqueeze(-1)
            read_mem = gate * state_tensor.reshape(b, read_len, -1)
            write_mem = model.mem.unsqueeze(0).expand(b, -1, -1)
            inputs = torch.cat([read_mem, emb, write_mem], dim=1)
            out = model.base(inputs_embeds=inputs, output_hidden_states=True, use_cache=False)
            rows = []
            for layer_index, hs in enumerate(out.hidden_states):
                last = hs[:, read_len + n - 1, :]
                logits = model.base.lm_head(last)[0].float()
                rows.append(
                    {
                        "layer": layer_index,
                        "eos_logit": float(logits[eos_id].item()),
                        "argmax": tokenizer.decode(
                            [int(logits.argmax())], skip_special_tokens=False
                        ),
                        "argmax_logit": float(logits.max().item()),
                        "eos_rank": int((logits > logits[eos_id]).sum().item()) + 1,
                    }
                )
            final_logits = model.base.lm_head(out.hidden_states[-1][:, read_len : read_len + n, :])
        return rows, final_logits[0, -1].float()

    lens_full, final_full = layer_lens(state)
    lens_zero, final_zero = layer_lens(zero_state)
    with torch.inference_mode():
        reference_logits = read(state)
    lens_check = {
        "reconstruction_matches_forward": bool(
            torch.allclose(final_full, reference_logits, atol=1e-3, rtol=1e-3)
        ),
        "max_abs_diff": float((final_full - reference_logits).abs().max().item()),
    }

    # 4. same content, different slot position (cyclic roll of the slot order)
    position_rows = []
    shaped = state.reshape(1, args.slots, args.memory, -1)
    for shift in range(args.slots):
        rolled = torch.roll(shaped, shifts=shift, dims=1).reshape_as(state)
        logits = read(rolled)
        probs = torch.softmax(logits, -1)
        position_rows.append(
            {
                "shift": shift,
                "eos_prob": float(probs[eos_id].item()),
                "argmax": tokenizer.decode([int(logits.argmax())], skip_special_tokens=False),
            }
        )

    # 5. full-logit decomposition, zero vs full
    zero_logits = read(zero_state)
    delta = (xpu_logits - zero_logits).cpu()
    eos_delta = float(delta[eos_id].item())
    eos_percentile = float((delta < delta[eos_id]).float().mean().item() * 100.0)
    top_up = torch.topk(delta, 5)
    top_down = torch.topk(-delta, 5)
    decomposition = {
        "eos_logit_zero": float(zero_logits[eos_id].item()),
        "eos_logit_full": float(xpu_logits[eos_id].item()),
        "eos_delta": eos_delta,
        "eos_delta_percentile": eos_percentile,
        "delta_mean": float(delta.mean().item()),
        "delta_median": float(delta.median().item()),
        "delta_positive_count": int((delta > 0).sum().item()),
        "delta_negative_count": int((delta < 0).sum().item()),
        "vocab": int(delta.numel()),
        "top_increased": [
            {"token": tokenizer.decode([int(i)], skip_special_tokens=False), "delta": float(v)}
            for v, i in zip(top_up.values.tolist(), top_up.indices.tolist())
        ],
        "top_decreased": [
            {"token": tokenizer.decode([int(i)], skip_special_tokens=False), "delta": float(-v)}
            for v, i in zip(top_down.values.tolist(), top_down.indices.tolist())
        ],
        "zero_top10": first_step_distribution(zero_logits, tokenizer, eos_id)["top_k"],
        "full_top10": first_step_distribution(xpu_logits, tokenizer, eos_id)["top_k"],
    }

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": "read-only numeric and behavioural boundary checks before P5-E",
        "adapter": str(adapter_path),
        "adapter_sha256": sha256_file(adapter_path),
        "base_path": str(base_path),
        "base_config_sha256": sha256_file(base_path / "config.json"),
        "sample": {"subject": subject, "relation": relation, "gold": gold, "slot": 0},
        "repeat_xpu": repeat_check,
        "cpu_vs_xpu": hardware_check,
        "logit_lens": {
            "check": lens_check,
            "full": lens_full,
            "zero": lens_zero,
        },
        "slot_position": position_rows,
        "logit_decomposition": decomposition,
        "run_manifest": {
            "cli": sys.argv,
            "memory": args.memory,
            "slots": args.slots,
            "empty_init": args.empty_init,
            "torch": str(torch.__version__),
            "device_name": torch.xpu.get_device_name(0),
            "platform": platform.platform(),
            "code_commit": git_output("rev-parse", "HEAD") or "unknown",
            "code_dirty": bool(git_output("status", "--porcelain")),
            "script_sha256": sha256_file(Path(__file__).resolve()),
        },
        "model_load_missing_keys": loaded.missing_keys,
        "model_load_unexpected_keys": loaded.unexpected_keys,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print("repeat_xpu:", json.dumps(repeat_check, ensure_ascii=False))
    print("cpu_vs_xpu:", json.dumps(hardware_check, ensure_ascii=False))
    print("lens_check:", json.dumps(lens_check, ensure_ascii=False))
    print("slot_position:", json.dumps(position_rows, ensure_ascii=False))
    print(
        "decomposition: eos_delta=%.2f percentile=%.1f mean=%.2f median=%.2f pos=%d neg=%d"
        % (
            decomposition["eos_delta"],
            decomposition["eos_delta_percentile"],
            decomposition["delta_mean"],
            decomposition["delta_median"],
            decomposition["delta_positive_count"],
            decomposition["delta_negative_count"],
        )
    )
    print(f"saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
