#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Does an explicit identity/version store outside the model fix corrections?

The contract (FACT_IDENTITY_VERSION_CONTRACT_2026-12-13): identity is
``(subject, relation)`` supplied by the runtime, versions live in a store, and
the model only reads. This probe tests the core claim without changing the
adapter:

  raw       teach v1, then correct to v2 (BOTH written to slots)  -- today
  resolved  the store keeps both versions; only the CURRENT one is written

For each of 4 facts per sample (so it is the multi-fact setting, not just R1),
the quiz asks every fact's current value. A hit means the current value is in
the answer; a leak means the superseded value is there without the current one.

This is a systems prototype, not a capability claim: the store is a dict and
the identity is known to the probe (in production the runtime parses it).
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
PROBE_SEED = 20261213


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
sys.path.insert(0, str(REPO / "scripts"))

from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402


class VersionedStore:
    """The contract in miniature: fact_id -> versions; current = latest."""

    def __init__(self) -> None:
        self.facts: dict = {}

    def put(self, fact_id: str, value: str) -> int:
        versions = self.facts.setdefault(fact_id, [])
        versions.append({"version": len(versions) + 1, "value": value})
        return versions[-1]["version"]

    def current(self, fact_id: str) -> str:
        return self.facts[fact_id][-1]["value"]

    def previous(self, fact_id: str) -> str | None:
        versions = self.facts[fact_id]
        return versions[-2]["value"] if len(versions) > 1 else None


def classify(answer: str, old: str, new: str) -> str:
    if new in answer:
        return "new"
    if old in answer:
        return "old"
    return "neither"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adapter", required=True, help="Exact adapter checkpoint used for this run")
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--facts", type=int, default=4)
    p.add_argument("--max-gen", type=int, default=40)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--out", required=True, help="New output JSON path; existing files are never overwritten")
    args = p.parse_args()

    adapter_path = Path(args.adapter).expanduser().resolve()
    base_path = Path(args.base).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    if not adapter_path.is_file():
        p.error(f"adapter file does not exist: {adapter_path}")
    if not (base_path / "config.json").is_file():
        p.error(f"base model config does not exist: {base_path / 'config.json'}")
    if out.exists():
        p.error(f"refusing to overwrite existing result: {out}")

    base = AutoModelForCausalLM.from_pretrained(
        str(base_path), dtype=torch.float32, trust_remote_code=True
    )
    peft = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(adapter_path, map_location="cpu", weights_only=False)
    rmt = GatedQwenRMT(
        peft,
        int(payload.get("memory", 32)),
        slots=4,
        empty_init="mem",
        slot_rule="round_robin",
    )
    rmt.load_state_dict(payload["state_dict"], strict=False)
    rmt = rmt.to(torch.device(args.device))
    rmt.eval()

    tok = AutoTokenizer.from_pretrained(str(base_path), trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)  # noqa: E731
    start, eos = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(PROBE_SEED)
    attrs = list(ATTRS)

    def write(state, text: str):
        t = [start] + enc(text) + [eos] + enc("記住囉！") + [eos]
        with torch.no_grad():
            _, state = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        return state

    def ask(state, question: str) -> str:
        ids = [start] + enc(question) + [eos]
        g = list(ids)
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    tally = {
        arm: {"new": 0, "old": 0, "neither": 0, "out_of_set": 0, "n": 0}
        for arm in ("raw", "resolved")
    }
    history_hits = 0
    history_n = 0

    for _ in range(args.samples):
        facts = []
        for _ in range(args.facts):
            who, attr = entity(rng), rng.choice(attrs)
            v1 = rng.choice(ATTRS[attr])
            v2 = rng.choice([x for x in ATTRS[attr] if x != v1])
            facts.append((who, attr, v1, v2))

        store = VersionedStore()
        for who, attr, v1, v2 in facts:
            store.put(f"{who}|{attr}", v1)
            store.put(f"{who}|{attr}", v2)

        raw_state = None
        resolved_state = None
        for who, attr, v1, v2 in facts:
            raw_state = write(raw_state, f"記住：{who}的{attr}是{v1}。")
            raw_state = write(raw_state, f"更正：{who}的{attr}其實是{v2}。")
            resolved_state = write(
                resolved_state, f"記住：{who}的{attr}是{store.current(f'{who}|{attr}')}。"
            )

        for who, attr, v1, v2 in facts:
            q = f"{who}的{attr}是什麼？"
            for arm, state in (("raw", raw_state), ("resolved", resolved_state)):
                got = ask(state, q)
                kind = classify(got, v1, v2)
                tally[arm][kind] += 1
                tally[arm]["out_of_set"] += int(got.strip() not in ATTRS[attr])
                tally[arm]["n"] += 1
            prev = store.previous(f"{who}|{attr}")
            if prev is not None:
                got = ask(resolved_state, f"之前{who}的{attr}是什麼？")
                history_hits += int(prev in got)
                history_n += 1

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": args.samples,
        "facts_per_sample": args.facts,
        "adapter": str(adapter_path),
        "reproducibility": {
            "seed": PROBE_SEED,
            "argv": sys.argv,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "torch": str(torch.__version__),
            "device": args.device,
            "xpu_available": bool(hasattr(torch, "xpu") and torch.xpu.is_available()),
            "adapter_sha256": sha256_file(adapter_path),
            "base_path": str(base_path),
            "base_config_sha256": sha256_file(base_path / "config.json"),
            "base_weights_sha256": {
                path.name: sha256_file(path)
                for path in sorted(base_path.glob("*.safetensors"))
                if path.is_file()
            },
        },
        "arms": {
            arm: {
                "current_value_hit": f"{v['new']}/{v['n']}",
                "superseded_value_leak": f"{v['old']}/{v['n']}",
                "neither": f"{v['neither']}/{v['n']}",
                "out_of_set": f"{v['out_of_set']}/{v['n']}",
            }
            for arm, v in tally.items()
        },
        "history_query_hit": f"{history_hits}/{history_n}",
        "note": "store resolves identity/version; the model only reads the current value",
        "core_score_changed": False,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation closes the race between the preflight check and write.
    with out.open("x", encoding="utf-8") as handle:
        handle.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
