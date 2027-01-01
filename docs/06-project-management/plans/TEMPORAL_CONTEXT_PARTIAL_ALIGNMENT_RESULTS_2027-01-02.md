# Temporal Context-Conditioned Partial Alignment — Synthetic Probe Results

**Date:** 2027-01-02
**Status:** OBSERVED — synthetic benchmark only; not a real-world multimodal result
**Seed:** 20270102
**Trials:** 80 per noise condition
**Source implementation:** scripts/probe_temporal_context_partial_alignment.py
**Tests:** tests/research/test_temporal_context_partial_alignment.py

## 1. Question

Does retaining context-indexed typed/directed relation slices improve partial correspondence when the target set contains unmatched distractors, compared with pooling those relations into one static graph? Separately, does a context-conditioned node profile outperform a partial QAP that sees the same context-indexed relations?

The probe uses 10 source nodes, 12 target nodes (2 unmatched target distractors), 3 contexts and 2 relation channels. It tests edge noise at 0%, 10% and 20%. Each noise condition contains 80 trials with paired method comparisons.

## 2. Results

| Edge noise | Context profile | Context-aware partial QAP | Static pooled partial QAP | Context QAP − static QAP (paired mean; 95% CI) |
|---:|---:|---:|---:|---:|
| 0% | 0.9863 [0.9763, 0.9950] | 1.0000 [1.0000, 1.0000] | 1.0000 [1.0000, 1.0000] | 0.0000 [0.0000, 0.0000] |
| 10% | 0.9262 [0.8988, 0.9513] | 0.9988 [0.9963, 1.0000] | 0.9962 [0.9913, 1.0000] | 0.0025 [0.0000, 0.0063] |
| 20% | 0.8287 [0.7950, 0.8625] | 0.9938 [0.9888, 0.9988] | 0.9738 [0.9600, 0.9850] | 0.0200 [0.0100, 0.0313] |

The context-profile candidate did not outperform context-aware partial QAP in any condition. Its paired mean differences were -0.01375, -0.07250 and -0.16500 at 0%, 10% and 20% noise; all paired 95% intervals were below zero.

## 3. Interpretation

1. **No profile-algorithm advantage:** the node-level context profile did not beat partial QAP with access to the same context-indexed graph.
2. **Narrow context-retention result:** context-aware partial QAP did not improve on static pooling at 0% or 10% noise under the pre-registered paired-CI rule. At 20% edge noise, its paired improvement was 0.0200 with 95% CI [0.0100, 0.0313].
3. **Scope:** this supports only a narrow synthetic-data claim that preserving context slices can help when relation noise is sufficiently high. It does not show general multimodal semantic alignment, real-event transfer, or a superior matching algorithm.

## 4. Reproducibility and source outputs

- Probe: scripts/probe_temporal_context_partial_alignment.py
- Unit tests: tests/research/test_temporal_context_partial_alignment.py (4 tests)
- Result JSON: data/probe_cross_modal_relational/temporal_context_results.json
- Paired conditions: same trial seed and source/target graph realization for all compared methods.
- Bootstrap: 4,000 resamples for reported 95% intervals.
- Interpretation rule: the lower bound of the paired difference CI must exceed zero to support an advantage.

This result is OBSERVED, not VERIFIED external validity. The result JSON is retained as the machine-readable source for the table.
