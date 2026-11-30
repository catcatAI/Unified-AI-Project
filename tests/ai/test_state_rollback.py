"""Contract tests for opt-in state rollback (Always-On governance half)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ai.core.core_state import CoreState, CoreStateError
from ai.core.state_rollback import HISTORY_DIR, rollback, save_with_history

HASH = "sha256:" + "a" * 64


def _state(version: int, value: float) -> CoreState:
    return CoreState(
        schema_version=1,
        model_kind="gru",
        weights_hash=HASH,
        user_id="u",
        session_id="s",
        born_at="2026-11-30T00:00:00Z",
        last_update="2026-11-30T00:00:00Z",
        ticks=version,
        last_dt_s=0.0,
        state_version=version,
        tensors={"h": np.array([value], dtype=np.float32)},
    )


def test_rollback_returns_previous_state(tmp_path: Path) -> None:
    d = tmp_path / "state"
    save_with_history(_state(1, 1.0), d)
    save_with_history(_state(2, 2.0), d)
    restored = rollback(d)
    assert int(restored.state_version) == 1
    assert float(restored.tensors["h"][0]) == 1.0


def test_rollback_to_named_version(tmp_path: Path) -> None:
    d = tmp_path / "state"
    for v in (1, 2, 3):
        save_with_history(_state(v, float(v)), d)
    restored = rollback(d, to_version=2)
    assert int(restored.state_version) == 2
    assert float(restored.tensors["h"][0]) == 2.0


def test_keep_bounds_history(tmp_path: Path) -> None:
    d = tmp_path / "state"
    for v in (1, 2, 3, 4):
        save_with_history(_state(v, float(v)), d, keep=2)
    index = json.loads((d / HISTORY_DIR / "index.json").read_text())
    # Each save snapshots the CURRENT state BEFORE overwriting it. After four
    # saves, the snapshots are v1..v3; keep=2 retains the two newest = [2, 3].
    assert index["versions"] == [2, 3]


def test_no_history_refuses(tmp_path: Path) -> None:
    d = tmp_path / "state"
    save_with_history(_state(1, 1.0), d)  # first save has nothing to snapshot
    with pytest.raises(CoreStateError):
        rollback(d)


def test_unknown_version_refuses(tmp_path: Path) -> None:
    d = tmp_path / "state"
    save_with_history(_state(1, 1.0), d)
    save_with_history(_state(2, 2.0), d)
    with pytest.raises(CoreStateError):
        rollback(d, to_version=99)


def test_corrupt_snapshot_refuses(tmp_path: Path) -> None:
    d = tmp_path / "state"
    save_with_history(_state(1, 1.0), d)
    save_with_history(_state(2, 2.0), d)
    snap = d / HISTORY_DIR / "v1"
    (snap / "meta.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(CoreStateError):
        rollback(d)


def test_rollback_checks_weights_hash(tmp_path: Path) -> None:
    d = tmp_path / "state"
    save_with_history(_state(1, 1.0), d)
    save_with_history(_state(2, 2.0), d)
    with pytest.raises(CoreStateError):
        rollback(d, expected_weights_hash="sha256:" + "0" * 64)


def test_normal_save_contract_unchanged(tmp_path: Path) -> None:
    d = tmp_path / "plain"
    _state(1, 1.0).save(d)
    assert sorted(p.name for p in d.iterdir()) == ["meta.json", "tensors.npz"]
