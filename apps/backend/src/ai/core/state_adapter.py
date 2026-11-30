# =============================================================================
# ANGELA-MATRIX: [L3] [βγδ] [B] [L2-L3]
# LAYER: state-container
# =============================================================================
"""Canonical u-state -> Native state serialization (SSCE experiment B baseline).

HONEST SCOPE: this is a DETERMINISTIC SERIALIZATION format, not neural learning.
It tests whether the CONTAINER (not the model) can carry an individual's state
across different native tensor shapes / weights_hash. It does NOT prove a new
model "understands" the old individual's experience.

The vocabulary itself is part of the CONTAINER spec (like a tokenizer), NOT
external memory: a fixed, ordered list of (key, value) pairs shared by all
native formats. A slot vector stores indices into that vocabulary, so decoding
needs no external codebook -- the tensor alone is sufficient.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

from ai.core.core_state import CoreState
from ai.core.ustate import UItem, UState

SLOT_COUNT = 16
SLOT_DIM = 8  # per slot: [has_item, key_idx, value_idx, confidence, ...]


def _universe(items: List[UItem]) -> List[Tuple[str, str]]:
    """Deterministic, sorted vocabulary baked into the container spec."""
    pairs = {(i.key, i.value) for i in items}
    return sorted(pairs)


@dataclass(frozen=True)
class NativeFormat:
    """A (simulated) model's native state format."""

    name: str
    model_kind: str
    weights_hash: str
    dim: int  # >= SLOT_COUNT * SLOT_DIM

    def __post_init__(self) -> None:
        if self.dim < SLOT_COUNT * SLOT_DIM:
            raise ValueError(f"dim {self.dim} < {SLOT_COUNT * SLOT_DIM}")


class UStateAdapter:
    """Encode canonical state into a native tensor and decode it back.

    ``universe`` is the container's shared vocabulary (part of the spec), so
    decode works from the tensor alone -- provenance stays INSIDE the state.
    """

    def __init__(self, fmt: NativeFormat, universe: List[Tuple[str, str]]):
        self.fmt = fmt
        self.universe = list(universe)
        if len(self.universe) > SLOT_COUNT:
            raise ValueError(f"universe {len(self.universe)} exceeds {SLOT_COUNT} slots")
        self._lookup = {pair: idx for idx, pair in enumerate(self.universe)}

    def encode(self, u: UState, user_id: str = "u", session_id: str = "s") -> CoreState:
        h = np.zeros((1, self.fmt.dim), dtype=np.float32)
        items = u.recoverable_items()
        # place each item by its slot index in the container vocabulary
        for item in items:
            idx = self._lookup.get((item.key, item.value))
            if idx is None:
                continue  # unknown pair is not representable in this container spec
            base = idx * SLOT_DIM
            h[0, base + 0] = 1.0  # has_item
            h[0, base + 1] = float(idx)  # key/value pair index
            h[0, base + 2] = item.confidence  # confidence INSIDE state
            h[0, base + 3] = 1.0 if item.user_confirmed else 0.0
            h[0, base + 4] = 1.0 if item.model_inferred else 0.0
            h[0, base + 5] = 1.0 if item.contradiction else 0.0
            h[0, base + 6] = float(item.revision)
        return CoreState(
            schema_version=1,
            model_kind=self.fmt.model_kind,
            weights_hash=self.fmt.weights_hash,
            user_id=user_id,
            session_id=session_id,
            born_at="2026-11-30T00:00:00Z",
            last_update="2026-11-30T00:00:00Z",
            ticks=0,
            last_dt_s=0.0,
            state_version=1,
            tensors={"h": h},
        )

    def decode(self, state: CoreState) -> List[UItem]:
        """Recover canonical items from the tensor ALONE (no external codebook)."""
        if state.model_kind != self.fmt.model_kind:
            raise ValueError("state model_kind does not match this adapter")
        h = np.asarray(state.tensors["h"])[0]
        out: List[UItem] = []
        for idx, (key, value) in enumerate(self.universe):
            base = idx * SLOT_DIM
            if base + 1 >= len(h) or h[base] < 0.5:
                continue
            out.append(
                UItem(
                    key=key,
                    value=value,
                    source="container",  # provenance type preserved via bits below
                    confidence=float(h[base + 2]),
                    user_confirmed=bool(h[base + 3] > 0.5),
                    model_inferred=bool(h[base + 4] > 0.5),
                    contradiction=bool(h[base + 5] > 0.5),
                    revision=int(h[base + 6]),
                )
            )
        return out


__all__ = ["SLOT_COUNT", "SLOT_DIM", "NativeFormat", "UStateAdapter", "_universe"]
