"""SSCE experiment-B baseline: canonical state portable across native formats."""

from __future__ import annotations

from ai.core.core_state import CoreState
from ai.core.state_adapter import NativeFormat, UStateAdapter, _universe
from ai.core.ustate import UItem, UState


def _u() -> UState:
    u = UState(identity={"name": "Angela"})
    u.put(
        "duties",
        UItem("inventory", "every Friday", source="user", confidence=0.9, user_confirmed=True),
    )
    u.put("commitments", UItem("check_stock", "Fridays", source="user", confidence=0.8, revision=2))
    u.put(
        "recall",
        UItem(
            "pet", "cat", source="inferred", confidence=0.5, model_inferred=True, contradiction=True
        ),
    )
    return u


def test_roundtrip_same_format():
    u = _u()
    universe = _universe(u.recoverable_items())
    fmt = NativeFormat("gru", "gru", "sha256:" + "a" * 64, 128)
    adapter = UStateAdapter(fmt, universe)
    native = adapter.encode(u)
    got = adapter.decode(native)
    assert {(i.key, i.value) for i in got} == {(i.key, i.value) for i in u.recoverable_items()}


def test_cross_native_format_decodes_same_individual():
    u = _u()
    universe = _universe(u.recoverable_items())
    fmt_a = NativeFormat("gru", "gru", "sha256:" + "a" * 64, 128)
    fmt_b = NativeFormat("other", "ssm", "sha256:" + "b" * 64, 256)  # different shape + hash
    got_a = {
        (i.key, i.value)
        for i in UStateAdapter(fmt_a, universe).decode(UStateAdapter(fmt_a, universe).encode(u))
    }
    got_b = {
        (i.key, i.value)
        for i in UStateAdapter(fmt_b, universe).decode(UStateAdapter(fmt_b, universe).encode(u))
    }
    assert got_a == got_b == {(i.key, i.value) for i in u.recoverable_items()}


def test_provenance_bits_survive_tensor():
    u = _u()
    universe = _universe(u.recoverable_items())
    fmt = NativeFormat("gru", "gru", "sha256:" + "c" * 64, 128)
    adapter = UStateAdapter(fmt, universe)
    got = {i.key: i for i in adapter.decode(adapter.encode(u))}
    assert abs(got["inventory"].confidence - 0.9) < 1e-6
    assert got["inventory"].user_confirmed is True
    assert got["pet"].model_inferred is True
    assert got["pet"].contradiction is True
    assert got["check_stock"].revision == 2


def test_wrong_format_refuses():
    u = _u()
    universe = _universe(u.recoverable_items())
    a = UStateAdapter(NativeFormat("a", "gru", "sha256:" + "a" * 64, 128), universe)
    b = UStateAdapter(NativeFormat("b", "ssm", "sha256:" + "b" * 64, 128), universe)
    native = a.encode(u)
    try:
        b.decode(native)
    except ValueError:
        return
    raise AssertionError("cross-format decode must refuse a mismatched model_kind")


def test_tensor_alone_is_sufficient():
    """Decode uses only the CoreState tensor, not the original UState object."""
    u = _u()
    universe = _universe(u.recoverable_items())
    adapter = UStateAdapter(NativeFormat("g", "gru", "sha256:" + "d" * 64, 128), universe)
    native = adapter.encode(u)
    assert "h" in native.tensors
    # Reconstruct a fresh CoreState from just the serialized tensors
    bare = CoreState(
        schema_version=native.schema_version,
        model_kind=native.model_kind,
        weights_hash=native.weights_hash,
        user_id=native.user_id,
        session_id=native.session_id,
        born_at=native.born_at,
        last_update=native.last_update,
        ticks=native.ticks,
        last_dt_s=native.last_dt_s,
        state_version=native.state_version,
        tensors=dict(native.tensors),
    )
    assert len(adapter.decode(bare)) == 3
