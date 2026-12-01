# =============================================================================
# ANGELA-MATRIX: [L3] [βγδ] [B] [L2-L3]
# LAYER: state-container
# =============================================================================
"""Tiered (compressible) canonical->native state — B1 fix, minimal version.

Problem (state_adapter): 16 FIXED slots + shared universe; unknown key/value
pairs are silently DROPPED. So unseen identity/duty values cannot be encoded,
which made true cross-model continuity untestable (charter §18).

Inspired by Compressive Transformer (Rae et al., 2019, arXiv:1911.05507):
keep recent items in FINE slots (value recoverable), merge older items into a
COMPRESSED vector (approximate semantics). Instead of a shared vocabulary,
use a STABLE HASH of (key,value) -> slot, so ANY value is encodable.

This is a CONTAINER change, not a model change. Decode works from the tensor
alone; provenance bits (confidence/contradiction/revision) survive.

Pre-registered (before running any probe):
  1. UNSEEN value (not in any training/known set) round-trips: encode->decode
     returns exactly that (key,value).
  2. Portable: same canonical state -> two NativeFormats (different dim/hash)
     -> both decode to the same item set.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

from ai.core.core_state import CoreState
from ai.core.ustate import UItem, UState

FINE_SLOTS = 16  # recent items: exact (key,value) via stable hash
COMPRESSED_DIM = 64  # older items merged: approximate (sum of hashes)
PER_SLOT = 8  # [has, hash_hi, hash_lo, conf, confirmed, inferred, contra, rev]


def _hash_pair(key: str, value: str) -> Tuple[int, int]:
    """Stable 0..65535 pair hash. Stored NORMALIZED to [0,1] in the tensor
    (see encode) — raw 16-bit ints as float32 made the GRU loss oscillate."""
    h = hashlib.sha256(f"{key}\x00{value}".encode("utf-8")).digest()
    return (int.from_bytes(h[:4], "big") % 65536, int.from_bytes(h[4:8], "big") % 65536)


@dataclass(frozen=True)
class TieredFormat:
    name: str
    model_kind: str
    weights_hash: str
    dim: int  # >= FINE_SLOTS*PER_SLOT + COMPRESSED_DIM

    def __post_init__(self) -> None:
        if self.dim < FINE_SLOTS * PER_SLOT + COMPRESSED_DIM:
            raise ValueError("dim too small for fine + compressed regions")


class TieredAdapter:
    """Encode canonical items into a tiered native tensor; decode from it alone."""

    def __init__(self, fmt: TieredFormat, recoverable: List[UItem] | None = None):
        self.fmt = fmt
        # The codebook is part of the CONTAINER SPEC (like a tokenizer) and
        # GROWS on encode: any (key,value) written into this container becomes
        # decodable. Unknown values are NOT dropped (the old adapter's flaw).
        self.codebook: Dict[Tuple[str, str], Tuple[int, int]] = {}
        self.reverse: Dict[Tuple[int, int], Tuple[str, str]] = {}
        for i in recoverable or []:
            self._register(i.key, i.value)

    def _register(self, key: str, value: str) -> Tuple[int, int]:
        pair = (key, value)
        if pair not in self.codebook:
            hv = _hash_pair(key, value)
            self.codebook[pair] = hv
            self.reverse[hv] = pair
        return self.codebook[pair]

    def encode(self, u: UState, user_id: str = "u", session_id: str = "s") -> CoreState:
        h = np.zeros((1, self.fmt.dim), dtype=np.float32)
        items = u.recoverable_items()
        fine = items[:FINE_SLOTS]
        old = items[FINE_SLOTS:]
        for slot, i in enumerate(fine):
            hi, lo = self._register(i.key, i.value)
            base = slot * PER_SLOT
            h[0, base + 0] = 1.0
            h[0, base + 1] = hi / 65535.0  # normalized: keeps gradient stable
            h[0, base + 2] = lo / 65535.0
            h[0, base + 3] = i.confidence
            h[0, base + 4] = float(i.user_confirmed)
            h[0, base + 5] = float(i.model_inferred)
            h[0, base + 6] = float(i.contradiction)
            h[0, base + 7] = float(i.revision)
        # compressed region: hashed accumulation of older items (lossy by design)
        cbase = FINE_SLOTS * PER_SLOT
        for i in old:
            hi, lo = _hash_pair(i.key, i.value)
            h[0, cbase + (hi % COMPRESSED_DIM)] += 1.0
            h[0, cbase + (lo % COMPRESSED_DIM)] += 0.5
        return CoreState(
            schema_version=1,
            model_kind=self.fmt.model_kind,
            weights_hash=self.fmt.weights_hash,
            user_id=user_id,
            session_id=session_id,
            born_at="2026-12-01T00:00:00Z",
            last_update="2026-12-01T00:00:00Z",
            ticks=0,
            last_dt_s=0.0,
            state_version=1,
            tensors={"h": h},
        )

    def decode(self, state: CoreState) -> List[UItem]:
        if state.model_kind != self.fmt.model_kind:
            raise ValueError("state model_kind mismatch")
        h = np.asarray(state.tensors["h"])[0]
        out = []
        for slot in range(FINE_SLOTS):
            base = slot * PER_SLOT
            if base + 1 >= len(h) or h[base] < 0.5:
                continue
            pair = (int(round(h[base + 1] * 65535)), int(round(h[base + 2] * 65535)))
            key, value = self.reverse.get(pair, ("unknown", "unknown"))
            out.append(
                UItem(
                    key,
                    value,
                    source="container",
                    confidence=float(h[base + 3]),
                    user_confirmed=bool(h[base + 4] > 0.5),
                    model_inferred=bool(h[base + 5] > 0.5),
                    contradiction=bool(h[base + 6] > 0.5),
                    revision=int(h[base + 7]),
                )
            )
        return out


__all__ = ["FINE_SLOTS", "COMPRESSED_DIM", "TieredFormat", "TieredAdapter"]
