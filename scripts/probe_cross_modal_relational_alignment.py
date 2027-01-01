#!/usr/bin/env python3
"""Synthetic probe for cross-modal alignment from typed directed relations.

The benchmark intentionally gives the two modalities independently rotated,
permuted embeddings. Geometry is a regular polygon, so distance-only methods
cannot identify a unique node correspondence. Relation graphs are the only
identity-bearing signal in the main probe.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
from scipy.optimize import linear_sum_assignment, quadratic_assignment
from scipy.spatial.distance import cdist, pdist, squareform


METHODS = (
    "raw_cosine",
    "ldd",
    "gw_qap",
    "typed_directed_1hop",
    "typed_directed_graph_qap",
    "two_hop_relation_profile",
)


def _assignment(cost: np.ndarray) -> np.ndarray:
    rows, cols = linear_sum_assignment(cost)
    result = np.empty(cost.shape[0], dtype=int)
    result[rows] = cols
    return result


def _profile(adjacency: np.ndarray, two_hop: bool = False) -> np.ndarray:
    """Order-invariant per-node counts of typed, directed relation paths."""
    channels, n, _ = adjacency.shape
    columns: list[np.ndarray] = []
    for channel in range(channels):
        columns.extend((adjacency[channel].sum(axis=1), adjacency[channel].sum(axis=0)))
    if two_hop:
        for first in range(channels):
            for second in range(channels):
                paths = adjacency[first] @ adjacency[second]
                columns.extend((paths.sum(axis=1), paths.sum(axis=0)))
    return np.stack(columns, axis=1).astype(float)


def _graph_score(left: np.ndarray, right: np.ndarray, mapping: np.ndarray) -> float:
    return float(sum(
        np.sum(left[channel] * right[channel][np.ix_(mapping, mapping)])
        for channel in range(left.shape[0])
    ))


def _local_graph_qap(
    left: np.ndarray, right: np.ndarray, seed: int, random_starts: int = 32
) -> np.ndarray:
    """Multi-start local-swap QAP over every typed directed adjacency channel."""
    n = left.shape[1]
    rng = np.random.default_rng(seed)
    starts = [_assignment(cdist(_profile(left), _profile(right)))]
    starts.extend(rng.permutation(n) for _ in range(random_starts))
    best_mapping: np.ndarray | None = None
    best_score = -np.inf
    for initial in starts:
        mapping = initial.copy()
        score = _graph_score(left, right, mapping)
        while True:
            best_delta = 0.0
            best_swap: tuple[int, int] | None = None
            for i in range(n):
                for j in range(i + 1, n):
                    candidate = mapping.copy()
                    candidate[i], candidate[j] = candidate[j], candidate[i]
                    candidate_score = _graph_score(left, right, candidate)
                    delta = candidate_score - score
                    if delta > best_delta + 1e-12:
                        best_delta, best_swap = delta, (i, j)
            if best_swap is None:
                break
            i, j = best_swap
            mapping[i], mapping[j] = mapping[j], mapping[i]
            score += best_delta
        if score > best_score:
            best_score, best_mapping = score, mapping
    assert best_mapping is not None
    return best_mapping


def _make_graph(rng: np.random.Generator, n: int, kind: str, channels: int) -> np.ndarray:
    adjacency = np.zeros((channels, n, n), dtype=float)
    if kind == "random_typed_directed":
        for channel in range(channels):
            edges = rng.random((n, n)) < 0.17
            np.fill_diagonal(edges, False)
            adjacency[channel] = edges
    elif kind == "homogeneous_directed_cycle":
        for node in range(n):
            adjacency[0, node, (node + 1) % n] = 1.0
    elif kind == "typed_directed_cycle":
        for node in range(n):
            channel = int(rng.integers(channels))
            adjacency[channel, node, (node + 1) % n] = 1.0
    else:
        raise ValueError(f"unknown graph kind: {kind}")
    return adjacency


def _corrupt_graph(
    adjacency: np.ndarray, rng: np.random.Generator, edge_noise: float
) -> np.ndarray:
    noisy = adjacency.copy()
    for channel in range(noisy.shape[0]):
        remove = (noisy[channel] > 0) & (rng.random(noisy[channel].shape) < edge_noise)
        noisy[channel][remove] = 0.0
        add = rng.random(noisy[channel].shape) < (edge_noise * 0.45)
        np.fill_diagonal(add, False)
        noisy[channel][add] = 1.0
    return noisy


def _automorphism_count(adjacency: np.ndarray) -> int:
    graph = nx.MultiDiGraph()
    n = adjacency.shape[1]
    graph.add_nodes_from(range(n))
    for channel in range(adjacency.shape[0]):
        for source, target in np.argwhere(adjacency[channel] > 0):
            graph.add_edge(int(source), int(target), relation=int(channel))
    matcher = nx.algorithms.isomorphism.MultiDiGraphMatcher(
        graph, graph,
        edge_match=nx.algorithms.isomorphism.categorical_multiedge_match("relation", -1),
    )
    return sum(1 for _ in matcher.isomorphisms_iter())


def _bootstrap_ci(values: list[float], seed: int, samples: int = 4000) -> list[float]:
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    draws = rng.choice(array, size=(samples, len(array)), replace=True).mean(axis=1)
    return [float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))]


def _trial(
    seed: int, graph_kind: str, edge_noise: float, n: int = 12, channels: int = 3
) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    angles = 2.0 * np.pi * np.arange(n) / n
    source = np.stack((np.cos(angles), np.sin(angles)), axis=1)
    permutation = rng.permutation(n)
    theta = rng.uniform(-np.pi, np.pi)
    rotation = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    target = source[permutation] @ rotation + rng.normal(0.0, 0.003, (n, 2))
    truth = np.argsort(permutation)

    cosine = source @ target.T
    cosine_mapping = _assignment(-cosine)
    source_dist = squareform(pdist(source))
    target_dist = squareform(pdist(target))
    ldd_mapping = _assignment(cdist(np.sort(source_dist, axis=1), np.sort(target_dist, axis=1)))
    gw_mapping = quadratic_assignment(
        source_dist, target_dist, method="faq",
        options={"maximize": True, "rng": seed},
    ).col_ind

    graph_source = _make_graph(rng, n, graph_kind, channels)
    graph_target = graph_source[:, permutation, :][:, :, permutation]
    graph_target = _corrupt_graph(graph_target, rng, edge_noise)
    first_order_mapping = _assignment(cdist(_profile(graph_source), _profile(graph_target)))
    two_hop_mapping = _assignment(
        cdist(_profile(graph_source, two_hop=True), _profile(graph_target, two_hop=True))
    )
    graph_qap_mapping = _local_graph_qap(graph_source, graph_target, seed + 900_000)

    return {
        "raw_cosine": float(np.mean(cosine_mapping == truth)),
        "ldd": float(np.mean(ldd_mapping == truth)),
        "gw_qap": float(np.mean(gw_mapping == truth)),
        "typed_directed_1hop": float(np.mean(first_order_mapping == truth)),
        "typed_directed_graph_qap": float(np.mean(graph_qap_mapping == truth)),
        "two_hop_relation_profile": float(np.mean(two_hop_mapping == truth)),
    }


def run_experiment(
    trials: int = 80, seed: int = 20270101, graph_kinds: tuple[str, ...] | None = None,
    noise_levels: tuple[float, ...] = (0.0, 0.1, 0.2),
) -> dict[str, Any]:
    if trials < 2:
        raise ValueError("trials must be >= 2")
    if graph_kinds is None:
        graph_kinds = (
            "random_typed_directed",
            "homogeneous_directed_cycle",
            "typed_directed_cycle",
        )
    conditions: list[dict[str, Any]] = []
    for graph_index, graph_kind in enumerate(graph_kinds):
        for noise_index, noise in enumerate(noise_levels):
            per_method = {method: [] for method in METHODS}
            for trial_index in range(trials):
                trial_seed = seed + graph_index * 100_000 + noise_index * 10_000 + trial_index
                scores = _trial(trial_seed, graph_kind, float(noise))
                for method, score in scores.items():
                    per_method[method].append(score)
            base_graph = _make_graph(np.random.default_rng(seed + graph_index), 12, graph_kind, 3)
            summary = {
                method: {
                    "top1_accuracy": float(np.mean(values)),
                    "ci95_bootstrap": _bootstrap_ci(values, seed + graph_index * 10_000 + noise_index),
                    "trial_scores": values,
                }
                for method, values in per_method.items()
            }
            paired_delta = (
                np.asarray(per_method["two_hop_relation_profile"], dtype=float)
                - np.asarray(per_method["typed_directed_graph_qap"], dtype=float)
            )
            paired_ci = _bootstrap_ci(
                paired_delta.tolist(), seed + 700_000 + graph_index * 10_000 + noise_index
            )
            conditions.append({
                "graph_kind": graph_kind,
                "edge_noise": float(noise),
                "trials": trials,
                "automorphism_count": _automorphism_count(base_graph),
                "methods": summary,
                "paired_candidate_minus_graph_qap": {
                    "mean_difference": float(np.mean(paired_delta)),
                    "ci95_bootstrap": paired_ci,
                    "candidate_advantage_supported": bool(paired_ci[0] > 0.0),
                },
            })
    return {
        "schema_version": 1,
        "experiment": "cross_modal_relational_token_alignment_toy",
        "seed": seed,
        "trials_per_condition": trials,
        "n_nodes": 12,
        "relation_channels": 3,
        "embedding_geometry": "regular 12-gon; target independently rotated and permuted",
        "conditions": conditions,
        "interpretation_guard": (
            "A candidate two-hop profile is not a novel method unless it exceeds the full "
            "typed-directed graph QAP baseline under preregistered conditions. Symmetric "
            "graphs with nontrivial automorphisms are not uniquely identifiable."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=80)
    parser.add_argument("--seed", type=int, default=20270101)
    parser.add_argument(
        "--output", type=Path,
        default=Path("data/probe_cross_modal_relational/experiment_results.json"),
    )
    args = parser.parse_args()
    result = run_experiment(trials=args.trials, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.output}")
    for condition in result["conditions"]:
        print(f"\n{condition['graph_kind']} edge_noise={condition['edge_noise']:.2f} "
              f"automorphisms={condition['automorphism_count']}")
        for method, metrics in condition["methods"].items():
            lo, hi = metrics["ci95_bootstrap"]
            print(f"  {method:30s} {metrics['top1_accuracy']:.3f} [{lo:.3f}, {hi:.3f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
