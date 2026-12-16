"""Unit tests for the R1-A2 harness. No model is loaded here."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / "scripts" / "research" / "r1a2_representation_baseline.py"


def _load():
    spec = importlib.util.spec_from_file_location("r1a2_harness", HARNESS)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["r1a2_harness"] = module
    spec.loader.exec_module(module)
    return module


r1a2 = _load()


def test_gold_position_is_stratified() -> None:
    values = ["a", "b", "c", "d", "e"]
    orders = [r1a2.stratified_candidates(values, "c", sample_id) for sample_id in range(10)]
    positions = [order.index("c") for order in orders]
    assert positions == [0, 1, 2, 3, 4, 0, 1, 2, 3, 4]
    assert all(sorted(order) == values for order in orders)


def test_derangement_has_no_fixed_point() -> None:
    values = ["a", "b", "c", "d"]
    rotated = r1a2.derange(values)
    assert sorted(rotated) == sorted(values)
    assert all(left != right for left, right in zip(values, rotated))


def test_truncation_drops_whole_facts_from_the_end() -> None:
    facts = [("s1", "r", "v1"), ("s2", "r", "v2"), ("s3", "r", "v3")]
    kept = r1a2.truncate_facts(facts, budget=2, measure=lambda items: len(items))
    assert kept == facts[:2]
    assert all(item in facts for item in kept)


def test_sample_has_seven_same_relation_facts_and_middle_target() -> None:
    sample = r1a2.build_sample(20261216, 0)
    assert len(sample["facts"]) == 7
    assert len({relation for _, relation, _ in sample["facts"]}) == 1
    assert sample["facts"][3] == sample["target"]
    assert len({subject for subject, _, _ in sample["facts"]}) == 7
    assert sample["candidates"][sample["gold_index"]] == sample["target"][2]


def test_subjects_are_unique_across_ten_samples_of_one_seed() -> None:
    all_subjects = []
    for sample_id in range(10):
        sample = r1a2.build_sample(20261216, sample_id)
        all_subjects.extend(subject for subject, _, _ in sample["facts"])
    assert len(all_subjects) == len(set(all_subjects)) == 70


def test_full_summary_schema_carry_the_same_facts() -> None:
    sample = r1a2.build_sample(20261216, 1)
    expected = list(sample["facts"])
    for arm in ("T-full", "T-summary", "S-schema"):
        block, facts = r1a2.build_state(arm, sample)
        assert facts == expected
        assert r1a2.extract_facts(arm, block) == expected


def test_mismatched_control_never_gives_gold_to_target() -> None:
    sample = r1a2.build_sample(20261216, 2)
    block, facts = r1a2.build_state("T-mismatched", sample)
    target_subject, _, gold = sample["target"]
    assert len(facts) == 7
    assert dict((subject, value) for subject, _, value in facts)[target_subject] != gold


def test_irrelevant_control_does_not_reuse_target_relation() -> None:
    sample = r1a2.build_sample(20261216, 3)
    _, facts = r1a2.build_state("T-irrelevant", sample)
    assert all(relation != sample["target"][1] for _, relation, _ in facts)


def _record(sample_id: int, arm: str, rank: int) -> dict:
    return {
        "seed": 20261216, "sample_id": sample_id, "arm": arm, "budget": 96,
        "gold_rank": rank, "top1": rank == 1, "mrr": 1.0 / rank,
        "margin": 1.0 if rank == 1 else -1.0, "gold_score": 2.0 if rank == 1 else -1.0,
        "gold_sum": -2.0 if rank == 1 else -5.0,
        "state_block_token_count": 90, "original_state_tokens": 100,
        "retained_fact_ids": [0, 1, 2, 3, 4], "dropped_fact_ids": [5, 6],
        "target_retained": True,
        "free_generation": {"exact": False, "contains": False, "empty": True},
        "length_matched": True, "rank_consistency": True, "leak_check": True,
    }


def test_summary_keeps_gates_explicit() -> None:
    records = []
    for sample_id in range(4):
        records.append(_record(sample_id, "T-full", 1))
        records.append(_record(sample_id, "T-zero", 3))
        records.append(_record(sample_id, "T-irrelevant", 3))
        records.append(_record(sample_id, "T-mismatched", 3))
        records.append(_record(sample_id, "T-summary", 1))
        records.append(_record(sample_id, "S-schema", 1))
    summary = r1a2.summarise(records)
    assert summary["cells"]["T-full@96"]["top1"] == 4
    assert summary["gates"]["96"]["P1_positive"] is True
    assert summary["gates"]["96"]["P3_negative"] is True
    assert summary["gates"]["96"]["P6_length_calibrated"] is True
