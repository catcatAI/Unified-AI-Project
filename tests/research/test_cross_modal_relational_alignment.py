"""Tests for the synthetic cross-modal relational alignment probe."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_cross_modal_relational_alignment.py"
SPEC = importlib.util.spec_from_file_location("cross_modal_relational_probe", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def test_relation_profiles_are_permutation_equivariant() -> None:
    rng = np.random.default_rng(7)
    adjacency = (rng.random((3, 8, 8)) < 0.2).astype(float)
    for channel in range(3):
        np.fill_diagonal(adjacency[channel], 0.0)
    permutation = rng.permutation(8)
    permuted = adjacency[:, permutation, :][:, :, permutation]
    for two_hop in (False, True):
        original_profile = probe._profile(adjacency, two_hop=two_hop)
        permuted_profile = probe._profile(permuted, two_hop=two_hop)
        assert np.array_equal(permuted_profile, original_profile[permutation])


def test_homogeneous_directed_cycle_has_twelve_automorphisms() -> None:
    adjacency = np.zeros((3, 12, 12), dtype=float)
    for node in range(12):
        adjacency[0, node, (node + 1) % 12] = 1.0
    assert probe._automorphism_count(adjacency) == 12


def test_graph_noise_is_deterministic_for_fixed_seed() -> None:
    adjacency = np.zeros((3, 8, 8), dtype=float)
    adjacency[0, 0, 1] = adjacency[1, 2, 3] = adjacency[2, 4, 5] = 1.0
    first = probe._corrupt_graph(adjacency, np.random.default_rng(91), 0.2)
    second = probe._corrupt_graph(adjacency, np.random.default_rng(91), 0.2)
    assert np.array_equal(first, second)


def test_trial_and_result_schema_are_reproducible() -> None:
    first = probe._trial(1234, "random_typed_directed", 0.1)
    second = probe._trial(1234, "random_typed_directed", 0.1)
    assert first == second
    assert set(first) == set(probe.METHODS)
    result = probe.run_experiment(
        trials=2,
        seed=44,
        graph_kinds=("homogeneous_directed_cycle",),
        noise_levels=(0.0,),
    )
    assert result["schema_version"] == 1
    assert len(result["conditions"]) == 1
    condition = result["conditions"][0]
    assert condition["automorphism_count"] == 12
    assert set(condition["methods"]) == set(probe.METHODS)
    assert "paired_candidate_minus_graph_qap" in condition
    assert len(condition["paired_candidate_minus_graph_qap"]["ci95_bootstrap"]) == 2
    for metrics in condition["methods"].values():
        assert 0.0 <= metrics["top1_accuracy"] <= 1.0
        assert len(metrics["ci95_bootstrap"]) == 2
        assert len(metrics["trial_scores"]) == 2
