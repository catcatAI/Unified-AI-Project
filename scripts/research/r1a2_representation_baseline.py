#!/usr/bin/env python3
"""R1-A2: corrected text/schema baseline.

Corrections over R1-A:
  * harder task (7 same-relation facts, similar subjects, target in the middle)
  * stratified candidate order (gold position balanced across samples)
  * budgets that actually truncate (96/128, whole-fact truncation)
  * fixed-length candidate values per relation
  * three negative controls (zero, irrelevant, mismatched binding)
  * multi-seed formal exploration

Preregistration:
  docs/06-project-management/MODEL-SHELL-R1A2-PREREG-2026-12-16.md
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Shared runtime helpers live in the frozen R1-A harness; this file never
# modifies it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from r1a_representation_baseline import (  # noqa: E402
    Runtime,
    bootstrap_ci,
    candidate_continuation,
    eos_diagnostics,
    free_generation,
    load_runtime,
    mean,
    mean_logprob,
    mrr_from_rank,
    rank_scores,
    score_candidate,
    sha256_text,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "data" / "intelligence_reports" / "r1a2"
PILOT_SEED = 20261220
FORMAL_SEEDS = [20261216, 20261217, 20261218]
FACTS_PER_SAMPLE = 7
TARGET_POSITION = 3
ARMS = ["T-full", "T-summary", "S-schema", "T-zero", "T-irrelevant", "T-mismatched"]
BUDGETS = [96, 128]

RELATIONS: Dict[str, List[str]] = {
    "最喜歡的顏色": ["紅色", "藍色", "綠色", "黃色", "橙色"],
    "出生的城市": ["東京", "倫敦", "羅馬", "臺北", "首爾"],
    "最喜歡的水果": ["香蕉", "葡萄", "芒果", "西瓜", "草莓"],
}

PREFIXES = [
    "Kiv", "Muz", "Sut", "Kez", "Kil", "Mor", "Rut", "Vuz", "Sim", "Lal",
    "Teb", "Sum", "Tok", "Ner", "Run", "Bol", "Luz", "Kuk", "Vin", "Vot",
    "Ten", "Vok", "Kek", "Vab", "Til", "Kir", "Tom", "Bis", "Tar", "Viv",
]
SUFFIXES = ["ze", "za", "zo", "zu", "zi", "ve", "va"]

MANIFEST_KEYS = [
    "run_id", "phase", "seed", "sample_id", "arm", "budget", "target_fact",
    "distractor_facts", "fact_key", "candidate_list", "gold_index", "prompt",
    "prompt_sha256", "prompt_token_count", "original_state_tokens",
    "state_block_token_count", "state_bytes", "retained_fact_ids",
    "dropped_fact_ids", "target_retained", "model_identity",
    "tokenizer_identity", "scoring_method", "candidates", "length_matched",
    "rank_consistency", "gold_rank", "top1", "margin", "mrr", "eos_diagnostics",
    "free_generation", "timestamp",
]


# ---------------------------------------------------------------------------
# Pure design helpers
# ---------------------------------------------------------------------------

def stratified_candidates(candidates: Sequence[str], gold: str, sample_id: int) -> List[str]:
    """Rotate so the gold sits at sample_id % 5; every other order is preserved."""
    order = list(candidates)
    if gold not in order:
        raise ValueError("gold not in candidate set")
    shift = (order.index(gold) - sample_id % len(order)) % len(order)
    return order[shift:] + order[:shift]


def derange(values: Sequence[Any]) -> List[Any]:
    """Rotate by one: no position keeps its own value."""
    if len(values) < 2:
        raise ValueError("need at least two values")
    return list(values[1:]) + list(values[:1])


def truncate_facts(facts: Sequence[Tuple[str, str, str]], budget: int,
                   measure) -> List[Tuple[str, str, str]]:
    """Drop whole facts from the end until the representation fits."""
    kept = list(facts)
    while kept and measure(kept) > budget:
        kept.pop()
    return kept


def full_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    return "事實：\n" + "\n".join(f"- {s} 的{r}是 {v}。" for s, r, v in facts)


def summary_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    return "摘要：" + "；".join(f"{s}/{r}={v}" for s, r, v in facts) + "。"


def schema_block(facts: Sequence[Tuple[str, str, str]]) -> str:
    payload = [{"s": s, "r": r, "v": v} for s, r, v in facts]
    return "狀態：" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def extract_facts(arm: str, block: str) -> List[Tuple[str, str, str]]:
    if arm == "T-zero":
        return []
    if arm == "T-full" or arm == "T-irrelevant" or arm == "T-mismatched":
        lines = block[len("事實：\n"):].split("\n")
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


def build_prompt(instruction: str, state_block: str, question: str,
                 tokenizer: Any = None, prompt_format: str = "raw") -> str:
    if prompt_format == "chat":
        if tokenizer is None:
            raise ValueError("chat format needs a tokenizer")
        messages = [
            {"role": "system", "content": instruction},
            {"role": "user", "content": f"{state_block}\n問題：{question}"},
        ]
        return tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
    if prompt_format == "plain":
        return f"{state_block}\n問題：{question}\n答案："
    return f"{instruction}\n{state_block}\n問題：{question}\n答案："


def build_sample(seed: int, sample_id: int) -> Dict[str, Any]:
    prefix_index = (FORMAL_SEEDS.index(seed) * 10 + sample_id) if seed in FORMAL_SEEDS else (len(FORMAL_SEEDS) * 10 + sample_id)
    prefix = PREFIXES[prefix_index % len(PREFIXES)]
    names = [f"{prefix}{suffix}" for suffix in SUFFIXES]

    relation = list(RELATIONS)[(seed + sample_id) % len(RELATIONS)]
    values = RELATIONS[relation]
    gold = values[(seed + sample_id * 3) % len(values)]

    facts: List[Tuple[str, str, str]] = []
    distractor_values = [value for value in values if value != gold]
    for index, name in enumerate(names):
        if index == TARGET_POSITION:
            facts.append((name, relation, gold))
        else:
            facts.append((name, relation, distractor_values[index % len(distractor_values)]))

    target = facts[TARGET_POSITION]
    distractors = [fact for index, fact in enumerate(facts) if index != TARGET_POSITION]

    other_relations = [item for item in RELATIONS if item != relation]
    irrelevant = []
    for index in range(FACTS_PER_SAMPLE):
        other = other_relations[index % len(other_relations)]
        irrelevant.append((f"Qor{index}{SUFFIXES[index]}", other, RELATIONS[other][index % 5]))

    candidates = stratified_candidates(values, gold, sample_id)
    return {
        "seed": seed,
        "sample_id": sample_id,
        "target": target,
        "distractors": distractors,
        "facts": facts,
        "irrelevant": irrelevant,
        "candidates": candidates,
        "gold_index": candidates.index(gold),
        "fact_key": f"{target[0]}|{target[1]}",
        "question": f"{target[0]} 的{target[1]}是什麼？",
    }


def build_state(arm: str, sample: Dict[str, Any]) -> Tuple[str, List[Tuple[str, str, str]]]:
    """Return (state block, facts actually represented)."""
    if arm == "T-zero":
        return "事實：無。", []
    if arm == "T-irrelevant":
        facts = list(sample["irrelevant"])
    elif arm == "T-mismatched":
        values = derange([value for _, _, value in sample["facts"]])
        facts = [(subject, relation, value) for (subject, relation, _), value
                 in zip(sample["facts"], values)]
    else:
        facts = list(sample["facts"])
    if arm == "T-summary":
        return summary_block(facts), facts
    return full_block(facts) if arm != "S-schema" else schema_block(facts), facts


# ---------------------------------------------------------------------------
# Summary and gates
# ---------------------------------------------------------------------------

def _cell(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "n": len(rows),
        "top1": sum(1 for row in rows if row["top1"]),
        "top1_rate": sum(1 for row in rows if row["top1"]) / len(rows),
        "mean_rank": mean([row["gold_rank"] for row in rows]),
        "mrr": mean([row["mrr"] for row in rows]),
        "mean_margin": mean([row["margin"] for row in rows]),
        "mean_gold_score": mean([row["gold_score"] for row in rows]),
        "mean_gold_sum": mean([row["gold_sum"] for row in rows]),
        "mean_state_tokens": mean([row["state_block_token_count"] for row in rows]),
        "mean_original_tokens": mean([row["original_state_tokens"] for row in rows]),
        "truncated": sum(1 for row in rows if row["state_block_token_count"] < row["original_state_tokens"]),
        "mean_retained_facts": mean([len(row["retained_fact_ids"]) for row in rows]),
        "free_exact": sum(1 for row in rows if row["free_generation"]["exact"]),
        "free_contains": sum(1 for row in rows if row["free_generation"]["contains"]),
        "free_empty": sum(1 for row in rows if row["free_generation"]["empty"]),
    }


def summarise(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    grouped: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    for record in records:
        grouped.setdefault((record["arm"], record["budget"]), []).append(record)
    cells = {f"{arm}@{budget}": _cell(rows) for (arm, budget), rows in sorted(grouped.items())}

    by_key = {(row["arm"], row["budget"], row["seed"], row["sample_id"]): row for row in records}
    pairs = [("T-full", "T-zero"), ("T-full", "T-mismatched"), ("T-full", "T-irrelevant"),
             ("T-summary", "T-full"), ("S-schema", "T-full"), ("T-summary", "T-zero")]
    paired: Dict[str, Any] = {}
    for (arm, budget, seed) in sorted({(row["arm"], row["budget"], row["seed"]) for row in records}):
        for left, right in pairs:
            diffs = []
            for sample_id in sorted({row["sample_id"] for row in records if row["seed"] == seed}):
                a = by_key.get((left, budget, seed, sample_id))
                b = by_key.get((right, budget, seed, sample_id))
                if a and b:
                    diffs.append(a["gold_score"] - b["gold_score"])
            if diffs:
                paired[f"{left}-{right}@{budget}@seed{seed}"] = {
                    "n": len(diffs), "mean_delta": mean(diffs), "per_sample": diffs,
                    "bootstrap_95": bootstrap_ci(diffs, seed=20261216) if len(diffs) >= 8 else None,
                }

    gates: Dict[str, Any] = {}
    for budget in sorted({row["budget"] for row in records}):
        rows = [row for row in records if row["budget"] == budget]
        cell = {arm: [row for row in rows if row["arm"] == arm] for arm in ARMS}
        gates[str(budget)] = {
            "P1_positive": (
                sum(row["top1"] for row in cell["T-full"]) >= math.ceil(0.75 * len(cell["T-full"]))
                and mean([row["gold_rank"] for row in cell["T-full"]]) <= 2.0
                and mean([row["gold_score"] for row in cell["T-full"]]) > mean([row["gold_score"] for row in cell["T-zero"]])
            ),
            "P2_not_ceiling_or_floor": 1 <= sum(row["top1"] for row in cell["T-full"]) <= len(cell["T-full"]) - 1,
            "P3_negative": all(mean([row["gold_rank"] for row in cell[arm]]) >= 2.5
                               for arm in ("T-zero", "T-irrelevant", "T-mismatched")),
            "P4_budget_real": (
                all(row["state_block_token_count"] <= budget for row in rows)
                and any(row["state_block_token_count"] < row["original_state_tokens"] for row in rows)
                and any(row["state_block_token_count"] == row["original_state_tokens"] for row in rows)
            ),
            "P5_target_retained": all(row["target_retained"] for row in rows if row["arm"] in ("T-full", "T-summary", "S-schema", "T-mismatched")),
            "P6_length_calibrated": all(row["length_matched"] and row["rank_consistency"] for row in rows),
            "P7_manifest": all(all(key in row for key in MANIFEST_KEYS) for row in rows),
            "P8_no_leak": all(row["leak_check"] for row in rows),
        }
    return {"cells": cells, "paired": paired, "gates": gates}


def gates_pass(gates: Dict[str, Any], keys: Sequence[str]) -> bool:
    return all(all(gate.get(key, False) for key in keys) for gate in gates.values())


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def run(seed: int, samples: int, budgets: Sequence[int], max_new_tokens: int,
        phase: str, out_dir: Path, prompt_format: str = "raw") -> List[Dict[str, Any]]:
    runtime = load_runtime()
    instruction = "只根據下列事實回答，不要使用其他知識。"
    records: List[Dict[str, Any]] = []
    run_id = f"r1a2-{phase}-{seed}-{int(time.time())}"

    for sample_id in range(samples):
        sample = build_sample(seed, sample_id)
        for budget in budgets:
            for arm in ARMS:
                started = time.time()
                raw_block, raw_facts = build_state(arm, sample)
                measure = lambda facts, a=arm: len(
                    runtime.tokenizer(
                        (summary_block(facts) if a == "T-summary" else
                         schema_block(facts) if a == "S-schema" else full_block(facts)),
                        add_special_tokens=False,
                    )["input_ids"]
                )
                if arm == "T-zero":
                    kept_facts = []
                else:
                    kept_facts = truncate_facts(raw_facts, budget, measure)
                if arm == "T-zero":
                    state_block = "事實：無。"
                elif arm == "T-summary":
                    state_block = summary_block(kept_facts)
                elif arm == "S-schema":
                    state_block = schema_block(kept_facts)
                else:
                    state_block = full_block(kept_facts)

                state_ids = runtime.tokenizer(state_block, add_special_tokens=False)["input_ids"]
                if len(state_ids) > budget:
                    raise RuntimeError(f"{arm}@{budget} still over budget: {len(state_ids)}")

                prompt = build_prompt(instruction, state_block, sample["question"],
                                       tokenizer=runtime.tokenizer, prompt_format=prompt_format)
                prompt_ids = runtime.tokenizer(prompt, add_special_tokens=False)["input_ids"]
                target = sample["target"]
                leak_region = instruction + sample["question"]
                leak_check = target[2] not in leak_region
                if arm in ("T-zero", "T-irrelevant"):
                    leak_check = leak_check and target[2] not in state_block
                if arm == "T-mismatched":
                    # The gold value is deliberately present under another subject;
                    # the leak check here is only about the question/instruction.
                    pass

                target_subject = target[0]
                target_retained = any(subject == target_subject for subject, _, _ in kept_facts)
                retained_ids = [index for index, fact in enumerate(raw_facts) if fact in kept_facts]
                dropped_ids = [index for index in range(len(raw_facts)) if index not in retained_ids]

                candidates = []
                errors: List[str] = []
                for candidate in sample["candidates"]:
                    continuation, surface = candidate_continuation(runtime.tokenizer, prompt, candidate)
                    if continuation is None:
                        errors.append(f"no continuation for {candidate!r}")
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

                mean_scores = {item["text"]: item["mean_logprob"] for item in candidates}
                sum_scores = {item["text"]: item["sum_logprob"] for item in candidates}
                mean_ranks = rank_scores(mean_scores)
                sum_ranks = rank_scores(sum_scores)
                for item in candidates:
                    item["rank"] = mean_ranks[item["text"]]
                    item["sum_rank"] = sum_ranks[item["text"]]
                length_matched = len({item["token_count"] for item in candidates}) == 1
                rank_consistency = all(mean_ranks[key] == sum_ranks[key] for key in mean_scores)
                best_other = max((item["mean_logprob"] for item in candidates
                                  if item["text"] != target[2]), default=float("nan"))
                gold_rank = mean_ranks.get(target[2], -1)
                margin = mean_scores[target[2]] - best_other if target[2] in mean_scores else float("nan")

                record = {
                    "run_id": run_id,
                    "phase": phase,
                    "seed": seed,
                    "sample_id": sample_id,
                    "arm": arm,
                    "budget": budget,
                    "target_fact": {"subject": target[0], "relation": target[1], "value": target[2]},
                    "distractor_facts": [{"subject": s, "relation": r, "value": v}
                                         for s, r, v in sample["distractors"]],
                    "fact_key": sample["fact_key"],
                    "candidate_list": list(sample["candidates"]),
                    "gold_index": sample["gold_index"],
                    "prompt": prompt,
                    "prompt_sha256": sha256_text(prompt),
                    "prompt_token_count": len(prompt_ids),
                    "original_state_tokens": len(runtime.tokenizer(raw_block, add_special_tokens=False)["input_ids"]),
                    "state_block_token_count": len(state_ids),
                    "state_bytes": len(state_block.encode("utf-8")),
                    "retained_fact_ids": retained_ids,
                    "dropped_fact_ids": dropped_ids,
                    "target_retained": target_retained,
                    "model_identity": runtime.identity,
                    "tokenizer_identity": runtime.tokenizer_identity,
                    "scoring_method": "mean_logprob_over_value_tokens_excluding_eos",
                    "candidates": candidates,
                    "length_matched": length_matched,
                    "rank_consistency": rank_consistency,
                    "gold_rank": gold_rank,
                    "top1": gold_rank == 1,
                    "margin": margin,
                    "mrr": mrr_from_rank(gold_rank),
                    "gold_score": mean_scores.get(target[2], float("nan")),
                    "gold_sum": sum_scores.get(target[2], float("nan")),
                    "eos_diagnostics": eos_diagnostics(runtime, prompt_ids),
                    "free_generation": free_generation(runtime, prompt_ids, target[2], max_new_tokens),
                    "scoring_errors": errors,
                    "leak_check": leak_check,
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "elapsed_seconds": round(time.time() - started, 3),
                }
                records.append(record)

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / f"manifests_{phase}_seed{seed}.jsonl"
    if manifest_path.exists():
        raise SystemExit(f"refusing to overwrite existing {manifest_path}")
    with manifest_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    summary = summarise(records)
    (out_dir / f"summary_{phase}_seed{seed}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    meta = {
        "phase": phase, "seed": seed, "samples": samples, "budgets": list(budgets),
        "argv": sys.argv, "model_identity": runtime.identity,
        "tokenizer_identity": runtime.tokenizer_identity, "records": len(records),
        "manifest": str(manifest_path), "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out_dir / f"run_meta_{phase}_seed{seed}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return records


def print_summary(records: Sequence[Dict[str, Any]], summary: Dict[str, Any], phase: str, seed: int) -> None:
    print(f"== R1-A2 {phase} seed={seed} ==")
    for key, cell in summary["cells"].items():
        print(f"{key:18s} n={cell['n']} top1={cell['top1']}/{cell['n']} rank={cell['mean_rank']:.3f} "
              f"mrr={cell['mrr']:.3f} margin={cell['mean_margin']:.3f} gold={cell['mean_gold_score']:.3f} "
              f"state={cell['mean_state_tokens']:.1f}/{cell['mean_original_tokens']:.1f} "
              f"kept={cell['mean_retained_facts']:.1f} trunc={cell['truncated']} free_empty={cell['free_empty']}")
    for budget, gates in summary["gates"].items():
        print(f"gates@{budget}: {json.dumps(gates, ensure_ascii=False)}")
    for key, pair in summary["paired"].items():
        if key.split("@")[1] in {str(b) for b in BUDGETS}:
            ci = pair["bootstrap_95"]
            print(f"pair {key:42s} n={pair['n']} delta={pair['mean_delta']:+.3f}"
                  + (f" ci95=[{ci[0]:+.3f},{ci[1]:+.3f}]" if ci else ""))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="R1-A2 corrected text/schema baseline")
    parser.add_argument("--phase", choices=["pilot", "formal"], required=True)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--samples", type=int, default=None)
    parser.add_argument("--budgets", type=int, nargs="+", default=BUDGETS)
    parser.add_argument("--max-new-tokens", type=int, default=8)
    parser.add_argument("--prompt-format", choices=["raw", "chat", "plain"], default="raw")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if args.seed is None:
        args.seed = PILOT_SEED if args.phase == "pilot" else FORMAL_SEEDS[0]
    if args.samples is None:
        args.samples = 4 if args.phase == "pilot" else 10
    if args.phase == "formal" and args.seed not in FORMAL_SEEDS:
        raise SystemExit(f"formal seed must be one of {FORMAL_SEEDS}")
    if args.phase == "pilot" and args.seed in FORMAL_SEEDS:
        raise SystemExit("pilot seed must not overlap the formal seeds")

    out_dir = args.out_dir / (f"seed_{args.seed}" if args.phase == "formal" else "seed_%d" % args.seed)
    started = time.time()
    records = run(args.seed, args.samples, args.budgets, args.max_new_tokens, args.phase, out_dir,
                  prompt_format=args.prompt_format)
    summary = summarise(records)
    print_summary(records, summary, args.phase, args.seed)
    print(f"elapsed_seconds={time.time() - started:.2f} records={len(records)} out={out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
