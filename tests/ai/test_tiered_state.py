"""Tiered container: unseen values + cross-format portability (B1 fix)."""

from __future__ import annotations

import json

import pytest
from ai.core import tiered_state
from ai.core.core_state import CoreState
from ai.core.tiered_state import (
    CODEBOOK_FILENAME,
    TieredAdapter,
    TieredFormat,
    TieredStateError,
)
from ai.core.ustate import UItem, UState


def _make_u(unseen: bool = False) -> UState:
    u = UState(identity={"name": "Angela", "role": "butler"})
    u.put("duties", UItem("inventory", "every Friday", source="user", confidence=0.9))
    u.put("commitments", UItem("check_stock", "Fridays", source="user", confidence=0.8))
    if unseen:
        # a value that was NEVER in any prior vocabulary
        u.put("recall", UItem("totally_new_key", "Zorblax-987", source="user", confidence=0.7))
    return u


def test_unseen_value_roundtrips():
    u = _make_u(unseen=True)
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    ad = TieredAdapter(fmt)
    native = ad.encode(u)
    got = {(i.key, i.value) for i in ad.decode(native)}
    assert ("totally_new_key", "Zorblax-987") in got


def test_cross_format_portability():
    u = _make_u(unseen=True)
    fa = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    fb = TieredFormat("b", "ssm", "sha256:" + "b" * 64, 320)  # different dim + hash
    # same container spec/codebook registered from the same u-state
    aa, ab = TieredAdapter(fa, u.recoverable_items()), TieredAdapter(fb, u.recoverable_items())
    ga = {(i.key, i.value) for i in aa.decode(aa.encode(u))}
    gb = {(i.key, i.value) for i in ab.decode(ab.encode(u))}
    expected = {(i.key, i.value) for i in u.recoverable_items()}
    assert ga == gb == expected


def test_provenance_survives():
    u = _make_u()
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    ad = TieredAdapter(fmt, u.recoverable_items())
    got = {i.key: i for i in ad.decode(ad.encode(u))}
    assert abs(got["inventory"].confidence - 0.9) < 1e-6


def test_dropped_beyond_fine_are_compressed_not_lost_error():
    u = _make_u()
    for n in range(20):
        u.put("recall", UItem(f"k{n}", f"v{n}", source="inferred", confidence=0.5))
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    ad = TieredAdapter(fmt, u.recoverable_items())
    native = ad.encode(u)  # must not raise; older items go to compressed region
    assert isinstance(native, CoreState)
    assert float(native.tensors["h"][0, 16 * 8 :].sum()) > 0


def test_compressed_tier_is_readable_and_flagged():
    """The second tier used to be write-only: decode scanned fine slots only."""
    u = _make_u()
    for n in range(20):
        u.put("recall", UItem(f"k{n}", f"v{n}", source="inferred", confidence=0.5))
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    ad = TieredAdapter(fmt, u.recoverable_items())
    items = ad.decode(ad.encode(u))
    compressed = [i for i in items if i.source == "container:compressed"]
    assert compressed, "compressed tier produced no readable item"
    assert all(i.model_inferred for i in compressed)
    # lossy by design: never asserted with full confidence
    assert all(i.confidence < 1.0 for i in compressed)
    keys = {i.key for i in items}
    assert {"k0", "k19"} <= keys


def test_equal_sets_encode_identically_regardless_of_insertion_order():
    """Placement used to follow list order, so two equal states differed."""
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    forward, backward = _make_u(), _make_u()
    for n in range(12):
        forward.put("recall", UItem(f"k{n}", f"v{n}", source="inferred", confidence=0.5))
    for n in reversed(range(12)):
        backward.put("recall", UItem(f"k{n}", f"v{n}", source="inferred", confidence=0.5))
    ad = TieredAdapter(fmt, forward.recoverable_items())
    assert ad.state_digest(ad.encode(forward)) == ad.state_digest(ad.encode(backward))


def _container(fmt, u):
    ad = TieredAdapter(fmt)
    return ad, ad.encode(u)


def test_codebook_travels_with_the_container(tmp_path):
    """A fresh adapter reading the directory must decode exactly (no shared object)."""
    u = _make_u(unseen=True)
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    writer, native = _container(fmt, u)
    writer.save(tmp_path, native)

    reader, loaded = TieredAdapter.open(tmp_path)  # no recoverable list, no shared state
    got = {(i.key, i.value) for i in reader.decode(loaded)}
    assert got == {(i.key, i.value) for i in u.recoverable_items()}
    assert reader.state_digest(loaded) == writer.state_digest(native)


def test_codebook_checksum_rejects_tampering(tmp_path):
    u = _make_u(unseen=True)
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    writer, native = _container(fmt, u)
    writer.save(tmp_path, native)

    payload = json.loads((tmp_path / CODEBOOK_FILENAME).read_text(encoding="utf-8"))
    payload["keys"].append(["injected", 99999])  # checksum no longer matches
    (tmp_path / CODEBOOK_FILENAME).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(TieredStateError, match="checksum"):
        TieredAdapter.open(tmp_path)


def test_missing_codebook_is_an_error(tmp_path):
    u = _make_u()
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    writer, native = _container(fmt, u)
    native.save(tmp_path)  # state only, no codebook
    with pytest.raises(TieredStateError, match="codebook"):
        TieredAdapter.open(tmp_path)


def test_codebook_version_mismatch_refuses_to_decode(tmp_path):
    u = _make_u()
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    writer, native = _container(fmt, u)
    writer.save(tmp_path, native)

    payload = writer.export_codebook()
    payload["codebook_version"] = 99
    with pytest.raises(TieredStateError, match="codebook_version"):
        TieredAdapter.from_codebook(payload)


def test_pair_hash_collision_is_never_silently_resolved(monkeypatch):
    """Two different keys/values on one hash used to decode as each other."""
    monkeypatch.setattr(tiered_state, "_hash_key", lambda key: 1234)
    monkeypatch.setattr(tiered_state, "_hash_value", lambda value: 4321)
    u = UState(identity={"name": "Angela"})
    u.put("duties", UItem("inventory", "every Friday", source="user"))
    u.put("commitments", UItem("check_stock", "Fridays", source="user"))
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    ad = TieredAdapter(fmt, u.recoverable_items())
    native = ad.encode(u)
    with pytest.raises(TieredStateError, match="candidate key"):
        ad.decode(native)
    lenient = ad.decode(native, strict=False)
    assert any(i.source == "container:collision" for i in lenient)
    assert all(i.contradiction for i in lenient if i.source == "container:collision")


def test_unknown_hash_raises_instead_of_inventing_items():
    """A hash the codebook cannot resolve means the codebook did not travel."""
    u = _make_u(unseen=True)
    fmt = TieredFormat("a", "gru", "sha256:" + "a" * 64, 192)
    writer = TieredAdapter(fmt)
    native = writer.encode(u)
    reader = TieredAdapter(fmt)  # empty codebook: nothing resolves
    with pytest.raises(TieredStateError):
        reader.decode(native)
    lenient = reader.decode(native, strict=False)
    assert lenient and all(i.source == "container:unresolved" for i in lenient)
    assert all(i.key.startswith("unknown_") for i in lenient)
