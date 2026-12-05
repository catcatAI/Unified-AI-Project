# =============================================================================
# ANGELA-MATRIX: L4 [βγ] [A] [L2]
# =============================================================================
"""Recall selectivity: a learned record may only answer questions it matches.

``_retrieval_targets`` originally merged every record whose input set overlapped
the query at all, so a question sharing only generic concepts with several
records returned all of their objects. The frozen protocol
(``scripts/run_learning_causal_protocol.py``) measured that as 15/15 leakage on
relation-distractor and untrained-subject questions.

The fix has two halves, both pinned here:

* a record remembers the concepts learning had to grow — its subject/relation
  identity — and may answer only when the query carries all of them;
* records without stored identity (batch path, legacy checkpoints) fall back to
  requiring at least two informative concepts of overlap.

The single-record store is the hard case: with one record there is no
cross-record statistic to filter on, so identity has to come from the record
itself. It used to leak; these tests require it not to.
"""

from __future__ import annotations

import json

import pytest
from ai.garden.garden_engine import GARDENEngine

FACTS = (
    ("Vantrel 的首都是 Osmira。", "Osmira"),
    ("Brellmoor 的語言是 Kestrel。", "Kestrel"),
    ("Dunwold 的貨幣是 Orrin。", "Orrin"),
)


def _build(facts=FACTS) -> GARDENEngine:
    engine = GARDENEngine(compatibility_mode=True)
    engine.load_presets()
    for statement, obj in facts:
        engine.learn_from_interaction(statement, obj)
    return engine


@pytest.fixture()
def single_record_engine() -> GARDENEngine:
    return _build(FACTS[:1])


@pytest.fixture()
def taught_engine() -> GARDENEngine:
    return _build()


def test_taught_fact_is_recalled(taught_engine: GARDENEngine) -> None:
    answer = taught_engine.process("Vantrel 的首都是哪裡？")
    assert "osmira" in answer.lower(), f"taught object missing from {answer!r}"


def test_single_record_recalls_the_taught_fact(single_record_engine: GARDENEngine) -> None:
    answer = single_record_engine.process("Vantrel 的首都是哪裡？")
    assert "osmira" in answer.lower(), f"taught object missing from {answer!r}"


def test_single_record_recalls_a_paraphrase(single_record_engine: GARDENEngine) -> None:
    answer = single_record_engine.process("Vantrel 的首都叫做什麼？")
    assert "osmira" in answer.lower(), f"paraphrase lost the taught object: {answer!r}"


def test_single_record_does_not_answer_an_unseen_subject(
    single_record_engine: GARDENEngine,
) -> None:
    answer = single_record_engine.process("Zephyria 的首都是哪裡？")
    assert "osmira" not in answer.lower(), f"leaked Osmira into {answer!r}"


def test_single_record_does_not_answer_a_different_relation(
    single_record_engine: GARDENEngine,
) -> None:
    """Same subject, different relation: the relation key is reached by the
    dictionary's similarity path (0.353), so key presence alone must not be
    enough — the question has to carry surface evidence for the relation."""
    answer = single_record_engine.process("Vantrel 的語言是什麼？")
    assert "osmira" not in answer.lower(), f"leaked Osmira into {answer!r}"


def test_relation_surface_evidence_is_not_key_presence(
    single_record_engine: GARDENEngine,
) -> None:
    """The distractor really does reach the record's relation key."""
    keys = single_record_engine.dictionary.encode("Vantrel 的語言是什麼？")
    assert "l2" in keys, "the encoder no longer reaches the relation key; test is stale"
    assert (
        single_record_engine._retrieval_targets(keys, text="Vantrel 的語言是什麼？") == {}
    ), "key presence alone was accepted as evidence"
    assert single_record_engine._retrieval_targets(
        keys, text="Vantrel 的首都叫做什麼？"
    ), "the same keys must still retrieve when the relation is reworded"


def test_relation_distractor_retrieves_nothing(taught_engine: GARDENEngine) -> None:
    keys = taught_engine.dictionary.encode("Vantrel 的語言是什麼？")
    assert (
        taught_engine._retrieval_targets(keys) == {}
    ), "a different relation still matched a record"


def test_untrained_subject_retrieves_nothing(taught_engine: GARDENEngine) -> None:
    keys = taught_engine.dictionary.encode("Zephyria 的首都是哪裡？")
    assert taught_engine._retrieval_targets(keys) == {}, "an unseen subject still matched a record"


def test_identity_survives_a_checkpoint_round_trip(tmp_path) -> None:
    """Selectivity must be persisted, not rebuilt by luck on load."""
    engine = _build(FACTS[:1])
    engine.save(str(tmp_path / "ck"))
    reloaded = GARDENEngine(compatibility_mode=True)
    reloaded.load(str(tmp_path / "ck"))

    assert reloaded.process("Vantrel 的首都是哪裡？").lower().find("osmira") >= 0
    leaked = reloaded.process("Zephyria 的首都是哪裡？")
    assert "osmira" not in leaked.lower(), f"checkpoint reload lost selectivity: {leaked!r}"
    wrong_relation = reloaded.process("Vantrel 的語言是什麼？")
    assert (
        "osmira" not in wrong_relation.lower()
    ), f"checkpoint reload lost relation identity: {wrong_relation!r}"


def test_legacy_checkpoint_without_spans_keeps_key_rule(tmp_path) -> None:
    """A checkpoint written before relation spans still recalls the fact."""
    engine = _build(FACTS[:1])
    engine.save(str(tmp_path / "ck"))
    meta_path = tmp_path / "ck" / "engine_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.pop("learned_identifying_spans")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    reloaded = GARDENEngine(compatibility_mode=True)
    reloaded.load(str(tmp_path / "ck"))
    assert "osmira" in reloaded.process("Vantrel 的首都是哪裡？").lower()
    assert "osmira" in reloaded.process("Vantrel 的首都叫做什麼？").lower()
