#!/usr/bin/env python3
"""Temporal/context-conditioned partial cross-modal graph alignment probe.

Both methods receive the same context-indexed typed directed graphs. The
profile baseline uses per-node context/channel in/out counts; the QAP baseline
uses every edge in every context/channel and solves an injective partial map.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def _profile(graph: np.ndarray) -> np.ndarray:
    # graph: [context, relation, node, node]
    columns = []
    for context in range(graph.shape[0]):
        for relation in range(graph.shape[1]):
            layer = graph[context, relation]
            columns.extend((layer.sum(axis=1), layer.sum(axis=0)))
    return np.stack(columns, axis=1).astype(float)


def _score(source: np.ndarray, target: np.ndarray, mapping: np.ndarray) -> float:
    # Full adjacency agreement, including absent edges, over all shared contexts.
    mapped = target[:, :, mapping, :][:, :, :, mapping]
    return -float(np.abs(source - mapped).sum())


def _qap_partial(source: np.ndarray, target: np.ndarray, seed: int, starts: int = 24) -> np.ndarray:
    n = source.shape[-1]
    m = target.shape[-1]
    rng = np.random.default_rng(seed)
    profile_start = linear_sum_assignment(cdist(_profile(source), _profile(target)))[1]
    initial_maps = [profile_start]
    initial_maps.extend(rng.choice(m, size=n, replace=False) for _ in range(starts))
    best_map = None
    best_score = -np.inf
    for initial in initial_maps:
        mapping = initial.copy()
        score = _score(source, target, mapping)
        while True:
            best_delta = 0.0
            best_move = None
            used = set(mapping.tolist())
            unused = [j for j in range(m) if j not in used]
            # Replace one mapped target with an unmatched target.
            for i in range(n):
                for j in unused:
                    candidate = mapping.copy()
                    candidate[i] = j
                    delta = _score(source, target, candidate) - score
                    if delta > best_delta + 1e-12:
                        best_delta, best_move = delta, (i, j, None)
            # Permute assignments between source nodes.
            for i in range(n):
                for k in range(i + 1, n):
                    candidate = mapping.copy()
                    candidate[i], candidate[k] = candidate[k], candidate[i]
                    delta = _score(source, target, candidate) - score
                    if delta > best_delta + 1e-12:
                        best_delta, best_move = delta, (i, k, "swap")
            if best_move is None:
                break
            i, j, kind = best_move
            if kind == "swap":
                mapping[i], mapping[j] = mapping[j], mapping[i]
            else:
                mapping[i] = j
            score += best_delta
        if score > best_score:
            best_score, best_map = score, mapping.copy()
    assert best_map is not None
    return best_map


def _trial(seed: int, noise: float, n: int = 10, distractors: int = 2,
           contexts: int = 3, relations: int = 2) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    target_n = n + distractors
    source = (rng.random((contexts, relations, n, n)) < 0.19).astype(float)
    for c in range(contexts):
        for r in range(relations):
            np.fill_diagonal(source[c, r], 0.0)

    true_positions = rng.permutation(target_n)[:n]
    truth = true_positions.copy()
    target = np.zeros((contexts, relations, target_n, target_n), dtype=float)
    for c in range(contexts):
        for r in range(relations):
            embedded = source[c, r].copy()
            drop = (embedded > 0) & (rng.random(embedded.shape) < noise)
            embedded[drop] = 0.0
            add = (rng.random(embedded.shape) < noise * 0.25)
            np.fill_diagonal(add, False)
            embedded[add] = 1.0
            target[c, r][np.ix_(true_positions, true_positions)] = embedded
            # Distractors have independent edges, including edges to/from true nodes.
            distractor_edges = rng.random((target_n, target_n)) < 0.045
            np.fill_diagonal(distractor_edges, False)
            target[c, r][distractor_edges] = 1.0

    profile_map = linear_sum_assignment(cdist(_profile(source), _profile(target)))[1]
    qap_map = _qap_partial(source, target, seed + 1_000_000)
    # Static baseline collapses context identity by pooling all context layers.
    static_map = _qap_partial(
        source.sum(axis=0, keepdims=True),
        target.sum(axis=0, keepdims=True),
        seed + 2_000_000,
    )
    return {
        "context_profile": float(np.mean(profile_map == truth)),
        "context_graph_qap_partial": float(np.mean(qap_map == truth)),
        "static_pooled_graph_qap_partial": float(np.mean(static_map == truth)),
    }


def _ci(values: list[float], seed: int, draws: int = 4000) -> list[float]:
    array = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    samples = rng.choice(array, size=(draws, len(array)), replace=True).mean(axis=1)
    return [float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))]


def run(trials: int = 80, seed: int = 20270102,
        noise_levels: tuple[float, ...] = (0.0, 0.1, 0.2)) -> dict[str, Any]:
    if trials < 2:
        raise ValueError("trials must be >= 2")
    conditions = []
    for noise_index, noise in enumerate(noise_levels):
        scores = {"context_profile": [], "context_graph_qap_partial": [], "static_pooled_graph_qap_partial": []}
        for trial in range(trials):
            result = _trial(seed + noise_index * 100_000 + trial, float(noise))
            for method, value in result.items():
                scores[method].append(value)
        delta = np.asarray(scores["context_profile"]) - np.asarray(scores["context_graph_qap_partial"])
        temporal_delta = np.asarray(scores["context_graph_qap_partial"]) - np.asarray(scores["static_pooled_graph_qap_partial"])
        conditions.append({
            "edge_noise": float(noise),
            "trials": trials,
            "methods": {
                method: {
                    "top1_accuracy": float(np.mean(values)),
                    "ci95_bootstrap": _ci(values, seed + noise_index * 1000 + index),
                }
                for index, (method, values) in enumerate(scores.items())
            },
            "paired_profile_minus_context_qap": {
                "mean_difference": float(delta.mean()),
                "ci95_bootstrap": _ci(delta.tolist(), seed + 900_000 + noise_index),
                "profile_advantage_supported": bool(_ci(delta.tolist(), seed + 900_000 + noise_index)[0] > 0),
            },
            "paired_context_qap_minus_static_qap": {
                "mean_difference": float(temporal_delta.mean()),
                "ci95_bootstrap": _ci(temporal_delta.tolist(), seed + 950_000 + noise_index),
                "context_advantage_supported": bool(_ci(temporal_delta.tolist(), seed + 950_000 + noise_index)[0] > 0),
            },
        })
    return {
        "schema_version": 1,
        "experiment": "temporal_context_conditioned_partial_alignment",
        "seed": seed,
        "trials_per_condition": trials,
        "source_nodes": 10,
        "target_nodes": 12,
        "unmatched_target_nodes": 2,
        "contexts": 3,
        "relation_channels": 2,
        "shared_information": "context methods share the same context-indexed typed directed adjacency; static baseline receives its context-pooled version",
        "conditions": conditions,
        "interpretation_guard": (
            "Context-aware QAP and context profile receive the same context-indexed graph; "
            "static QAP receives the pooled graph. QAP uses all edge-level information; "
            "paired intervals, not point estimates, govern claims."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=80)
    parser.add_argument("--seed", type=int, default=20270102)
    parser.add_argument("--output", type=Path,
                        default=Path("data/probe_cross_modal_relational/temporal_context_results.json"))
    args = parser.parse_args()
    result = run(args.trials, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
