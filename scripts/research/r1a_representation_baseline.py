#!/usr/bin/env python3
"""R1-A: measurement-pipeline positive control and text/schema baseline.

This harness is deliberately standalone: it does not import or modify the RMT
runtime, the stateful decoder or any protected working-tree file. It runs the
local Qwen3-0.6B base model on CPU and compares five prompt-conditioned arms at
two state-block token budgets.

Preregistration:
  docs/06-project-management/MODEL-SHELL-R1A-PREREG-2026-12-16.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = REPO_ROOT / "data" / "models" / "qwen3-0.6b"
DEFAULT_OUT = REPO_ROOT / "data" / "intelligence_reports" / "r1a"
SEED = 20261216
INSTRUCTION = "只根據下列事實回答，不要使用其他知識。"
ANSWER_PREFIX = "答案："

RELATIONS: Dict[str, List[str]] = {
    "最喜歡的顏色": ["紅色", "藍色", "綠色", "黃色", "紫色"],
    "出生的城市": ["巴黎", "東京", "倫敦", "柏林", "羅馬"],
    "最喜歡的水果": ["蘋果", "香蕉", "橘子", "葡萄", "芒果"],
    "工作": ["醫生", "老師", "廚師", "工程師", "護士"],
}

NAMES = [
    "Kivaze", "Muzuza", "Suzute", "Kezuze", "Kilure", "Moruvu", "Rutani", "Vuzeni",
    "Kezuvi", "Morise", "Simumo", "Lalora", "Tebilo", "Sumumi", "Tokivi", "Nerena",
    "Runele", "Bolimu", "Luzulu", "Kukalu", "Viniba", "Votabu", "Tenena", "Vokisa",
    "Kekeme", "Vaboma", "Tilile", "Kiruni", "Tomamo", "Biseki", "Tariki", "Vivime",
    "Zorblax", "Ondrast", "Quuxville", "Vantrix", "Plomora", "Nexutia", "Drimeka", "Solkava",
    "Yurimbo", "Tazkira", "Welovu", "Ormibex", "Cavushi", "Pelmora", "Jadrix", "Funebo",
    "Lomivet", "Harniqu", "Sapuzo", "Tivorel", "Ganuxa", "Mirevok", "Belsuqi", "Quorval",
    "Vindral", "Ostrique", "Pelmazu", "Narivoq",
]

ARMS = ["T-full", "T-summary", "S-schema", "T-zero", "T-irrelevant"]
BUDGETS = [64, 128]

MANIFEST_KEYS = [
    "run_id", "sample_id", "seed", "arm", "budget", "target_fact", "distractor_facts",
    "fact_key", "candidate_list", "candidate_order_seed", "gold_index", "prompt",
    "prompt_sha256", "prompt_token_count", "state_block_token_count", "state_bytes",
    "model_identity", "tokenizer_identity", "scoring_method", "candidates",
    "gold_rank", "top1", "margin", "mrr", "eos_diagnostics", "free_generation",
    "timestamp",
]


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested without a model)
# ---------------------------------------------------------------------------

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def mean_logprob(token_logprobs: Sequence[float]) -> float:
    """Length-normalised candidate score; the EOS is never in this list."""
    if not token_logprobs:
        raise ValueError("candidate has no value tokens")
    return float(sum(token_logprobs) / len(token_logprobs))


def rank_scores(scores: Dict[str, float]) -> Dict[str, int]:
    """Competition rank (1 = best); ties share the best rank."""
    ordered = sorted(scores.values(), reverse=True)
    ranks: Dict[str, int] = {}
    for name, score in scores.items():
        ranks[name] = 1 + sum(1 for other in ordered if other > score)
    return ranks


def mrr_from_rank(rank: int) -> float:
    return 1.0 / rank if rank > 0 else 0.0


def split_continuation(prompt_ids: Sequence[int], full_ids: Sequence[int]) -> Optional[List[int]]:
    """Return the continuation ids only when the full sequence extends the prompt."""
    if len(full_ids) <= len(prompt_ids):
        return None
    if list(full_ids[: len(prompt_ids)]) != list(prompt_ids):
        return None
    return list(full_ids[len(prompt_ids):])


def candidate_continuation(tokenizer: Any, prompt: str, candidate: str) -> Tuple[Optional[List[int]], Optional[str]]:
    """Find a candidate surface whose tokenisation cleanly extends the prompt."""
    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    for surface in (candidate, " " + candidate, candidate + "。"):
        full_ids = tokenizer(prompt + surface, add_special_tokens=False)["input_ids"]
        continuation = split_continuation(prompt_ids, full_ids)
        if continuation:
            return continuation, surface
    return None, None


def full_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    return "事實：\n" + "\n".join(f"- {s} 的{r}是 {v}。" for s, r, v in facts)


def summary_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    return "摘要：" + "；".join(f"{s}/{r}={v}" for s, r, v in facts) + "。"


def schema_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    payload = [{"s": s, "r": r, "v": v} for s, r, v in facts]
    return "狀態：" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def build_state_block(arm: str, target: Tuple[str, str, str],
                      distractors: Sequence[Tuple[str, str, str]],
                      irrelevant: Sequence[Tuple[str, str, str]]) -> str:
    facts = [target, *distractors]
    if arm == "T-full":
        return full_block(facts)
    if arm == "T-summary":
        return summary_block(facts)
    if arm == "S-schema":
        return schema_block(facts)
    if arm == "T-zero":
        return "事實：無。"
    if arm == "T-irrelevant":
        return full_block(irrelevant)
    raise ValueError(f"unknown arm {arm!r}")


def extract_facts(arm: str, block: str) -> List[Tuple[str, str, str]]:
    """Reconstruct (subject, relation, value) from a representation block."""
    if arm == "T-zero":
        return []
    if arm == "T-irrelevant":
        prefix = "事實：\n"
        lines = block[len(prefix):].split("\n")
        out = []
        for line in lines:
            line = line[2:].rstrip("。")
            subject, rest = line.split(" 的", 1)
            relation, value = rest.split("是 ", 1)
            out.append((subject, relation, value))
        return out
    if arm == "T-full":
        prefix = "事實：\n"
        lines = block[len(prefix):].split("\n")
        out = []
        for line in lines:
            line = line[2:].rstrip("。")
            subject, rest = line.split(" 的", 1)
            relation, value = rest.split("是 ", 1)
            out.append((subject, relation, value))
        return out
    if arm == "T-summary":
        body = block[len("摘要："):].rstrip("。")
        out = []
        for part in body.split("；"):
            subject, rest = part.split("/", 1)
            relation, value = rest.split("=", 1)
            out.append((subject, relation, value))
        return out
    if arm == "S-schema":
        payload = json.loads(block[len("狀態："):])
        return [(item["s"], item["r"], item["v"]) for item in payload]
    raise ValueError(f"unknown arm {arm!r}")


def build_prompt(state_block: str, question: str) -> str:
    return f"{INSTRUCTION}\n{state_block}\n問題：{question}\n{ANSWER_PREFIX}"


def build_sample(sample_id: int) -> Dict[str, Any]:
    """Deterministic, sample-unique fact set."""
    master = random.Random(SEED)
    name_order = master.sample(NAMES, len(NAMES))
    base = (sample_id * 3) % (len(name_order) - 6)
    subjects = name_order[base: base + 3]

    rng = random.Random(SEED + sample_id * 7919)
    target_relation = rng.choice(list(RELATIONS))
    gold = rng.choice(RELATIONS[target_relation])
    target = (subjects[0], target_relation, gold)

    other_relations = [r for r in RELATIONS if r != target_relation]
    rng.shuffle(other_relations)
    distractors = []
    for index in range(2):
        relation = other_relations[index]
        value = rng.choice(RELATIONS[relation])
        distractors.append((subjects[index + 1], relation, value))

    irrelevant_subjects = name_order[base + 3: base + 6]
    irrelevant = []
    for index in range(3):
        relation = other_relations[(index + 1) % len(other_relations)]
        value = RELATIONS[relation][(sample_id + index) % 5]
        irrelevant.append((irrelevant_subjects[index], relation, value))

    candidates = list(RELATIONS[target_relation])
    order_seed = SEED + 1000 + sample_id
    random.Random(order_seed).shuffle(candidates)
    gold_index = candidates.index(gold)

    return {
        "sample_id": sample_id,
        "seed": SEED,
        "target": target,
        "distractors": distractors,
        "irrelevant": irrelevant,
        "candidates": candidates,
        "candidate_order_seed": order_seed,
        "gold_index": gold_index,
        "fact_key": f"{target[0]}|{target[1]}",
        "question": f"{target[0]} 的{target[1]}是什麼？",
    }


def summarise_records(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    grouped: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    for record in records:
        grouped.setdefault((record["arm"], record["budget"]), []).append(record)

    summary: Dict[str, Any] = {"cells": {}, "paired": {}, "gates": {}, "leak_checks": {}}
    for (arm, budget), rows in sorted(grouped.items()):
        ranks = [row["gold_rank"] for row in rows]
        summary["cells"][f"{arm}@{budget}"] = {
            "n": len(rows),
            "top1": sum(1 for row in rows if row["top1"]),
            "top1_rate": sum(1 for row in rows if row["top1"]) / len(rows),
            "mean_rank": mean(ranks),
            "mrr": mean([row["mrr"] for row in rows]),
            "mean_margin": mean([row["margin"] for row in rows]),
            "mean_gold_score": mean([row["gold_score"] for row in rows]),
            "mean_state_tokens": mean([row["state_block_token_count"] for row in rows]),
            "mean_state_bytes": mean([row["state_bytes"] for row in rows]),
            "free_exact": sum(1 for row in rows if row["free_generation"]["exact"]),
            "free_contains": sum(1 for row in rows if row["free_generation"]["contains"]),
            "free_empty": sum(1 for row in rows if row["free_generation"]["empty"]),
        }

    pairs = [
        ("T-full", "T-zero"), ("T-summary", "T-zero"), ("S-schema", "T-zero"),
        ("T-irrelevant", "T-zero"), ("T-summary", "T-full"), ("S-schema", "T-full"),
    ]
    by_key = {(row["arm"], row["budget"], row["sample_id"]): row for row in records}
    sample_ids = sorted({row["sample_id"] for row in records})
    for budget in sorted({row["budget"] for row in records}):
        for left, right in pairs:
            diffs = []
            for sample_id in sample_ids:
                a = by_key.get((left, budget, sample_id))
                b = by_key.get((right, budget, sample_id))
                if a and b:
                    diffs.append(a["gold_score"] - b["gold_score"])
            if diffs:
                summary["paired"][f"{left}-{right}@{budget}"] = {
                    "n": len(diffs),
                    "mean_delta": mean(diffs),
                    "per_sample": diffs,
                    "bootstrap_95": bootstrap_ci(diffs, seed=SEED) if len(diffs) >= 8 else None,
                }

    n = len(sample_ids)
    for budget in sorted({row["budget"] for row in records}):
        full = by_key.get(("T-full", budget, sample_ids[0])) if sample_ids else None
        zero = by_key.get(("T-zero", budget, sample_ids[0])) if sample_ids else None
        if full and zero:
            full_rows = [by_key[("T-full", budget, sid)] for sid in sample_ids]
            zero_rows = [by_key[("T-zero", budget, sid)] for sid in sample_ids]
            irrelevant_rows = [by_key[("T-irrelevant", budget, sid)] for sid in sample_ids]
            summary["gates"][str(budget)] = {
                "V1_budget": all(
                    row["state_block_token_count"] <= budget for row in records if row["budget"] == budget
                ),
                "V2_scorable": all(not row.get("scoring_errors") for row in records if row["budget"] == budget),
                "V3_positive_control": (
                    sum(1 for row in full_rows if row["top1"]) >= math.ceil(0.75 * n)
                    and mean([row["gold_rank"] for row in full_rows]) <= 2.0
                    and mean([row["gold_score"] for row in full_rows]) > mean([row["gold_score"] for row in zero_rows])
                ),
                "V4_negative_controls": (
                    sum(1 for row in zero_rows if row["top1"]) <= math.floor(n / 4)
                    and mean([row["gold_rank"] for row in zero_rows]) >= 2.5
                    and sum(1 for row in irrelevant_rows if row["top1"]) <= math.floor(n / 4)
                    and mean([row["gold_rank"] for row in irrelevant_rows]) >= 2.5
                ),
                "V5_no_prompt_leak": all(row["leak_check"] for row in records if row["budget"] == budget),
                "V6_manifest_complete": all(
                    all(key in row for key in MANIFEST_KEYS) for row in records if row["budget"] == budget
                ),
                "V7_recompute_consistent": all(
                    row["rank_recompute_ok"] and row["margin_recompute_ok"] for row in records if row["budget"] == budget
                ),
            }
    return summary


def bootstrap_ci(values: Sequence[float], seed: int, draws: int = 10000,
                 alpha: float = 0.05) -> List[float]:
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(draws):
        means.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    return [means[int((alpha / 2) * draws)], means[int((1 - alpha / 2) * draws) - 1]]


# ---------------------------------------------------------------------------
# Model execution
# ---------------------------------------------------------------------------

@dataclass
class Runtime:
    model: Any
    tokenizer: Any
    eos_id: int
    identity: Dict[str, Any]
    tokenizer_identity: Dict[str, Any]


def load_runtime() -> Runtime:
    started = time.time()
    tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        str(MODEL_DIR), dtype=torch.bfloat16, device_map="cpu", trust_remote_code=True,
    )
    model.eval()
    eos_id = tokenizer.eos_token_id
    if eos_id is None:
        raise RuntimeError("tokenizer has no eos token")
    identity = {
        "model_path": str(MODEL_DIR),
        "model_class": type(model).__name__,
        "parameter_count": int(sum(p.numel() for p in model.parameters())),
        "dtype": str(next(model.parameters()).dtype),
        "device": "cpu",
        "config_sha256": sha256_file(MODEL_DIR / "config.json"),
        "weights_sha256": sha256_file(MODEL_DIR / "model.safetensors"),
        "generation_config_sha256": (
            sha256_file(MODEL_DIR / "generation_config.json")
            if (MODEL_DIR / "generation_config.json").exists() else None
        ),
        "torch": torch.__version__,
        "load_seconds": round(time.time() - started, 2),
    }
    tokenizer_identity = {
        "tokenizer_class": type(tokenizer).__name__,
        "vocab_size": int(tokenizer.vocab_size),
        "eos_token_id": int(eos_id),
        "tokenizer_sha256": sha256_file(MODEL_DIR / "tokenizer.json"),
    }
    return Runtime(model=model, tokenizer=tokenizer, eos_id=int(eos_id),
                   identity=identity, tokenizer_identity=tokenizer_identity)


@torch.inference_mode()
def forward_logits(runtime: Runtime, ids: Sequence[int]) -> torch.Tensor:
    tensor = torch.tensor([list(ids)], dtype=torch.long)
    output = runtime.model(input_ids=tensor)
    return output.logits[0].float()


def score_candidate(runtime: Runtime, prompt_ids: Sequence[int],
                    continuation: Sequence[int]) -> Dict[str, Any]:
    ids = list(prompt_ids) + list(continuation)
    logits = forward_logits(runtime, ids)
    start = len(prompt_ids) - 1
    span = logits[start: start + len(continuation)]
    logprobs = torch.log_softmax(span, dim=-1)
    indices = torch.tensor(list(continuation), dtype=torch.long)
    token_logprobs = logprobs[torch.arange(len(continuation)), indices].tolist()
    return {
        "token_logprobs": [float(value) for value in token_logprobs],
        "sum_logprob": float(sum(token_logprobs)),
        "mean_logprob": mean_logprob(token_logprobs),
    }


def eos_diagnostics(runtime: Runtime, prompt_ids: Sequence[int]) -> Dict[str, Any]:
    logits = forward_logits(runtime, prompt_ids)[-1]
    probs = torch.softmax(logits, dim=-1)
    eos_prob = float(probs[runtime.eos_id])
    rank = int((probs > probs[runtime.eos_id]).sum().item()) + 1
    entropy = float(-(probs * torch.log(probs.clamp_min(1e-12))).sum().item())
    top = torch.topk(probs, k=5)
    return {
        "eos_token_id": runtime.eos_id,
        "eos_prob": eos_prob,
        "eos_rank": rank,
        "entropy": entropy,
        "top5": [{"token_id": int(i), "prob": float(p)} for p, i in zip(top.values, top.indices)],
    }


def free_generation(runtime: Runtime, prompt_ids: Sequence[int], gold: str,
                    max_new_tokens: int) -> Dict[str, Any]:
    ids = list(prompt_ids)
    generated: List[int] = []
    stop_reason = "max_new"
    for _ in range(max_new_tokens):
        logits = forward_logits(runtime, ids)[-1]
        nxt = int(torch.argmax(logits).item())
        if nxt == runtime.eos_id:
            stop_reason = "eos"
            break
        generated.append(nxt)
        ids.append(nxt)
    text = runtime.tokenizer.decode(generated, skip_special_tokens=True).strip()
    return {
        "text": text,
        "token_count": len(generated),
        "stop_reason": stop_reason,
        "exact": text == gold,
        "contains": gold in text,
        "empty": text == "",
    }


def run_split(runtime: Runtime, sample_ids: Sequence[int], budgets: Sequence[int],
              max_new_tokens: int) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    run_id = f"r1a-{int(time.time())}"
    for sample_id in sample_ids:
        sample = build_sample(sample_id)
        target = tuple(sample["target"])
        distractors = [tuple(item) for item in sample["distractors"]]
        irrelevant = [tuple(item) for item in sample["irrelevant"]]
        for budget in budgets:
            for arm in ARMS:
                started = time.time()
                state_block = build_state_block(arm, target, distractors, irrelevant)
                state_ids = runtime.tokenizer(state_block, add_special_tokens=False)["input_ids"]
                if len(state_ids) > budget:
                    raise RuntimeError(
                        f"{arm}@{budget} state block is {len(state_ids)} tokens for sample {sample_id}"
                    )
                prompt = build_prompt(state_block, sample["question"])
                prompt_ids = runtime.tokenizer(prompt, add_special_tokens=False)["input_ids"]

                leak_region = INSTRUCTION + sample["question"]
                leak_check = target[2] not in leak_region
                if arm in ("T-zero", "T-irrelevant"):
                    leak_check = leak_check and target[2] not in state_block

                candidates = []
                errors: List[str] = []
                for candidate in sample["candidates"]:
                    continuation, surface = candidate_continuation(runtime.tokenizer, prompt, candidate)
                    if continuation is None:
                        errors.append(f"no clean continuation for {candidate!r}")
                        continue
                    scored = score_candidate(runtime, prompt_ids, continuation)
                    candidates.append({
                        "text": candidate,
                        "scored_surface": surface,
                        "token_ids": continuation,
                        "token_count": len(continuation),
                        "sum_logprob": scored["sum_logprob"],
                        "mean_logprob": scored["mean_logprob"],
                        "token_logprobs": scored["token_logprobs"],
                    })

                scores = {item["text"]: item["mean_logprob"] for item in candidates}
                ranks = rank_scores(scores)
                for item in candidates:
                    item["rank"] = ranks[item["text"]]
                gold = candidates[sample["gold_index"]] if sample["gold_index"] < len(candidates) else None
                best_other = max(
                    (item["mean_logprob"] for item in candidates if item["text"] != target[2]),
                    default=float("nan"),
                )
                gold_rank = ranks[target[2]] if target[2] in ranks else -1
                margin = (scores[target[2]] - best_other) if target[2] in scores else float("nan")
                top1 = gold_rank == 1
                recompute_rank = rank_scores(scores)[target[2]] if target[2] in scores else -1
                recompute_margin = margin

                record = {
                    "run_id": run_id,
                    "sample_id": sample_id,
                    "seed": SEED,
                    "arm": arm,
                    "budget": budget,
                    "target_fact": {"subject": target[0], "relation": target[1], "value": target[2]},
                    "distractor_facts": [
                        {"subject": s, "relation": r, "value": v} for s, r, v in distractors
                    ],
                    "fact_key": sample["fact_key"],
                    "candidate_list": list(sample["candidates"]),
                    "candidate_order_seed": sample["candidate_order_seed"],
                    "gold_index": sample["gold_index"],
                    "prompt": prompt,
                    "prompt_sha256": sha256_text(prompt),
                    "prompt_token_count": len(prompt_ids),
                    "state_block_token_count": len(state_ids),
                    "state_bytes": len(state_block.encode("utf-8")),
                    "model_identity": runtime.identity,
                    "tokenizer_identity": runtime.tokenizer_identity,
                    "scoring_method": "mean_logprob_over_value_tokens_excluding_eos",
                    "candidates": candidates,
                    "gold_rank": gold_rank,
                    "top1": top1,
                    "margin": margin,
                    "mrr": mrr_from_rank(gold_rank),
                    "gold_score": scores.get(target[2], float("nan")),
                    "eos_diagnostics": eos_diagnostics(runtime, prompt_ids),
                    "free_generation": free_generation(runtime, prompt_ids, target[2], max_new_tokens),
                    "scoring_errors": errors,
                    "leak_check": leak_check,
                    "rank_recompute_ok": recompute_rank == gold_rank,
                    "margin_recompute_ok": recompute_margin == margin,
                    "elapsed_seconds": round(time.time() - started, 3),
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }
                records.append(record)
    return records


def write_outputs(records: Sequence[Dict[str, Any]], summary: Dict[str, Any],
                  runtime: Runtime, split: str, out_dir: Path,
                  args: argparse.Namespace) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / f"manifests_{split}.jsonl"
    with manifest_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    summary_path = out_dir / f"summary_{split}.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    meta = {
        "split": split,
        "argv": sys.argv,
        "args": json.loads(json.dumps(vars(args), default=str)),
        "model_identity": runtime.identity,
        "tokenizer_identity": runtime.tokenizer_identity,
        "record_count": len(records),
        "manifest": str(manifest_path),
        "summary": str(summary_path),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out_dir / f"run_meta_{split}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def print_summary(summary: Dict[str, Any], split: str) -> None:
    print(f"== R1-A {split} ==")
    for key, cell in summary["cells"].items():
        print(
            f"{key:18s} n={cell['n']} top1={cell['top1']}/{cell['n']} "
            f"rank={cell['mean_rank']:.3f} mrr={cell['mrr']:.3f} "
            f"margin={cell['mean_margin']:.3f} gold={cell['mean_gold_score']:.3f} "
            f"state_tok={cell['mean_state_tokens']:.1f} free_empty={cell['free_empty']}"
        )
    for key, gate in summary["gates"].items():
        print(f"gates@{key}: {json.dumps(gate, ensure_ascii=False)}")
    for key, pair in summary["paired"].items():
        ci = pair["bootstrap_95"]
        print(
            f"pair {key:32s} n={pair['n']} delta={pair['mean_delta']:+.3f}"
            + (f" ci95=[{ci[0]:+.3f},{ci[1]:+.3f}]" if ci else "")
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="R1-A text/schema matched-budget baseline")
    parser.add_argument("--split", choices=["dry", "explore"], required=True)
    parser.add_argument("--samples", type=int, default=None)
    parser.add_argument("--budgets", type=int, nargs="+", default=BUDGETS)
    parser.add_argument("--max-new-tokens", type=int, default=8)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if args.samples is None:
        args.samples = 4 if args.split == "dry" else 8
    sample_ids = (list(range(100, 104)) if args.split == "dry" else list(range(8)))[: args.samples]

    runtime = load_runtime()
    started = time.time()
    records = run_split(runtime, sample_ids, args.budgets, args.max_new_tokens)
    summary = summarise_records(records)
    write_outputs(records, summary, runtime, args.split, args.out_dir, args)
    print_summary(summary, args.split)
    print(f"elapsed_seconds={time.time() - started:.2f} records={len(records)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
