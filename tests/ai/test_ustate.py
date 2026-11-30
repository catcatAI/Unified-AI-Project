"""UState contract tests: model-independent canonical state with governance."""

from __future__ import annotations

from pathlib import Path

from ai.core.ustate import UItem, UState


def _item(key, value, **kw):
    kw.setdefault("source", "user")
    return UItem(key=key, value=value, **kw)


def test_identity_is_model_independent():
    u = UState(identity={"name": "Angela", "role": "butler"})
    assert u.identity["role"] == "butler"


def test_supersede_keeps_old_for_audit():
    u = UState()
    u.put("duties", _item("inventory", "every Monday"))
    new = u.active("duties")[0].supersede("every Friday", "user", 0.9)
    u.put("duties", new)
    assert u.active("duties")[0].value == "every Friday"
    assert u.duties[0].superseded is True
    assert u.duties[0].value == "every Monday"


def test_contradiction_flag():
    u = UState()
    u.put("recall", _item("pet", "cat"))
    assert u.contradict("recall", "pet") is True
    assert u.active("recall")[0].contradiction is True


def test_recoverable_requires_provenance():
    u = UState()
    u.put("recall", _item("x", "y", source="", confidence=1.0))
    u.put("duties", _item("d", "v", source="user", confidence=0.8))
    rec = u.recoverable_items()
    assert len(rec) == 1 and rec[0].key == "d"


def test_roundtrip(tmp_path: Path):
    u = UState(identity={"name": "Angela"})
    u.put("commitments", _item("c", "check stock", confidence=0.7))
    p = tmp_path / "u.json"
    u.save(p)
    back = UState.load(p)
    assert back.identity["name"] == "Angela"
    assert back.commitments[0].confidence == 0.7


def test_put_replaces_same_key():
    u = UState()
    u.put("duties", _item("a", "1"))
    u.put("duties", _item("a", "2"))
    assert len(u.active("duties")) == 1
    assert u.active("duties")[0].value == "2"
