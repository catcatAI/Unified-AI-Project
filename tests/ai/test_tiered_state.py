"""Tiered container: unseen values + cross-format portability (B1 fix)."""

from __future__ import annotations

from ai.core.core_state import CoreState
from ai.core.tiered_state import TieredAdapter, TieredFormat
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
