# =============================================================================
# ANGELA-MATRIX: [L3] [βγ] [B] [L2]
# =============================================================================
"""
GARDEN TensorSNNCore — PyTorch-accelerated Leaky Integrate-and-Fire spiking neural network.

Implements:
  - Dense relation weight matrix stored as torch.FloatTensor
  - LIF membrane potential integration across multiple timesteps
  - Sparse batch reordering (only active neurons propagate per step)
  - Hormonal modulation (threshold adjustment via cortisol/serotonin scalars)
  - save/load of the full weight matrix

Design:
  The network maintains a square weight matrix W of shape [V, V] where V is the
  number of unique concept keys registered. Each cell W[i,j] represents the
  connection strength from concept i to concept j across all relation types.
  Multiple relation types are layered as additive contributions to the same matrix.

  During forward():
    1. Input concept keys are mapped to indices
    2. Initial activation vector a = [1.0 for input keys, 0.0 for rest]
    3. LIF integration loop:
         potential[t] = potential[t-1] * (1 - leak) + a[t-1] @ W * modulation
         spikes[t]    = (potential[t] > threshold).float()
         a[t]         = spikes[t]
    4. Output: dict mapping concept keys -> cumulative activation score
"""

from __future__ import annotations

import json
import logging
import math
import os
from typing import Any, Dict, List, Optional

import numpy as np
from ai.ed3n.snn.hormonal_modulator import HormonalModulator as _ED3NHormonalModulator
from core.system.config.magic_numbers import timeout_value

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Dual backend: torch (when available) → numpy (fallback)
# Cross-platform compatible: works on Win/Linux/macOS, CPU/GPU.
# ---------------------------------------------------------------------------

_xp: Any = None  # array module reference (torch or numpy)
_is_torch: bool = False  # True if using torch


def _check_torch_subprocess() -> bool:
    """Check if torch can be imported, with a strict timeout.

    On Windows/Python 3.14, torch import hangs indefinitely in-process,
    so we probe in a short-lived subprocess that can be killed cleanly.
    On Linux (non-3.14) an in-process import is fast and reliable — the
    subprocess probe spuriously fails under heavy parallel load (e.g. a
    full pytest run), which would silently downgrade SNN to the numpy
    backend and make torch-format checkpoints unloadable.
    """
    import platform
    import sys

    py_ver = sys.version_info
    if sys.platform.startswith("linux") and not (py_ver.major == 3 and py_ver.minor >= 14):
        try:
            import torch  # noqa: F401

            return True
        except ImportError:
            return False

    import subprocess

    try:
        result = subprocess.run(
            [sys.executable, "-c", "import torch; print('ok')"],
            capture_output=True,
            timeout=timeout_value("garden.torch_check", 10),
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, Exception):
        logger.debug("torch availability subprocess check failed", exc_info=True)
        return False


def _get_backend():
    """Return (module, is_torch) — prefers torch, falls back to numpy."""
    global _xp, _is_torch
    if _xp is None:
        from core.system.config.magic_numbers import compute_log_fallback

        if _check_torch_subprocess():
            try:
                import torch

                _xp = torch
                _is_torch = True
                logger.debug("SNN using torch backend")
            except ImportError:
                if compute_log_fallback():
                    logger.info("torch not installed; SNN using numpy backend")
                _xp = np
                _is_torch = False
        else:
            if compute_log_fallback():
                logger.info("torch unavailable (subprocess check failed); SNN using numpy backend")
            _xp = np
            _is_torch = False
    return _xp, _is_torch


# -- Backend helper functions (abstract torch/numpy API differences) ----------


def _zeros(shape, device: Optional[str] = None):
    """Allocate a zero float32 array on ``device`` (torch) — CPU for numpy.

    ``device`` is ignored by the numpy backend.  Defaults to CPU so checkpoint
    loading and module-level helpers never depend on the caller's accelerator.
    """
    xp, is_torch = _get_backend()
    if is_torch:
        if device:
            return xp.zeros(shape, dtype=xp.float32, device=device)
        return xp.zeros(shape, dtype=xp.float32)
    return xp.zeros(shape, dtype=np.float32)


def _float(arr):
    """Convert boolean/integer array to float32."""
    if hasattr(arr, "float"):
        return arr.float()
    return arr.astype(np.float32)


def _nonzero_indices(arr):
    """Return 1-D indices of nonzero elements.

    Uses ``_get_backend()`` to distinguish torch (which supports
    ``as_tuple``) from numpy (which does not in newer versions).
    """
    xp, is_torch = _get_backend()
    if is_torch:
        return arr.nonzero(as_tuple=False).squeeze(-1)
    return np.nonzero(arr)[0]


def _numel(arr):
    if hasattr(arr, "numel"):
        return arr.numel()
    return arr.size


def _as_array(lst, device: Optional[str] = None):
    """Convert a Python list of ints to a backend index array (torch or numpy)."""
    xp, _ = _get_backend()
    if _is_torch:
        if device:
            return xp.tensor(lst, dtype=xp.long, device=device)
        return xp.tensor(lst, dtype=xp.long)
    return np.asarray(lst, dtype=np.int64)


def _topk_indices(arr, k: int):
    """Return the indices of the ``k`` largest values (unsorted), any backend.

    ``np.argpartition`` cannot consume an XPU/CUDA tensor — it raises
    "can't convert device type tensor to numpy", which is why a
    ``TensorSNNCore`` that actually honoured its ``device`` would have crashed
    in ``forward()``.  The torch branch keeps the computation on the device.
    """
    if hasattr(arr, "topk"):  # torch tensor
        return arr.topk(k).indices
    return np.argpartition(arr, -k)[-k:]


def _plasticity_lr(lr: float, plasticity: Any) -> float:
    """Scale ``lr`` by the AL phase gain; garbage/None/bool leaves it unchanged.

    Kept module-level (not inside ``hebbian_update``) so the normalisation rule
    is stated once: a caller that forwards a missing or non-finite value must
    behave exactly as the unwired path.
    """
    if plasticity is None or isinstance(plasticity, bool):
        return lr
    try:
        gain = float(plasticity)
    except (TypeError, ValueError):
        return lr
    if not math.isfinite(gain) or gain <= 0.0:
        return lr
    return lr * gain


def _save_checkpoint(path: str, state: dict) -> None:
    """Save SNN checkpoint — handles both numpy and torch tensors.

    Torch path stores ``W`` as sparse COO when density is low (< 30%).
    Hebbian updates only touch (src, tgt) pairs, so a trained matrix is
    typically < 1% dense — COO collapses a 1.6 GB dense matrix to ~14 MB.
    The old dense storage wrote the full strided allocation (a 20,573² live
    matrix inside a 36,376² block saved 5.3 GB); Fix A already trims the
    live slice, sparse COO compresses it a further ~100x.

    Cross-backend note: torch saves are pickles that a torch-less runtime
    cannot unpickle, so the torch branch ALSO writes a numpy-compatible
    sidecar (.npz sparse / .npy dense + .json metadata, same layout as the
    numpy branch) next to the .pt — a numpy-only box can then load a
    torch-trained checkpoint via :func:`_load_checkpoint`.
    """
    xp, is_torch = _get_backend()
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    if is_torch:
        W = state.get("W")
        if W is not None and W.dim() == 2 and W.numel():
            nnz = xp.count_nonzero(W)
            total = W.shape[0] * W.shape[1]
            if nnz / total < 0.30:
                idx = xp.nonzero(W, as_tuple=False)
                vals = W[idx[:, 0], idx[:, 1]]
                state["W_format"] = "sparse_coo"
                state["W_shape"] = list(W.shape)
                state["W_indices"] = idx
                state["W_values"] = vals
                state.pop("W", None)
        elif W is not None:
            state["W_format"] = "dense"
        else:
            state["W_format"] = "empty"
        xp.save(state, path)
        _write_numpy_sidecar(path, state)
    else:
        W = state.pop("W")
        np.save(path, W)
        json_path = path.rsplit(".", 1)[0] + ".json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)


def _write_numpy_sidecar(path: str, state: dict) -> None:
    """Mirror a torch-saved checkpoint into numpy-compatible files.

    A torch ``.pt`` is a pickle only a torch runtime can read.  Writing a
    parallel numpy sidecar (``.npz`` sparse COO / ``.npy`` dense + ``.json``
    metadata) lets a torch-less runtime reconstruct the same engine state —
    the layout matches the numpy save path so :func:`_load_checkpoint`'s
    numpy branch reads it without changes.
    """
    import json
    import os

    fmt = state.get("W_format", "empty")
    json_path = path.rsplit(".", 1)[0] + ".json"
    meta = {
        k: v
        for k, v in state.items()
        if k not in ("W", "W_format", "W_indices", "W_values", "W_shape")
    }
    if fmt == "sparse_coo":
        idx = state["W_indices"]
        vals = state["W_values"]
        shape = state["W_shape"]
        if hasattr(idx, "detach"):
            idx = idx.detach().cpu().numpy()
        if hasattr(vals, "detach"):
            vals = vals.detach().cpu().numpy()
        np.savez(path + ".npz", W_indices=idx, W_values=vals, W_shape=np.asarray(shape))
        meta["W_format"] = "sparse_coo"
        meta["W_shape"] = shape
    elif fmt == "dense":
        W = state.get("W")
        if W is not None:
            if hasattr(W, "detach"):
                W = W.detach().cpu().numpy()
            np.save(path + ".npy", W)
        meta["W_format"] = "dense"
    else:
        meta["W_format"] = "empty"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)


def _load_checkpoint(path: str) -> dict:
    """Load SNN checkpoint — handles both numpy and torch formats.

    Auto-detects format: if .npy file exists, load as numpy regardless of
    current backend (training may have used torch, inference may use numpy).

    Torch loads with ``mmap=True`` so a large checkpoint pages on demand
    instead of materializing the whole matrix in RAM (a 4.9 GB storage pages
    in only the live region during the compact realloc in :meth:`load`).
    Sparse-COO checkpoints (``W_format == "sparse_coo"``) are densified here;
    legacy dense checkpoints pass through as mmap'd strided views.
    """
    npy_path = path if path.endswith(".npy") else path + ".npy"
    npz_path = path + ".npz"
    json_path = path.rsplit(".", 1)[0] + ".json"

    # Prefer numpy format if present (cross-backend compatible).  This
    # includes the numpy sidecar a torch save writes alongside its .pt, so a
    # torch-less runtime can load a torch-trained checkpoint.
    if os.path.exists(npz_path) or os.path.exists(npy_path):
        meta = {}
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        if os.path.exists(npz_path):
            z = np.load(npz_path, allow_pickle=False)
            shape = tuple(int(s) for s in z["W_shape"])
            W = np.zeros(shape, dtype=z["W_values"].dtype)
            W[z["W_indices"][:, 0], z["W_indices"][:, 1]] = z["W_values"]
        else:
            W = np.load(npy_path, allow_pickle=False, mmap_mode="r")
        meta["W"] = W
        meta["W_format"] = "dense"
        return meta

    # Fall back to torch format
    xp, is_torch = _get_backend()
    if is_torch:
        state = xp.load(path, map_location="cpu", weights_only=True, mmap=True)
        fmt = state.get("W_format")
        if fmt == "sparse_coo":
            idx = state.pop("W_indices")
            vals = state.pop("W_values")
            shape = state.pop("W_shape")
            W = xp.zeros(tuple(shape), dtype=vals.dtype)
            W[idx[:, 0], idx[:, 1]] = vals
            state["W"] = W
            state.pop("W_format", None)
        elif fmt == "empty":
            state["W"] = None
            state.pop("W_format", None)
        return state  # type: ignore[no-any-return]

    # Neither format found
    raise FileNotFoundError(f"No checkpoint found at {path} (tried {npy_path} and torch format)")


# ---------------------------------------------------------------------------
# LIF parameters (defaults)
# ---------------------------------------------------------------------------

DEFAULT_LEAK = 0.2  # membrane potential leakage per timestep
DEFAULT_THRESHOLD = 0.30  # spike threshold (balanced: fires on strong connections only)
DEFAULT_TIMESTEPS = 6  # number of LIF integration steps
DEFAULT_DECAY = 0.6  # propagation decay per hop


# ---------------------------------------------------------------------------
# Hormonal modulator (adjusts threshold)
# ---------------------------------------------------------------------------


class HormonalModulator(_ED3NHormonalModulator):
    """GARDEN 相容層。

    去重（R87）：此前的內嵌簡化版與 ai/ed3n/snn/hormonal_modulator.py 的完整版
    同名但丟失了 live endocrine 接線能力（connect_endocrine_system /
    sync_from_endocrine），屬重複實做。現以 ED3N 完整版為單一真相源，
    本子類只補兩個歷史相容介面：
    - get_threshold_multiplier()：舊消費者（TensorSNNCore.forward）別名
    - get_profile_summary()：拍平 hormones 到頂層（舊消費者直接讀鍵）
    """

    def get_threshold_multiplier(self) -> float:
        return self.get_modulation_factor()

    def get_profile_summary(self) -> Dict[str, Any]:
        flat = dict(self.hormones)
        flat.update(super().get_profile_summary())
        return flat


# ---------------------------------------------------------------------------
# TensorSNNCore
# ---------------------------------------------------------------------------


class TensorSNNCore:
    """
    PyTorch-based spiking neural network core for GARDEN.

    The weight matrix W is a learnable float32 tensor of shape [V, V].
    All relation types share the same W; add_relation() additively writes into W.
    The forward() method runs multi-step LIF integration and returns activation scores.
    """

    def __init__(
        self,
        leak: float = DEFAULT_LEAK,
        threshold: float = DEFAULT_THRESHOLD,
        timesteps: int = DEFAULT_TIMESTEPS,
        decay: float = DEFAULT_DECAY,
        device: str = "cpu",
        max_vocab: int = 0,
        connection_budget: int = 0,
    ):
        self.leak = leak
        self.base_threshold = threshold
        self.timesteps = timesteps
        self.decay = decay

        # Device is honoured for real: every tensor this core creates lands on
        # it (``_new_zeros``/``_as_array(device=...)``).  Previously the string
        # was stored and never used, so a configured "cuda"/"xpu" still ran on
        # CPU with no warning.  Default stays CPU: GARDEN's per-sample Hebbian
        # updates are many tiny scattered ops (measured ~7x slower on an Intel
        # Arc B570 than on the CPU), while the forward pass is ~10x faster on
        # the GPU — callers that care about inference latency may pass an
        # explicit accelerate device.
        _xp, _is_torch_backend = _get_backend()
        if _is_torch_backend:
            from core.system.config.compute_device import resolve_torch_device

            self.device = resolve_torch_device(device)
        else:
            self.device = "cpu"

        from core.system.config.magic_numbers import (
            compute_int,
            effective_capacity_bytes,
            model_sizing_config,
        )

        # Use compute config (profile-aware) unless explicit values passed.
        # Falls back to dynamic model sizing config (conservative/extended).
        sizing = model_sizing_config()
        self.max_vocab = (
            max_vocab
            if max_vocab > 0
            else compute_int("garden_snn", "max_vocab", sizing["max_vocab"])
        )
        self.connection_budget = (
            connection_budget
            if connection_budget > 0
            else compute_int("garden_snn", "connection_budget", sizing["connection_budget"])
        )
        # RAM clamp: never size max_vocab beyond what the live VxV float32
        # matrix fits in memory.  Profile config may say 51,812 (→ 10 GB) but
        # on a 7.5 GB box that OOMs every retrain — the matrix must fit RAM
        # PLUS the training data + process overhead.  Clamp to the capacity
        # cascade's joint bytes/% cap (same source as model_sizing_config's
        # extended path: memory.dynamic_mb vs max_percent of physical RAM).
        try:
            from core.system.config.magic_numbers import _get_capacity_config, _probe_ram_total_gb

            ram_total = _probe_ram_total_gb()
            if ram_total and ram_total > 0:
                dyn_mb = _get_capacity_config().get("memory", {}).get("dynamic_mb", 8192)
                cap_bytes = effective_capacity_bytes(
                    "memory", total_gb=ram_total, numeric_mb=dyn_mb
                )
                max_keys_by_ram = int((cap_bytes / 4.0) ** 0.5)
                clamped = max(1, min(self.max_vocab, max_keys_by_ram))
                logger.info(
                    "SNN RAM clamp: max_vocab %d -> %d (%.2f GB RAM -> %.2f GB matrix cap)",
                    self.max_vocab,
                    clamped,
                    ram_total,
                    clamped * clamped * 4 / 1024**3,
                )
                self.max_vocab = clamped
        except Exception:
            logger.debug("SNN RAM clamp unavailable", exc_info=True)
        logger.info(
            "SNN sizing: max_vocab=%d, connection_budget=%d (%.1fMB matrix)",
            self.max_vocab,
            self.connection_budget,
            self.max_vocab * self.max_vocab * 4 / 1024 / 1024,
        )

        self.modulator = HormonalModulator()

        # Concept key registry
        self._key_to_idx: Dict[str, int] = {}
        self._idx_to_key: List[str] = []

        # Weight matrix (grows dynamically as new keys are registered)
        self._W: Optional[Any] = (
            None  # [V, V] float32 (torch.Tensor or np.ndarray)  # type: ignore[assignment, index]
        )

        # LRU bookkeeping for eviction under the memory budget.
        self._last_used: Dict[int, int] = {}
        self._clock: int = 0

        # Training history
        self.total_steps = 0
        self.total_hebbian_updates = 0
        self._total_active = 0  # total active neurons across all forward() calls
        self.total_evictions = 0

    # ------------------------------------------------------------------
    # Key registry
    # ------------------------------------------------------------------

    def _new_zeros(self, shape):
        """Zero array on this core's device (CPU for the numpy backend)."""
        return _zeros(shape, self.device)

    def _register_key(self, key: str) -> int:
        if key in self._key_to_idx:
            self._touch(self._key_to_idx[key])
            return self._key_to_idx[key]
        # If at (or would exceed) the memory budget, evict a BATCH of the
        # least-recently-used neurons in a single matrix compaction, then
        # register the new key. Training still ingests the current sample — we
        # never truncate the input dataset; we only shed the least-useful
        # neurons from an already-trained matrix to keep V**2 memory bounded.
        if self.max_vocab > 0 and len(self._idx_to_key) >= self.max_vocab:
            self._evict_batch()
        idx = len(self._idx_to_key)
        self._key_to_idx[key] = idx
        self._idx_to_key.append(key)
        self._grow_matrix(idx + 1)
        self._touch(idx)
        return idx

    def _touch(self, idx: int) -> None:
        self._last_used[idx] = self._clock
        self._clock += 1

    def _evict_batch(self) -> None:
        """Evict a batch of the least-recently-used neurons in one compaction.

        Evicts down to ~90% of ``max_vocab`` so the next many registrations are
        cheap (amortized O(V**2) total instead of O(V**3) from per-key eviction).
        """
        if len(self._idx_to_key) <= 1:
            return
        target = max(1, int(self.max_vocab * 0.9))
        if len(self._idx_to_key) <= target:
            return
        # LRU indices: smallest _last_used first.
        order = sorted(range(len(self._idx_to_key)), key=lambda i: self._last_used.get(i, 0))
        evict_n = len(self._idx_to_key) - target
        evicted = set(order[:evict_n])
        keep = [i for i in range(len(self._idx_to_key)) if i not in evicted]
        self._compact(keep)
        self.total_evictions += evict_n

    def _compact(self, keep_indices: List[int]) -> None:
        """Rebuild the index maps and weight matrix keeping only ``keep_indices``.

        This is the inverse of truncation: instead of dropping input data, we
        drop the *least useful neurons* from an already-trained matrix so the
        memory footprint stays under budget while still having trained on all
        samples.

        The new matrix is allocated with a modest headroom over ``len(keep)``
        (NOT at ``max_vocab`` capacity — sizing to the full budget meant an
        eviction could *grow* the matrix to max_vocab² and never reclaim dead
        allocation, so V=20k lived inside a 36k² = 5 GB block on a 7.5 GB box).
        The 1.25× headroom lets subsequent registrations amortize without
        re-copying the whole matrix on every key.

        The sub-matrix copy is done with vectorized advanced indexing (a single
        backend op), NOT a Python double loop, so compaction stays O(V**2) in C
        rather than O(V**2) in the interpreter.
        """
        if self._W is None:
            self._reindex(keep_indices)
            return
        old_W = self._W
        new_size = len(keep_indices)
        # Allow shrinking: allocate only modest headroom over the live size so
        # the matrix reclaims dead space instead of being pinned at max_vocab².
        alloc = max(new_size, int(new_size * 1.25) + 64)
        idx_arr = _as_array(keep_indices, self.device)
        # Vectorized sub-matrix extraction: W[keep, keep]. Use the backend's
        # native index_select (torch) / ix_ (numpy) — a SINGLE op — because
        # double advanced indexing (W[idx][:, idx]) materializes a huge
        # intermediate and hangs on the torch backend.
        if _is_torch:
            sub = old_W.index_select(0, idx_arr).index_select(1, idx_arr)
        else:
            sub = old_W[np.ix_(idx_arr, idx_arr)]
        # Allocate with headroom so subsequent registrations fill existing
        # rows instead of re-copying the whole matrix each time.  The live
        # region is new_size x new_size; forward() slices to it.
        new_W = self._new_zeros((alloc, alloc))
        new_W[:new_size, :new_size] = sub
        self._W = new_W
        self._reindex(keep_indices)

    def _reindex(self, keep_indices: List[int]) -> None:
        new_key_to_idx: Dict[str, int] = {}
        new_idx_to_key: List[str] = []
        new_last_used: Dict[int, int] = {}
        for new_i, old_i in enumerate(keep_indices):
            key = self._idx_to_key[old_i]
            new_key_to_idx[key] = new_i
            new_idx_to_key.append(key)
            if old_i in self._last_used:
                new_last_used[new_i] = self._last_used[old_i]
        self._key_to_idx = new_key_to_idx
        self._idx_to_key = new_idx_to_key
        self._last_used = new_last_used

    def compact_removed_keys(self, removed_keys: List[str]) -> int:
        """Remove keys evicted from the dictionary and compact ``_W``.

        Dictionary pruning (:meth:`dictionary._prune_for_growth`) drops
        low-value entries but the SNN registry keeps them as live neurons —
        so dictionary V and SNN V drift apart (dict 9,573 vs SNN 20,573),
        wasting up to 2x matrix memory.  This removes the given keys and
        compacts ``_W`` to the surviving live region.

        Returns the number of keys actually removed.
        """
        if not removed_keys or self._W is None:
            return 0
        to_remove = {k for k in removed_keys if k in self._key_to_idx}
        if not to_remove:
            return 0
        keep_indices = [i for i, key in enumerate(self._idx_to_key) if key not in to_remove]
        self._compact(keep_indices)
        logger.info(
            "GARDEN SNN: compacted after prune (removed %d keys, V=%d)",
            len(to_remove),
            self.vocab_size,
        )
        return len(to_remove)

    def _pre_allocate(self, keys: List[str]) -> None:
        # Honor the memory budget: a single batch of new keys must not push V
        # arbitrarily past max_vocab (only _register_key enforced the cap
        # before, so a burst window was unbounded).  Evict down to budget
        # before growing when the incoming keys would overshoot.
        new_keys = [k for k in keys if k not in self._key_to_idx]
        if (
            new_keys
            and self.max_vocab > 0
            and len(self._idx_to_key) + len(new_keys) > self.max_vocab
        ):
            self._evict_batch()
        for key in keys:
            if key not in self._key_to_idx:
                idx = len(self._idx_to_key)
                self._key_to_idx[key] = idx
                self._idx_to_key.append(key)
        V = len(self._idx_to_key)
        self._grow_matrix(V)

    def _grow_matrix(self, new_size: int) -> None:
        if self._W is not None and new_size <= self._W.shape[0]:
            return
        if self._W is None:
            self._W = self._new_zeros((new_size, new_size))
            return
        old_size = self._W.shape[0]
        if new_size <= old_size:
            return
        # Amortized growth: over-allocate modestly (1.25x, not 2x) so the total
        # copy cost over V registrations is O(V**2) instead of O(V**3), WITHOUT
        # leaving 2x dead space.  Doubling meant V=20,573 lived inside a
        # 36,376² = 5 GB block (68% dead) that OOM'd training on a 7.5 GB box.
        # The live region is the first ``vocab_size`` rows/cols; forward()
        # slices to that region.
        target = max(new_size, int(old_size * 1.25) + 64)
        new_W = self._new_zeros((target, target))
        new_W[:old_size, :old_size] = self._W
        self._W = new_W

    @property
    def vocab_size(self) -> int:
        return len(self._idx_to_key)

    # ------------------------------------------------------------------
    # Relation management
    # ------------------------------------------------------------------

    def add_relation(
        self, key1: str, key2: str, weight: float = 1.0, bidirectional: bool = True
    ) -> None:
        """Register a directed (or bidirectional) relation between two concept keys."""
        i = self._register_key(key1)
        j = self._register_key(key2)
        assert self._W is not None
        self._W[i, j] = min(1.0, self._W[i, j] + weight)
        self._touch(i)
        self._touch(j)
        if bidirectional:
            self._W[j, i] = min(1.0, self._W[j, i] + weight)

    def add_relations_from_entry(self, key: str, relations: Dict[str, List[str]]) -> None:
        """Bulk-load relations from a ConceptEntry.relations dict."""
        weight_map = {
            "synonym": 0.9,
            "antonym": 0.5,
            "mapping": 0.7,
            "analogy": 0.6,
        }
        for rel_type, targets in relations.items():
            w = weight_map.get(rel_type, 0.5)
            for target in targets:
                self.add_relation(key, target, weight=w, bidirectional=True)

    # ------------------------------------------------------------------
    # Forward pass (LIF multi-step)
    # ------------------------------------------------------------------

    def _init_activations(
        self,
        input_keys: Dict[str, float],
        context: Optional[Dict[str, Any]],
    ):
        """Build initial activation vector from input_keys + neural_state injection."""
        a = self._new_zeros(self.vocab_size)
        for key, conf in input_keys.items():
            idx = self._key_to_idx.get(key)
            if idx is not None:
                a[idx] = max(0.0, min(1.0, conf))
                self._touch(idx)

        # NeuralBridge injection: the context slot was declared but never read.
        # StateMatrix axis values (mapped to concept keys, all in [0,1]) are
        # merged into the initial activations — a minimal-translation direct
        # numeric link (no vector projection). Skip keys outside the vocab.
        neural_state = (context or {}).get("neural_state")
        if neural_state:
            for key, conf in neural_state.items():
                idx = self._key_to_idx.get(key)
                if idx is not None and a[idx] == 0:
                    a[idx] = max(0.0, min(1.0, conf))
                    self._touch(idx)
        return a

    def _compute_timestep(
        self,
        a: "np.ndarray",
        W: "np.ndarray",
        potential: "np.ndarray",
        t: int,
        threshold: float,
        max_active: int,
    ):
        """One LIF + top-k competition timestep. Returns (potential, spikes, n_active)."""
        V = self.vocab_size
        active_idx = _nonzero_indices(a)
        n_active = len(active_idx)
        if n_active > 0:
            _use_torch = hasattr(W[active_idx], "sum") and hasattr(W[active_idx].sum, "dim")
            if _use_torch:
                incoming = W[active_idx].sum(dim=0)
            else:
                incoming = W[active_idx].sum(axis=0)
            potential = potential * (1.0 - self.leak) + incoming
        else:
            potential = potential * (1.0 - self.leak)

        # Top-k competition
        if _numel(potential) > max_active:
            sorted_idx = _topk_indices(potential, max_active)
        else:
            sorted_idx = _nonzero_indices(potential)
        spike_mask = _float(potential >= threshold)
        topk_mask = self._new_zeros(V)
        # Index in place with the backend's own index array: a torch tensor
        # indexes on its device, numpy takes the array.  Calling .tolist()
        # first would force a device→host sync every timestep.
        topk_mask[sorted_idx] = 1.0
        spikes = spike_mask * topk_mask

        # Reset potential for spiking neurons (refractory period).
        # Without this, strongly-coupled pairs enter runaway oscillation
        # and prevent 2+ hop propagation.
        spike_idx = _nonzero_indices(spikes)
        if len(spike_idx) > 0:
            potential[spike_idx] = 0.0

        return potential, spikes, n_active

    def forward(
        self,
        input_keys: Dict[str, float],
        context: Optional[Dict[str, Any]] = None,
        top_k_ratio: float = 0.05,
    ) -> Dict[str, float]:
        """Run LIF integration with top-k competition.

        input_keys is a dict of key → confidence (from VectorDictionary.encode()).
        A key whose confidence is positive activates its neuron; ``0.0`` leaves
        it inactive.

        Known simplification: the sparse propagation path sums whole weight
        rows, so the *magnitude* of a confidence does not scale the incoming
        current (a 0.1 signal propagates like 1.0).  The earlier dense ``a @ W``
        did scale it.  Restoring magnitude weighting changes every GARDEN
        output and needs its own measured round — do not "fix" it in passing.

        Returns dict of concept_key -> cumulative activation.
        """
        if not input_keys or self._W is None or self.vocab_size == 0:
            return {}

        V = self.vocab_size
        W = self._W[:V, :V]

        a = self._init_activations(input_keys, context)
        if a.sum() == 0.0:
            return {}

        thr_mult = self.modulator.get_threshold_multiplier()
        # C-state（2026-11-07）：AL 的內生相位改的是**閾值**，不是輸入——
        # 同樣的 input_keys、同樣的 W，脈衝樣式因體質而不同。
        # 缺席／壞值 → 1.0，行為與接線前逐位相同。
        al_mult = 1.0
        _al = (context or {}).get("al_modulation")
        if isinstance(_al, dict):
            try:
                al_mult = float(_al.get("threshold_multiplier", 1.0))
            except (TypeError, ValueError):
                al_mult = 1.0
            if not math.isfinite(al_mult) or al_mult <= 0.0:
                al_mult = 1.0
        threshold = max(0.01, self.base_threshold * thr_mult * al_mult)

        potential = self._new_zeros(V)
        cumulative = self._new_zeros(V)
        total_active = 0
        max_active = max(1, int(V * top_k_ratio))

        for t in range(self.timesteps):
            potential, spikes, n_active = self._compute_timestep(
                a, W, potential, t, threshold, max_active
            )
            a = spikes * (self.decay**t)
            cumulative += spikes
            total_active += n_active

        self.total_steps += 1
        self._total_active += total_active

        result: Dict[str, float] = {}
        for idx in _nonzero_indices(cumulative).tolist():
            key = self._idx_to_key[idx]
            result[key] = float(cumulative[idx]) / self.timesteps
        return result

    def associative_readout(
        self,
        input_keys: Dict[str, float],
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, float]:
        """One-step ``W · a``: what the weights say without the LIF loop.

        ``forward()`` returns cumulative spikes divided by timesteps. That is a
        coarse integer count, and once several targets reach the top-k threshold
        in the same number of steps they all return the same value -- measured on
        the AL families with production training (both sides at confidence 1.0),
        its top-1 hit rate was **0.000 for 8/8 seeds in every epoch of both
        `conflict` and `many_to_one`**, while the same weights read one step
        ranked 0.583 and 1.000. Ties are not "no signal from the weights", they
        are the spike count discarding the magnitude that distinguishes them.

        The AL protocol calls this readout ``direct`` (§46–§48, §51). It is
        deliberately *not* the default here: swapping the production readout
        changes every GARDEN output and needs its own measured round. Callers
        that need a ranking (decode, retrieval) may use it when the spike readout
        is flat.

        One reason it cannot simply become the default (§60): ``_DECODE_GATE`` is
        0.15, the value one spike has in 6 timesteps. ``W·a`` lives on the weight
        scale instead, and at the AL families' training budgets its top value was
        0.005–0.234 — below that gate in 5 of 6 cells, while the gate that would
        match the spike readout's coverage moved 6x with training in one family.
        A constant gate cannot serve both readouts; the scale-free option
        (``normalized``) is untested downstream.
        """
        if not input_keys or self._W is None or self.vocab_size == 0:
            return {}
        V = self.vocab_size
        W = self._W[:V, :V]
        a = self._init_activations(input_keys, context)
        if float(a.sum()) == 0.0:
            return {}
        values = W @ a if len(W.shape) == 2 else a * W
        result: Dict[str, float] = {}
        for idx in _nonzero_indices(values).tolist():
            result[self._idx_to_key[idx]] = float(values[idx])
        return result

    # ------------------------------------------------------------------
    # Hebbian training step
    # ------------------------------------------------------------------

    def hebbian_update(
        self,
        input_keys: Dict[str, float],
        target_keys: Dict[str, float],
        lr: float = 0.05,
        target_strength: float = 0.35,
        weight_decay: float = 0.002,
        plasticity: float = 1.0,
        rate_exponent: float = 1.0,
        decay_scope: str = "row",
    ) -> float:
        """Hebbian weight update with a strength-proportional target + row decay.

        input_keys and target_keys are Dict[str, float] from VectorDictionary.encode().
        The confidence score gates the learning rate: low-confidence matches
        contribute less to weight changes, reducing noise from fuzzy matches.

        The update pulls each pair toward ``target_strength * gate`` (`gate` =
        the two confidences' product), so the destination itself carries the
        co-activation strength instead of being one constant for every pair
        (2026-11-09; the old rule was labelled Oja but was a plain pull to a
        fixed target, which made every seen pair converge to the same weight
        and threw away the relative strength — see `_hebbian_patch`).
        For full-confidence input (gate = 1) this is bit-identical to before.
        After updating, applies decay ONLY to rows that were modified
        (O(nnz_per_row) instead of O(V^2)).

        Vectorized over the (|input| × |output|) block: the weight patch is
        read once, updated in bulk, and written back — instead of a Python
        double loop that crosses the torch/numpy scalar boundary once per
        element (the dominant cost in batch training at V≈8k).

        ``plasticity`` (C-learn, 2026-11-07) scales the effective learning
        rate by the caller's internal phase -- the same data at a different
        point of the AL cycle is laid down with a different gain. It defaults
        to 1.0 and any non-finite or non-positive value collapses back to 1.0,
        so an unwired caller behaves bit-identically to before.

        ``rate_exponent`` separates *how fast* a cell moves from *where* it
        settles. The fixed point stays ``target_strength * gate``; only the
        step size changes. 1.0 is the historical rule and bit-identical. Values
        below 1 soften the rate for weak co-activations, which matters because
        the two sides of a pair each carry a similarity: with the product doing
        double duty (destination *and* rate) a 0.5 x 0.5 pair learns 16x slower
        and needs ~50 repeats to approach a ceiling that is already half as
        high (AL §55 measured this as the 1:3:9 weak-tier ratio, and the GARDEN
        dictionary reproduces it on ordinary sentences).

        Returns total weight delta applied.
        """
        if not input_keys or not target_keys:
            return 0.0

        lr = _plasticity_lr(lr, plasticity)
        rate_exponent = float(rate_exponent)
        if (
            not (rate_exponent >= 0.0)
            or rate_exponent != rate_exponent
            or rate_exponent == float("inf")
        ):
            rate_exponent = 1.0

        prepared = self._prepare_hebbian(input_keys, target_keys)
        if prepared is None:
            return 0.0
        src_idx, tgt_idx, src_conf, tgt_conf = prepared

        # _register_key guarantees _W is initialized
        assert self._W is not None
        delta_total, touched_rows = self._hebbian_patch(
            src_idx, tgt_idx, src_conf, tgt_conf, lr, target_strength, rate_exponent
        )

        for i in src_idx:
            self._touch(i)
        for j in tgt_idx:
            self._touch(j)

        # Entries this call just wrote must not be pruned below. A single step of
        # ``lr * plasticity * target_strength`` is often under the prune floor
        # (lr 0.03 -> 0.0105 against 0.01; any plasticity < 1 puts it under), so
        # pruning in the same call erased the sample's very first increment. The
        # next visit rebuilt the same tiny value and pruned it again, so such
        # samples could never accumulate any weight at all.
        protected: Dict[int, set] = {}
        for i in src_idx:
            protected.setdefault(i, set()).update(tgt_idx)
        for j in tgt_idx:
            protected.setdefault(j, set()).update(src_idx)

        # Targeted decay: only decay rows that were touched (O(nnz_per_row)).
        # ``decay_scope`` chooses between decaying the whole row (legacy) and
        # decaying only the cells this call wrote (see _decay_touched_rows).
        if weight_decay > 0:
            self._decay_touched_rows(touched_rows, protected, weight_decay, decay_scope)

        self.total_hebbian_updates += 1
        return delta_total

    def _prepare_hebbian(
        self, input_keys: Dict[str, float], target_keys: Dict[str, float]
    ) -> Optional[tuple]:
        """Register unseen keys and map key/confidence pairs to indices."""
        for k in input_keys:
            self._register_key(k)
        for k in target_keys:
            self._register_key(k)
        src_items = [(k, c) for k, c in input_keys.items() if k in self._key_to_idx]
        tgt_items = [(k, c) for k, c in target_keys.items() if k in self._key_to_idx]
        if not src_items or not tgt_items:
            return None
        src_idx = [self._key_to_idx[k] for k, _ in src_items]
        tgt_idx = [self._key_to_idx[k] for k, _ in tgt_items]
        src_conf = [c for _, c in src_items]
        tgt_conf = [c for _, c in tgt_items]
        return src_idx, tgt_idx, src_conf, tgt_conf

    def _hebbian_patch(
        self,
        src_idx: List[int],
        tgt_idx: List[int],
        src_conf: List[float],
        tgt_conf: List[float],
        lr: float,
        target_strength: float,
        rate_exponent: float = 1.0,
    ) -> "tuple[float, set]":
        """Write one symmetric, strength-proportional patch over the block.

        ``delta = lr * gate * (target_strength * gate - w)``: the fixed point is
        ``target_strength * gate``, so a co-activation of 0.8 settles higher than
        one of 0.3 and the ordering survives many updates. The previous rule
        used ``target_strength`` itself as the fixed point, so `gate` only
        changed how fast a pair reached the same value and everything seen often
        enough ended up equal — the saturation the external review flagged
        (G1). This is *not* Oja's rule and no longer claims to be: real Oja
        needs the post-synaptic activity (``y``) to normalise, which this
        symmetric association matrix does not carry.

        Both backends compute the same confidence-gated patch; only the
        indexing differs (``index_select``/``meshgrid`` vs ``np.ix_``).
        Returns (total absolute delta, touched row/col ids).
        """
        W = self._W
        if W is None:  # caller asserts it exists; guard keeps this helper total
            return 0.0, set()
        if W.__class__.__module__.startswith("torch"):
            xp, _ = _get_backend()
            src_t = xp.as_tensor(src_idx, dtype=xp.int64, device=self.device)
            tgt_t = xp.as_tensor(tgt_idx, dtype=xp.int64, device=self.device)
            src_a = W.new_tensor(src_conf, dtype=W.dtype)
            tgt_a = W.new_tensor(tgt_conf, dtype=W.dtype)
            gate = src_a.unsqueeze(1) * tgt_a.unsqueeze(0)  # [S, T]
            # index_select rows then columns: guaranteed [S, T].
            old_patch = W.index_select(0, src_t).index_select(1, tgt_t)
            # 定點 = target_strength * gate：強弱寫進權重，不是只寫進速度。
            equilibrium = gate * target_strength
            # Rate uses ``gate ** rate_exponent``: the destination above already
            # carries the co-activation strength, so charging the same product
            # again here would make weak pairs pay twice (see hebbian_update).
            rate = gate if rate_exponent == 1.0 else gate.clamp(min=1e-6) ** rate_exponent
            delta_patch = lr * rate * (equilibrium - old_patch)
            new_patch = old_patch + delta_patch
            new_patch = new_patch.clamp(min=0.0, max=1.0)
            # Cartesian-pair write-back: broadcast src rows × tgt cols.
            rr, cc = xp.meshgrid(src_t, tgt_t, indexing="ij")
            W[rr, cc] = new_patch
            W[cc, rr] = new_patch
            return float(delta_patch.abs().sum()), set(src_idx) | set(tgt_idx)

        gate = (
            np.asarray(src_conf, dtype=np.float32)[:, None]
            * np.asarray(tgt_conf, dtype=np.float32)[None, :]
        )
        old_patch = W[np.ix_(src_idx, tgt_idx)]
        # 定點 = target_strength * gate（與 torch 分支同一個式子）。
        equilibrium = gate * target_strength
        rate = gate if rate_exponent == 1.0 else np.clip(gate, 1e-6, None) ** rate_exponent
        delta_patch = lr * rate * (equilibrium - old_patch)
        new_patch = np.clip(old_patch + delta_patch, 0.0, 1.0)
        W[np.ix_(src_idx, tgt_idx)] = new_patch
        W[np.ix_(tgt_idx, src_idx)] = new_patch
        return float(np.abs(delta_patch).sum()), set(src_idx) | set(tgt_idx)

    def _decay_touched_rows(
        self,
        touched_rows: set,
        protected: Dict[int, set],
        weight_decay: float,
        scope: str = "row",
    ) -> None:
        """Decay the touched rows; ``scope`` decides how far the decay reaches.

        ``row`` (legacy) multiplies the *entire* row by (1 - decay) and prunes
        below 0.01, so an association is dimmed by updates that do not mention
        it — measured cost: on the AL `conflict` family (rows average 10.4
        writers) every arm loses hit rate after ep40 while its weights still
        grow, and with decay off 12/12 seeds improve instead (roadmap §56).

        ``written`` limits both the multiply and the prune to the cells this
        call actually wrote, so a quiet association is not erased by a
        neighbour's update. Forgetting does not disappear — ``apply_decay()``
        is the global pass meant for that, and it is called periodically.
        """
        W = self._W
        if W is None:
            return
        written_only = scope == "written"
        for row in touched_rows:
            keep = protected.get(row)
            if written_only:
                if not keep:
                    continue
                cols = sorted(keep)
                # Decay only — never prune here. A single update writes
                # lr*gate*target_strength (0.0105 at lr 0.03, and 0.0028 at
                # lr 0.008), which is at or below the 0.01 floor; pruning in the
                # same call erased the sample's very first increment and left the
                # matrix empty (measured: every arm 0.000 at every epoch). The
                # legacy row scope protected these cells for exactly this reason.
                W[row, cols] = W[row, cols] * (1.0 - weight_decay)
                continue
            row_data = W[row, :]
            mask = row_data > 0.0
            row_data[mask] = row_data[mask] * (1.0 - weight_decay)
            prune = row_data < 0.01
            if keep:
                for col in keep:
                    prune[col] = False
            row_data[prune] = 0.0

    def apply_decay(self, weight_decay: float = 0.002, prune_below: float = 0.0) -> None:
        """Apply weight decay to ALL non-zero weights. O(nnz).

        Call periodically (e.g., every 1000 samples) for global forgetting.

        ``prune_below`` defaults to 0.0 -- no pruning -- because the old
        hardcoded 0.01 floor sat 3.6x above a single write: one Hebbian update
        adds ``lr * gate * target_strength`` = 0.0028 at the production lr, so a
        fact seen once had its cell deleted by the next scheduled pass. Measured
        on the real engine: after eight interactions (432 live cells) one
        ``apply_decay(0.002)`` left 8/8 queries with no SNN output at all
        (roadmap §67). Decay without pruning still forgets -- repeated passes
        drive a cell toward zero -- and it cannot erase what was just learned.

        Pass a floor only if it sits below one write's increment for the lr in
        use; anything above that deletes fresh associations by construction.
        """
        if weight_decay <= 0 or self._W is None:
            return
        V = self.vocab_size
        live = self._W[:V, :V]
        mask = live > 0.0
        live[mask] = live[mask] * (1.0 - weight_decay)
        if prune_below > 0.0:
            live[live < prune_below] = 0.0

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self, path: str) -> None:
        """Save weight matrix and key registry to a checkpoint.

        Only the LIVE region ``_W[:V,:V]`` is persisted — the growth headroom
        (dead allocation) is dropped on disk so a checkpoint is V² bytes, not
        alloc² (a V=20,573 live inside 36,376² allocation saved 5 GB before;
        now it saves ~1.6 GB).  On load the matrix is reallocated compactly.
        """
        V = self.vocab_size
        W = self._W[:V, :V] if self._W is not None else None
        state = {
            "W": W,
            "key_to_idx": self._key_to_idx,
            "idx_to_key": self._idx_to_key,
            "leak": self.leak,
            "base_threshold": self.base_threshold,
            "timesteps": self.timesteps,
            "decay": self.decay,
            "total_steps": self.total_steps,
            "total_hebbian_updates": self.total_hebbian_updates,
            # LRU bookkeeping persisted keyed by KEY NAME so it survives index
            # remapping across compact/load (indices shift; key names don't).
            "last_used_by_key": {
                self._idx_to_key[i]: ts
                for i, ts in self._last_used.items()
                if i < len(self._idx_to_key)
            },
            "clock": self._clock,
        }
        _save_checkpoint(path, state)
        logger.info("GARDEN SNN: saved checkpoint to %s (V=%d)", path, self.vocab_size)

    def load(self, path: str) -> None:
        """Load weight matrix and key registry from a checkpoint.

        The loaded matrix is reallocated compactly: only the LIVE VxV region is
        copied into a fresh contiguous matrix (V with 1.25x headroom), never
        the stored allocation.  This handles three cases:
        - legacy dense checkpoints written as a strided view of a 36,376²
          block (5 GB file, W shaped 20,573²) → only 1.6 GB live is copied;
        - torch ``mmap=True`` loads, whose backing pages drop once the compact
          copy is made;
        - sparse-COO checkpoints (already densified in ``_load_checkpoint``).
        """
        state = _load_checkpoint(path)
        W = state["W"]
        self._key_to_idx = state["key_to_idx"]
        self._idx_to_key = state["idx_to_key"]
        self.leak = float(state.get("leak", DEFAULT_LEAK))
        self.base_threshold = float(state.get("base_threshold", DEFAULT_THRESHOLD))
        self.timesteps = int(state.get("timesteps", DEFAULT_TIMESTEPS))
        self.decay = float(state.get("decay", DEFAULT_DECAY))
        self.total_steps = int(state.get("total_steps", 0))
        self.total_hebbian_updates = int(state.get("total_hebbian_updates", 0))
        V = self.vocab_size
        if W is not None:
            live_rows = min(W.shape[0], V)
            live_cols = min(W.shape[1], V)
            live = W[:live_rows, :live_cols]
            alloc = max(V, int(V * 1.25) + 64)
            new_W = self._new_zeros((alloc, alloc))
            # Cross-backend: a numpy checkpoint (saved by a torch-less box as
            # .npy + .json) loading on a torch runtime must be converted —
            # torch >= 2.0 rejects `tensor[...] = numpy_array` assignment.
            # A torch checkpoint is CPU-pinned by _load_checkpoint; move it to
            # this core's device so the copy below stays on-device.
            if _is_torch:
                xp, _ = _get_backend()
                if isinstance(live, np.ndarray):
                    live = xp.from_numpy(np.ascontiguousarray(live))
                if hasattr(live, "to"):
                    live = live.to(self.device)
            new_W[:live_rows, :live_cols] = live
            self._W = new_W
        else:
            self._W = None
        # Restore LRU bookkeeping (keyed by key name -> timestamp, mapped back
        # to the current index).  Without this every key loads with
        # _last_used==0 and the first eviction picks the LOWEST-indexed
        # neurons — the oldest preset entries — instead of true LRU.
        saved_lru = state.get("last_used_by_key") or {}
        if isinstance(saved_lru, dict) and saved_lru:
            self._last_used = {
                self._key_to_idx[k]: ts for k, ts in saved_lru.items() if k in self._key_to_idx
            }
            self._clock = int(state.get("clock", max(self._last_used.values(), default=0) + 1))
        logger.info("GARDEN SNN: loaded checkpoint from %s (V=%d)", path, self.vocab_size)

    def reset_for_retrain(self) -> None:
        """Reset weight matrix to sparse random initialization for retraining.

        Use when the SNN has become saturated and produces identical outputs.
        Preserves key registry but reinitializes weights.
        """
        if self._W is None:
            return
        V = self.vocab_size
        xp, is_torch = _get_backend()
        if is_torch:
            self._W = xp.rand(V, V, dtype=xp.float32, device=self.device) * 0.3
            self._W = (self._W + self._W.T) / 2.0
            mask = xp.rand(V, V, device=self.device) > 0.05
            self._W[mask] = 0.0
        else:
            self._W = np.random.rand(V, V).astype(np.float32) * 0.3
            self._W = (self._W + self._W.T) / 2.0
            mask = np.random.rand(V, V) > 0.05
            self._W[mask] = 0.0
        self.total_steps = 0
        self.total_hebbian_updates = 0
        self._total_active = 0
        nnz = int(np.count_nonzero(self._W)) if not is_torch else int((self._W != 0).sum())
        logger.info(
            "GARDEN SNN: reset weights for retrain (V=%d, nnz=%d, density=%.2f%%)",
            V,
            nnz,
            nnz / (V * V) * 100,
        )

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def get_stats(self) -> Dict[str, Any]:
        density = 0.0
        mean_weight = 0.0
        if self._W is not None and _numel(self._W) > 0:
            live = self._W[: self.vocab_size, : self.vocab_size]
            density = float(_float(live > 0).mean())
            nnz = int(_float(live > 0).sum())
            if nnz > 0:
                mean_weight = float(_float(live[live > 0]).mean())
        total_possible = self.vocab_size * self.timesteps * max(1, self.total_steps)
        sparsity_ratio = (
            round(1.0 - (self._total_active / max(1, total_possible)), 4)
            if total_possible > 0
            else 0.0
        )
        live_W = self.vocab_size
        if self._W is None:
            live_shape: List[int] = []
        else:
            live_shape = [live_W, live_W]
        return {
            "vocab_size": self.vocab_size,
            "max_vocab": self.max_vocab,
            "device": self.device,
            "weight_matrix_shape": live_shape,
            "matrix_density": round(density, 4),
            "mean_weight": round(mean_weight, 4),
            "matrix_memory_bytes": (live_W * live_W * 4),
            "leak": self.leak,
            "threshold": self.base_threshold,
            "timesteps": self.timesteps,
            "total_steps": self.total_steps,
            "total_hebbian_updates": self.total_hebbian_updates,
            "total_evictions": self.total_evictions,
            "hormones": self.modulator.get_profile_summary(),
            "sparsity_ratio": sparsity_ratio,
            "computation_saved": self._total_active,
            "computation_possible": total_possible,
        }
