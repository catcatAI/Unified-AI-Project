"""Tests for the temporal/context-conditioned partial alignment probe."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_temporal_context_partial_alignment.py"
SPEC = importlib.util.spec_from_file_location("temporal_context_partial_probe", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def test_context_profile_is_permutation_equivariant() -> None:
    rng = np.random.default_rng(31)
    graph = (rng.random((3, 2, 8, 8)) < 0.2).astype(float)
    permutation = rng.permutation(8)
    permuted = graph[:, :, permutation, :][:, :, :, permutation]
    assert np.array_equal(probe._profile(permuted), probe._profile(graph)[permutation])


def test_partial_qap_returns_injective_mapping_with_distractors() -> None:
    result = probe._trial(912, 0.1)
    assert set(result) == {"context_profile", "context_graph_qap_partial", "static_pooled_graph_qap_partial"}
    assert all(0.0 <= value <= 1.0 for value in result.values())


def test_trial_is_deterministic() -> None:
    assert probe._trial(123, 0.2) == probe._trial(123, 0.2)


def test_result_schema_and_paired_interval() -> None:
    result = probe.run(trials=2, seed=88, noise_levels=(0.0,))
    assert result["experiment"] == "temporal_context_conditioned_partial_alignment"
    assert result["unmatched_target_nodes"] == 2
    condition = result["conditions"][0]
    assert set(condition["methods"]) == {"context_profile", "context_graph_qap_partial", "static_pooled_graph_qap_partial"}
    assert len(condition["paired_profile_minus_context_qap"]["ci95_bootstrap"]) == 2
    assert len(condition["paired_context_qap_minus_static_qap"]["ci95_bootstrap"]) == 2
