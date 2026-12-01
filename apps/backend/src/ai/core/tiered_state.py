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

2026-12-01 repairs (each one was a defect that no score could expose):

  * **Canonical placement.** Slots used to be filled in ``items`` order, so the
    same *set* of items produced different tensors depending on insertion
    order — two equal u-states were not equal after encode, which silently
    breaks any "is this the same state" check and makes the layout meaningless.
    Items are now ordered by content address (``hash(key) % FINE_SLOTS``, then
    hash, then key/value) and probed into the store in that order, so the
    tensor is a pure function of the item set.
  * **The compressed tier is readable again.** ``decode`` used to scan only the
    fine slots, so everything pushed into the compressed region was written
    and never read — the "tiered" memory had one tier. It now returns those
    items as *candidates* (lossy hash accumulation cannot assert them), with
    ``source="container:compressed"``, ``model_inferred=True`` and a lowered
    confidence; a candidate sharing a bin with another candidate is marked
    ``contradiction=True`` instead of being reported as certain.
  * **An unknown hash is an error, not an item.** The old code returned
    ``("unknown", "unknown")``, i.e. it fabricated two items that look like
    data. ``decode`` now raises :class:`TieredStateError` by default, because a
    hash the codebook cannot resolve means the codebook is not the one the
    tensor was written with — the portability failure the container exists to
    prevent. ``strict=False`` yields ``unknown:<hi>:<lo>`` markers on request.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

import numpy as np

from ai.core.core_state import CoreState
from ai.core.ustate import UItem, UState

FINE_SLOTS = 16  # recent items: exact (key,value) via stable hash
COMPRESSED_DIM = 64  # older items merged: approximate (sum of hashes)
PER_SLOT = 8  # [has, hash_hi, hash_lo, conf, confirmed, inferred, contra, rev]
CODEBOOK_VERSION = 1  # bump only with an explicit migration
CODEBOOK_FILENAME = "codebook.json"  # travels next to meta.json / tensors.npz


class TieredStateError(ValueError):
    """The tensor cannot be resolved by this container's codebook."""


def _hash_pair(key: str, value: str) -> Tuple[int, int]:
    """Stable 0..65535 pair hash. Stored NORMALIZED to [0,1] in the tensor
    (see encode) — raw 16-bit ints as float32 made the GRU loss oscillate."""
    h = hashlib.sha256(f"{key}\x00{value}".encode("utf-8")).digest()
    return (int.from_bytes(h[:4], "big") % 65536, int.from_bytes(h[4:8], "big") % 65536)


def _hash_key(key: str) -> int:
    """Stable 0..65535 key hash, used for *placement* (content addressing)."""
    h = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(h[:4], "big") % 65536


def _canonical_json(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _codebook_checksum(payload: Mapping[str, Any]) -> str:
    """`sha256:<hex>` over the codebook body (everything except the checksum)."""
    body = {key: value for key, value in payload.items() if key != "checksum"}
    return "sha256:" + hashlib.sha256(_canonical_json(body)).hexdigest()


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
        # A 16-bit pair hash CAN collide. Keeping one pair per hash silently
        # made the other decode as it, i.e. wrong data with a certain-looking
        # answer, so every hash keeps its full candidate list.
        self.reverse: Dict[Tuple[int, int], List[Tuple[str, str]]] = {}
        for i in recoverable or []:
            self._register(i.key, i.value)

    def _register(self, key: str, value: str) -> Tuple[int, int]:
        pair = (key, value)
        if pair not in self.codebook:
            hv = _hash_pair(key, value)
            self.codebook[pair] = hv
            self.reverse.setdefault(hv, []).append(pair)
        return self.codebook[pair]

    @staticmethod
    def _placement(item: UItem) -> Tuple[int, int, str, str]:
        """Content address used to order items before probing.

        Sorting by this tuple makes the layout a function of the item *set*:
        two UStates carrying the same items in a different insertion order
        produce byte-identical tensors.
        """
        hk = _hash_key(item.key)
        return (hk % FINE_SLOTS, hk, item.key, item.value)

    def encode(self, u: UState, user_id: str = "u", session_id: str = "s") -> CoreState:
        h = np.zeros((1, self.fmt.dim), dtype=np.float32)
        items = sorted(u.recoverable_items(), key=self._placement)
        cbase = FINE_SLOTS * PER_SLOT

        used = set()
        old: List[UItem] = []
        for item in items:
            start = _hash_key(item.key) % FINE_SLOTS
            slot = None
            for step in range(FINE_SLOTS):
                candidate = (start + step) % FINE_SLOTS
                if candidate not in used:
                    slot = candidate
                    break
            if slot is None:  # fine tier full: the item goes to the lossy tier
                old.append(item)
                continue
            used.add(slot)
            hi, lo = self._register(item.key, item.value)
            base = slot * PER_SLOT
            h[0, base + 0] = 1.0
            h[0, base + 1] = hi / 65535.0  # normalized: keeps gradient stable
            h[0, base + 2] = lo / 65535.0
            h[0, base + 3] = item.confidence
            h[0, base + 4] = float(item.user_confirmed)
            h[0, base + 5] = float(item.model_inferred)
            h[0, base + 6] = float(item.contradiction)
            h[0, base + 7] = float(item.revision)

        # compressed region: hashed accumulation of older items (lossy by design).
        # They are registered too, otherwise the tier could never be read back
        # at all (the old code left it write-only).
        for item in old:
            hi, lo = self._register(item.key, item.value)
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

    def _fine_pairs(self, h: np.ndarray) -> List[Tuple[Tuple[int, int], "np.ndarray"]]:
        found = []
        for slot in range(FINE_SLOTS):
            base = slot * PER_SLOT
            if base + 1 >= len(h) or h[base] < 0.5:
                continue
            pair = (int(round(h[base + 1] * 65535)), int(round(h[base + 2] * 65535)))
            found.append((pair, h[base : base + PER_SLOT]))
        return found

    def _compressed_candidates(
        self, h: np.ndarray, exact: set
    ) -> List[Tuple[Tuple[str, str], bool]]:
        """Pairs whose hash bins are lit in the compressed region, with ambiguity.

        The tier stores ``hi % 64`` (+1.0) and ``lo % 64`` (+0.5) per item, so a
        pair is a candidate when both bins are non-zero. That is necessary, not
        sufficient: bins collide, so candidates come with an ``ambiguous`` flag
        rather than being asserted.
        """
        cbase = FINE_SLOTS * PER_SLOT
        if cbase + COMPRESSED_DIM > len(h):
            return []
        cands: List[Tuple[str, str]] = []
        for pair, (hi, lo) in self.codebook.items():
            if (hi, lo) in exact:
                continue
            if h[cbase + (hi % COMPRESSED_DIM)] > 0.75 and h[cbase + (lo % COMPRESSED_DIM)] > 0.25:
                cands.append(pair)
        hi_bins = Counter(self.codebook[p][0] % COMPRESSED_DIM for p in cands)
        lo_bins = Counter(self.codebook[p][1] % COMPRESSED_DIM for p in cands)
        return [
            (
                pair,
                hi_bins[self.codebook[pair][0] % COMPRESSED_DIM] > 1
                or lo_bins[self.codebook[pair][1] % COMPRESSED_DIM] > 1,
            )
            for pair in sorted(cands)
        ]

    def decode(
        self,
        state: CoreState,
        *,
        include_compressed: bool = True,
        strict: bool = True,
    ) -> List[UItem]:
        if state.model_kind != self.fmt.model_kind:
            raise ValueError("state model_kind mismatch")
        h = np.asarray(state.tensors["h"])[0]
        out: List[UItem] = []
        exact: set = set()
        unresolved: List[Tuple[int, int]] = []
        collisions: List[Tuple[int, int]] = []
        for pair, record in self._fine_pairs(h):
            exact.add(pair)
            candidates = self.reverse.get(pair, [])
            if len(candidates) > 1:
                collisions.append(pair)
                if strict:
                    continue
                out.append(
                    UItem(
                        f"collision:{pair[0]}:{pair[1]}",
                        "",
                        source="container:collision",
                        confidence=0.25,
                        model_inferred=True,
                        contradiction=True,
                        revision=int(round(record[7])),
                    )
                )
                continue
            if not candidates:
                unresolved.append(pair)
                if strict:
                    continue
                out.append(
                    UItem(
                        f"unknown:{pair[0]}:{pair[1]}",
                        "",
                        source="container:unresolved",
                        confidence=0.0,
                        contradiction=True,
                        revision=int(round(record[7])),
                    )
                )
                continue
            key, value = candidates[0]
            out.append(
                UItem(
                    key,
                    value,
                    source="container",
                    confidence=float(record[3]),
                    user_confirmed=bool(record[4] > 0.5),
                    model_inferred=bool(record[5] > 0.5),
                    contradiction=bool(record[6] > 0.5),
                    revision=int(round(record[7])),
                )
            )
        if collisions and strict:
            raise TieredStateError(
                f"{len(collisions)} fine slot(s) carry a hash with more than one "
                "candidate (pair-hash collision); refusing to assert which one is right"
            )
        if unresolved and strict:
            raise TieredStateError(
                f"{len(unresolved)} fine slot(s) carry a hash this codebook cannot "
                "resolve; the codebook must travel with the state (portability check)"
            )
        if include_compressed:
            for (key, value), ambiguous in self._compressed_candidates(h, exact):
                out.append(
                    UItem(
                        key,
                        value,
                        source="container:compressed",
                        confidence=0.25 if ambiguous else 0.5,
                        model_inferred=True,
                        contradiction=ambiguous,
                    )
                )
        return out

    # -- codebook persistence -------------------------------------------------

    def export_codebook(self) -> Dict[str, Any]:
        """Portable codebook: version + format binding + checksum.

        Without this the tensor alone is undecodable outside the process that
        wrote it (the hash is one-way), which is exactly the container
        portability the design promises.
        """
        payload: Dict[str, Any] = {
            "codebook_version": CODEBOOK_VERSION,
            "format": {
                "name": self.fmt.name,
                "model_kind": self.fmt.model_kind,
                "weights_hash": self.fmt.weights_hash,
                "dim": self.fmt.dim,
            },
            "entries": [[key, value] for key, value in sorted(self.codebook)],
        }
        payload["checksum"] = _codebook_checksum(payload)
        return payload

    @classmethod
    def from_codebook(cls, payload: Mapping[str, Any]) -> "TieredAdapter":
        """Rebuild an adapter from :meth:`export_codebook` output (fresh process)."""
        _validate_codebook(payload)
        try:
            fmt = TieredFormat(**dict(payload["format"]))
        except (TypeError, ValueError) as exc:
            raise TieredStateError(f"codebook carries an unusable format: {exc}") from exc
        adapter = cls(fmt)
        for entry in payload["entries"]:
            adapter._register(entry[0], entry[1])
        return adapter

    def save(self, directory: "Path | str", state: CoreState) -> Path:
        """Write `meta.json` + `tensors.npz` + `codebook.json` into one directory."""
        if state.model_kind != self.fmt.model_kind:
            raise TieredStateError("state model_kind does not match this container")
        if state.weights_hash != self.fmt.weights_hash:
            raise TieredStateError(
                "state weights_hash does not match this container; the codebook "
                "would be bound to different weights"
            )
        target = Path(directory)
        state.save(target)
        data = json.dumps(
            self.export_codebook(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        tmp = target / (CODEBOOK_FILENAME + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target / CODEBOOK_FILENAME)
        return target

    @classmethod
    def open(
        cls,
        directory: "Path | str",
        *,
        expected_weights_hash: str | None = None,
    ) -> Tuple["TieredAdapter", CoreState]:
        """Load a container directory written by :meth:`save`, codebook included."""
        target = Path(directory)
        path = target / CODEBOOK_FILENAME
        if not path.is_file():
            raise TieredStateError(
                f"missing {CODEBOOK_FILENAME} in {target}; a tensor without its "
                "codebook cannot be decoded"
            )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TieredStateError(f"unreadable {CODEBOOK_FILENAME}: {exc}") from exc
        adapter = cls.from_codebook(payload)
        if expected_weights_hash is not None:
            if expected_weights_hash != adapter.fmt.weights_hash:
                raise TieredStateError(
                    "container is bound to different weights; refusing to reuse its "
                    "codebook (migrate explicitly instead)"
                )
        state = CoreState.load(target, expected_weights_hash=adapter.fmt.weights_hash)
        return adapter, state

    def state_digest(self, state: CoreState) -> str:
        """Digest of the encoded tensor — equal item sets must give equal digests."""
        h = np.asarray(state.tensors["h"])
        return hashlib.sha256(h.round(6).tobytes()).hexdigest()


def _validate_codebook(payload: Mapping[str, Any]) -> None:
    """Reject a codebook that is incomplete, tampered, or a unknown version."""
    if not isinstance(payload, Mapping):
        raise TieredStateError("codebook must be an object")
    required = {"codebook_version", "format", "entries", "checksum"}
    if set(payload) != required:
        raise TieredStateError(
            f"codebook keys must be exactly {sorted(required)}, got {sorted(payload)}"
        )
    if payload["codebook_version"] != CODEBOOK_VERSION:
        raise TieredStateError(
            f"unsupported codebook_version {payload['codebook_version']!r}; "
            f"this build reads version {CODEBOOK_VERSION} — migrate explicitly"
        )
    if _codebook_checksum(payload) != payload["checksum"]:
        raise TieredStateError(
            "codebook checksum mismatch (truncated or tampered); refusing to decode"
        )
    fmt = payload["format"]
    if not isinstance(fmt, Mapping) or set(fmt) != {"name", "model_kind", "weights_hash", "dim"}:
        raise TieredStateError("codebook format block is incomplete")
    entries = payload["entries"]
    if not isinstance(entries, list):
        raise TieredStateError("codebook entries must be a list")
    for entry in entries:
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or not all(isinstance(part, str) for part in entry)
        ):
            raise TieredStateError("each codebook entry must be a [key, value] pair of strings")


__all__ = [
    "FINE_SLOTS",
    "COMPRESSED_DIM",
    "CODEBOOK_FILENAME",
    "CODEBOOK_VERSION",
    "TieredFormat",
    "TieredAdapter",
    "TieredStateError",
]
