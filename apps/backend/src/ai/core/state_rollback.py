# =============================================================================
# ANGELA-MATRIX: [L3] [βγδ] [B] [L2-L3]
# =============================================================================
"""Opt-in rollback for persisted core state (Always-On Agents governance).

``CoreState.save`` writes exactly two files and MUST stay that way (contract
test). This module adds recoverability WITHOUT changing that contract:

  save_with_history(state, directory, keep=3)
      - atomically snapshot the CURRENT valid state (if any) into
        directory/history/v<state_version>.<...> BEFORE the new save overwrites
      - then call the normal state.save(directory)
  rollback(directory, to_version=None, expected_weights_hash=None)
      - load the latest valid snapshot (or a named version), verifying the
        same checksum/weights rules as CoreState.load
      - NEVER silently reset: a missing/corrupt history entry is refused

This is the "recoverability / rollback" half of the six Always-On governance
axes; the other half (provenance/confidence/contradiction) belongs to u-state.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Optional

from ai.core.core_state import (
    CoreState,
    CoreStateError,
    META_FILENAME,
    TENSORS_FILENAME,
)

HISTORY_DIR = "history"
INDEX_FILE = "index.json"


def _atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _history_index(directory: Path) -> dict:
    path = directory / HISTORY_DIR / INDEX_FILE
    if not path.is_file():
        return {"versions": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"versions": []}
    except (OSError, ValueError):
        return {"versions": []}


def _write_index(directory: Path, versions: list) -> None:
    target = directory / HISTORY_DIR / INDEX_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"versions": versions}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(tmp, target)


def save_with_history(
    state: CoreState, directory: os.PathLike[str] | str, *, keep: int = 3
) -> Path:
    """Keep the current state as a snapshot, then save normally.

    The snapshot is taken BEFORE overwriting so rollback can return to the
    previous state. ``keep`` bounds disk growth (oldest dropped first).
    """
    target = Path(directory)
    if keep < 1:
        raise ValueError("keep must be >= 1")
    if (target / META_FILENAME).is_file() and (target / TENSORS_FILENAME).is_file():
        try:
            current = CoreState.load(target)
        except CoreStateError:
            current = None  # a corrupt current state is NOT a valid snapshot
        if current is not None:
            version = int(current.state_version)
            snap_dir = target / HISTORY_DIR / f"v{version}"
            snap_dir.mkdir(parents=True, exist_ok=True)
            _atomic_copy(target / META_FILENAME, snap_dir / META_FILENAME)
            _atomic_copy(target / TENSORS_FILENAME, snap_dir / TENSORS_FILENAME)
            index = _history_index(target)
            versions = [v for v in index.get("versions", []) if v != version]
            versions.append(version)
            versions = sorted(versions)[-keep:]
            _write_index(target, versions)
    return state.save(target)


def rollback(
    directory: os.PathLike[str] | str,
    *,
    to_version: Optional[int] = None,
    expected_weights_hash: Optional[str] = None,
) -> CoreState:
    """Restore a previously snapshotted state; refuse if unavailable/corrupt."""
    target = Path(directory)
    index = _history_index(target).get("versions", [])
    if not index:
        raise CoreStateError("no rollback history for this state")
    if to_version is None:
        chosen = int(index[-1])
    else:
        if int(to_version) not in [int(v) for v in index]:
            raise CoreStateError(f"version {to_version} is not in rollback history")
        chosen = int(to_version)
    snap = target / HISTORY_DIR / f"v{chosen}"
    return CoreState.load(
        snap,
        expected_weights_hash=expected_weights_hash,
    )


__all__ = ["save_with_history", "rollback", "HISTORY_DIR", "INDEX_FILE"]
