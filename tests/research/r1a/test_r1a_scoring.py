"""Unit tests for the R1-A harness. No model is loaded here."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / "scripts" / "research" / "r1a_representation_baseline.py"


def _load():
    spec = importlib.util.spec_from_file_location("r1a_harness", HARNESS)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["r1a_harness"] = module
    spec.loader.exec_module(module)
    return module


r1a = _load()


def test_mean_logprob_is_length_normalised() -> None:
    assert r1a.mean_logprob([-1.0, -3.0]) == pytest.approx(-2.0)
    with pytest.raises(ValueError):
        r1a.mean_logprob([])


def test_rank_scores_competition_and_ties() -> None:
    ranks = r1a.rank_scores({"a": 1.0, "b": 3.0, "c": 3.0, "d": 0.0})
    assert ranks["b"] == 1 and ranks["c"] == 1
    assert ranks["a"] == 3
    assert ranks["d"] == 4


def test_split_continuation_requires_prefix() -> None:
    assert r1a.split_continuation([1, 2], [1, 2, 3, 4]) == [3, 4]
    assert r1a.split_continuation([1, 2], [9, 2, 3]) is None
    assert r1a.split_continuation([1, 2], [1, 2]) is None


def test_three_representations_carry_the_same_facts() -> None:
    target = ("Kivaze", "最喜歡的顏色", "紫色")
    distractors = [("Muzuza", "出生的城市", "巴黎"), ("Suzute", "工作", "醫生")]
    irrelevant = [("Zorblax", "最喜歡的水果", "蘋果")] * 3
    expected = [target, *distractors]
    for arm in ("T-full", "T-summary", "S-schema"):
        block = r1a.build_state_block(arm, target, distractors, irrelevant)
        assert r1a.extract_facts(arm, block) == expected
    assert r1a.extract_facts("T-zero", r1a.build_state_block("T-zero", target, distractors, irrelevant)) == []
    assert r1a.extract_facts("T-irrelevant", r1a.build_state_block("T-irrelevant", target, distractors, irrelevant)) == irrelevant


def test_irrelevant_facts_do_not_reuse_target_subject_or_relation() -> None:
    for sample_id in range(8):
        sample = r1a.build_sample(sample_id)
        subject, relation, _ = sample["target"]
        for other_subject, other_relation, _ in sample["irrelevant"]:
            assert other_subject != subject
            assert other_relation != relation


def test_sample_construction_is_deterministic_and_distinct() -> None:
    first = r1a.build_sample(0)
    assert first == r1a.build_sample(0)
    keys = {r1a.build_sample(index)["fact_key"] for index in range(8)}
    assert len(keys) == 8


def test_candidate_order_is_seeded_and_not_constant() -> None:
    orders = [tuple(r1a.build_sample(index)["candidates"]) for index in range(8)]
    assert len(set(orders)) > 1
    assert orders[0] == tuple(r1a.build_sample(0)["candidates"])


def test_prompt_contains_instruction_and_question() -> None:
    prompt = r1a.build_prompt("事實：無。", "Kivaze 的最喜歡的顏色是什麼？")
    assert r1a.INSTRUCTION in prompt
    assert "Kivaze 的最喜歡的顏色是什麼？" in prompt
    assert prompt.endswith(r1a.ANSWER_PREFIX)


def test_manifest_keys_include_the_required_fields() -> None:
    for key in ("prompt_sha256", "state_block_token_count", "gold_rank", "top1",
                "margin", "eos_diagnostics", "free_generation", "model_identity"):
        assert key in r1a.MANIFEST_KEYS


def test_bootstrap_ci_is_deterministic_and_brackets_the_mean() -> None:
    values = [-1.0, 0.5, 2.0, 1.0, -0.5, 0.0, 1.5, -1.5]
    first = r1a.bootstrap_ci(values, seed=20261216)
    second = r1a.bootstrap_ci(values, seed=20261216)
    assert first == second
    assert first[0] <= sum(values) / len(values) <= first[1]


def _record(sample_id: int, arm: str, rank: int, gold: float) -> dict:
    return {
        "sample_id": sample_id,
        "arm": arm,
        "budget": 64,
        "gold_rank": rank,
        "top1": rank == 1,
        "mrr": 1.0 / rank,
        "margin": gold - 10.0,
        "gold_score": gold,
        "state_block_token_count": 20,
        "state_bytes": 40,
        "free_generation": {"exact": False, "contains": False, "empty": True},
        "leak_check": True,
        "scoring_errors": [],
        "rank_recompute_ok": True,
        "margin_recompute_ok": True,
    }


def test_summary_aggregates_cells_and_gates() -> None:
    records = []
    for sample_id in range(4):
        records.append(_record(sample_id, "T-full", 1, 1.0))
        records.append(_record(sample_id, "T-zero", 3, -2.0))
        records.append(_record(sample_id, "T-irrelevant", 3, -2.0))
    summary = r1a.summarise_records(records)
    assert summary["cells"]["T-full@64"]["top1"] == 4
    assert summary["cells"]["T-zero@64"]["mean_rank"] == 3.0
    assert summary["gates"]["64"]["V3_positive_control"] is True
    assert summary["gates"]["64"]["V4_negative_controls"] is True
    assert summary["gates"]["64"]["V7_recompute_consistent"] is True
