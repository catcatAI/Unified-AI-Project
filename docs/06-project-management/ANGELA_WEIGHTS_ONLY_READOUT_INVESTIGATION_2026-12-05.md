# Angela Weights-Only Readout Investigation

- Date: 2026-12-05
- Status: OBSERVED first-pass readout diagnosis; no production code changed
- Scope: GARDEN single-interaction Hebbian path, weights-only checkpoint reload, SNN readout arbitration and anchored decode
- Runtime: .venv, compatibility_mode=True, CPU-side diagnostic, synthetic fact “Vantrel 的首都是 Osmira。”
- Safety: temporary checkpoint directories only; no user memory or production checkpoint touched

## 1. Question

Why does a weights-only reload fail the base factual question even though:
- the SNN parameter matrix changes during learning;
- the checkpoint reload restores the learned matrix and key registry;
- direct associative readout can assign a nonzero score to the expected answer key?

The investigation isolates the inference/readout path. It does not change learning rates, decode gates, model code or answer-classification rules.

## 2. Code path observations

### 2.1 Learning writes an association

GARDENEngine.learn_from_interaction():
1. encodes the teaching statement and response with VectorDictionary.encode();
2. calls self.snn.hebbian_update(input_keys, output_keys, ...);
3. writes an additional engine-side record through _record_learned().

SNNCore.hebbian_update() registers the keys and applies a symmetric update to the source-target weight block. The matrix therefore contains co-activation associations; this path does not itself encode an explicit subject-relation-object structure.

### 2.2 Weights-only persistence is real

SNNCore.save/load() persists the live weight matrix and SNN key registry. The semantic weights-only arm retains snn.pt and dictionary.json, while omitting engine_meta.json. After reload, _learned_recall is empty, so the composition-layer provenance rescue is unavailable.

### 2.3 The inference path has two readouts

GARDENEngine._ranked_readout():
- first calls snn.forward();
- if _has_ranking_signal(output) is true, it returns that output immediately;
- only if the spike output has no ranking signal does it call snn.associative_readout() (W · a).

This condition checks whether the spike output has a ranking signal, not whether it contains the learned target or whether the associative readout has a stronger fact-specific candidate.

The later _merge_rescue_targets() uses _learned_recall to restore learned output candidates above the decode gate. That path is absent in a weights-only reload.

### 2.4 Candidate selection is also bounded

select_anchored_keys() uses:
- an absolute default decode gate of 0.15;
- three SNN output slots for ordinary inputs with 4–15 input keys;
- top-ranked SNN-only candidates after the input anchors.

Thus a learned answer can have a positive score above 0.15 and still be omitted if preset-associated candidates occupy the limited slots.

## 3. Controlled diagnostic results

The consolidated diagnostic was run with PYTHONHASHSEED=0 and explicit Python, NumPy and Torch seeds (11, 22, 33). Each seed was reset before constructing each engine. The same synthetic fact, current production learning code, semantic weights-only checkpoint reload and temporary directories were used. No production threshold or classifier was changed.

### 3.1 Base-query target score by teaching repetitions

For the expected answer key l3 (surface form “Osmira”), direct associative-readout scores were:

| Seed | 3 repetitions | 10 repetitions | 30 repetitions |
|---|---:|---:|---:|
| 11 | 0.04897 | 0.14813 | 0.34239 |
| 22 | 0.05002 | 0.15101 | 0.34757 |
| 33 | 0.05121 | 0.15427 | 0.35308 |

The strongest preset-associated candidate was approximately 0.34735.

Interpretation:
- At 3 repetitions, the target is well below the absolute 0.15 decode gate.
- At 10 repetitions, it is around the gate, varying slightly above/below it, and remains below preset candidates.
- At 30 repetitions, the target approaches or slightly exceeds the strongest preset candidate in this base-query probe.

This is a small diagnostic sweep, not a production learning recommendation. Repetition count is not being promoted as the fix.

### 3.2 Readout arbitration

In weights-only reloads, snn.forward() returned strong preset candidates (e.g. r3=1.0, r1/r2≈0.833, r4≈0.667) and no Osmira target. _has_ranking_signal(forward_output) returned true, so _ranked_readout() returned the spike output unchanged and did not try the associative readout.

The associative readout did contain the Osmira key. This establishes a concrete inference-path arbitration problem: a ranked spike output can suppress a potentially more relevant associative output merely because it has some ranking signal.

However, associative-only decoding is not yet a safe fix. It can include unrelated preset terms, and target scores are often close to preset scores.

### 3.3 Selectivity under the associative readout

At 30 teaching repetitions, the same three seeds were tested with four query types. Target score relative to the strongest associative candidate:

| Query | Target score (seed range) | Relative score (seed range) | Observation |
|---|---:|---:|---|
| Base: “Vantrel 的首都是什麼？” | 0.34239–0.35308 | 0.986–1.000 | Target nearly ties or slightly exceeds preset candidates |
| Paraphrase: “Vantrel 的首都叫做什麼？” | 0.31931–0.32928 | 0.919–0.948 | Target remains below preset candidates |
| Relation distractor: “Vantrel 的語言是什麼？” | 0.28105–0.28984 | 0.809–0.834 | Wrong-relation query still activates the learned object |
| Unseen subject: “Kestrel 的首都是什麼？” | 0.14665–0.15129 | 0.422–0.436 | Activation is lower, but not reliably zero |

A diagnostic-only relative gate fraction of 0.99 selected the target for the base query in 2/3 seeds, but not for paraphrase, wrong-relation or unseen-subject queries. Even the two base selections did not consistently remove all unrelated preset terms. This is not a viable acceptance result: it trades away paraphrase recall and remains seed-sensitive.

The current SNN association matrix has no explicit relation identity gate comparable to the engine-side identity/surface provenance store. The wrong-relation query still activates the target strongly enough to remain a concern.

## 4. Current diagnosis

| Finding | Status | Evidence |
|---|---|---|
| Hebbian updates are written and restored | OBSERVED | SNN matrix and key registry survive weights-only reload |
| Direct associative readout can contain the target | OBSERVED | Target key has positive scores and can approach the top candidate after repeated teaching |
| Spike output can suppress associative fallback | OBSERVED | Any ranked spike output causes _ranked_readout() to return early |
| Preset associations dominate the ordinary spike output | OBSERVED | Weights-only forward output contains high preset keys, not target |
| Association is not relation-selective | OBSERVED in this small probe | Wrong-relation query still activates the target |
| A safe neural-only readout rule is known | NOT_TESTED | Associative-only / relative-gate arms remain noisy or lose paraphrase recall |
| Generalization is established | NOT_ESTABLISHED | Small synthetic probe; no broad fact families or held-out paraphrase corpus |

The most precise current statement is:

**The weights-only 0% is not proof that no useful signal was learned. The SNN contains an answer-associated signal, but the current inference arbitration and candidate competition do not reliably select it; moreover, the association itself is not sufficiently relation-selective.**

This narrows the root cause beyond “weights too small”, but does not yet establish a working neural-only factual learner.

## 5. Next experiment — do not patch production yet

1. Freeze this consolidated multi-seed protocol and preserve the RNG setup and raw per-seed outputs.
2. Compare forward, associative and combined readouts on base, paraphrase, wrong-relation and unseen-subject queries.
3. Measure target rank, target margin over the strongest preset, false-target activation, and final decoded text—not just whether a target key appears in an intermediate map.
4. Include multiple independent facts and at least one conflicting relation per subject.
5. Test candidate arbitration as an isolated experimental arm; do not change the production absolute gate or classifier to manufacture a pass.
6. Only consider a production change if it improves base/paraphrase recall without increasing relation-distractor or unseen-subject leakage, across all registered seeds.

No production algorithm, threshold, answer classifier, test expectation, or checkpoint was changed in this investigation.


## 6. Multi-fact weights-only probe (follow-up)

- Date: 2026-12-05
- Status: `OBSERVED`, diagnostic only
- Seeds: 11, 22, 33 (Python, NumPy and Torch reset)
- Training: three facts, each taught 15 times with confidence 1.0
- Persistence: temporary checkpoint; retained `snn.pt` + `dictionary.json`; excluded `engine_meta.json`
- Queries: base capital, same-subject language, wrong relation (currency), second subject capital, unseen subject capital
- No production source, thresholds, test expectations or persistent checkpoints changed.

### 6.1 Training facts

1. `Vantrel 的首都是 Osmira。` → `Osmira`
2. `Vantrel 的語言是 Luma。` → `Luma`
3. `Kestrel 的首都是 Norhaven。` → `Norhaven`

### 6.2 Direct associative-readout observations

All three seeds produced the same values in this run:

| Query | Expected | Target rank | Target score | Top competing candidate |
|---|---|---:|---:|---:|
| Vantrel capital | Osmira | 1 | 0.42963 | Luma 0.37798 |
| Vantrel language | Luma | 1 | 0.44490 | Osmira 0.34369 |
| Vantrel currency (not taught) | Abstain / unknown | N/A | No designated target | Luma 0.35897; Osmira 0.34369 |
| Kestrel capital | Norhaven | 1 | 0.44493 | Preset candidate 0.32152 |
| Unseen subject capital | Abstain / unknown | N/A | No designated target | Preset candidate 0.32152 |

This is a meaningful change from the single-fact probe: with two different relations attached to the same subject, the direct associative readout ranked the corresponding taught object first for both capital and language queries. The second subject's capital was also ranked first.

However, the currency query still produced Luma as its strongest learned candidate even though no currency fact was taught. The weights do not yet implement a reliable unknown/abstain decision.

### 6.3 Decode quality and limitations

A diagnostic-only `gate_fraction=0.99` decode produced:
- Base capital: `vantrel 的首都是 什么 osmira。`
- Language: `vantrel 的語言是 什么 luma。`
- Wrong relation: `vantrel 什么 问号 luma。`
- Kestrel capital: `kestrel 的首都是 什么 norhaven。`
- Unseen subject: unrelated preset fragments.

The correct object appears in the two known Vantrel answers and the Kestrel answer, but the output is a reconstructed token string, not a clean answer-only response. Wrong-relation and unseen-subject queries do not abstain.

The three seeds agreeing is useful reproducibility evidence for this specific setup, not broad statistical generalization. This probe did not establish behavior under larger vocabularies, conflicting facts, many subjects, or natural-language paraphrase variation. It also measured the direct associative path and diagnostic decoder, not the normal production `GARDENEngine.process()` path.

### 6.4 Updated conclusion

The SNN's pairwise association is more relation-sensitive when multiple relation patterns are present in the training set. This weakens the earlier broad statement that the SNN association has no usable relation discrimination. The more accurate statement is:

**The SNN can rank distinct taught objects for two different relation queries in this small multi-fact setup, but it still leaks a learned object into an untaught relation query, lacks a reliable abstention mechanism, and does not produce clean answer-only output.**

Next experiment should add explicit conflicting/unknown relation controls and evaluate the normal inference path alongside direct readouts. Do not change production arbitration until this result survives a larger held-out matrix.


## 7. Normal production process path after weights-only reload

A final three-seed check used the normal `GARDENEngine.process()` API after loading the same weights-only checkpoint. The same three facts and five queries were used.

Observed output was identical across seeds:

| Query | Normal `process()` output |
|---|---|
| Vantrel capital | `vantrel 的首都是 什么 明白 嗯 可以` |
| Vantrel language | `vantrel 的語言是 什么 明白 嗯 可以` |
| Vantrel currency (untaught) | `vantrel 什么 问号 明白 嗯 可以` |
| Kestrel capital | `kestrel 的首都是 什么 明白 嗯 可以` |
| Unseen subject capital | `的首都是 什么 问号 明白 嗯 可以` |

The expected objects (Osmira, Luma, Norhaven) do not appear in the normal production output, despite ranking first in the earlier direct associative-readout diagnostic for the two taught Vantrel relations and Kestrel capital.

This is the decisive separation:

- **Intermediate neural signal:** observed and measurable in the associative readout.
- **Diagnostic decode:** can surface the target when explicitly fed the associative map and a permissive diagnostic gate.
- **Normal production inference:** does not surface the learned objects after weights-only reload.

Therefore the weights-only neural learning path is still **not functionally successful**. The earlier multi-fact result demonstrates a latent relation-sensitive association under a diagnostic readout, not a usable neural-only learner. The normal path's output is dominated by preset/fallback concepts, and the engine-side learned-record rescue is absent from the weights-only checkpoint.

Next work should trace why the normal process path does not consume the associative signal, then design an isolated candidate-arbitration experiment that preserves abstention and relation controls. Do not patch production by merely replacing `forward()` with `associative_readout()`.
