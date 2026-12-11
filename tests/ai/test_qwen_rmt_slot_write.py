# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Write-rule invariant for the RMT adapter's state bank (no Qwen download).

The uploaded adapter's multi-fact recall depends on the write rule: writing
must replace ONE slot and leave every other slot untouched. A gate-scaling or
decay-every-key mistake makes old facts unreadable, which is what
STATE_LAB_RESULTS_2026-12-01 measured in the small-scale replica (capacity 0
for a decay-everything rule vs 8 for a per-slot overwrite).

These tests use a tiny stand-in "base" model so they run in milliseconds and
never touch torch from_pretrained.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402


class _TinyBase(torch.nn.Module):
    """Minimal stand-in for a PEFT-wrapped causal LM: embeddings in, hidden out."""

    def __init__(self, hidden: int = 8, vocab: int = 16):
        super().__init__()
        self.config = SimpleNamespace(hidden_size=hidden)
        self.embed = torch.nn.Embedding(vocab, hidden)
        self.lm_head = torch.nn.Linear(hidden, vocab, bias=False)

    def get_input_embeddings(self):
        return self.embed

    def forward(self, inputs_embeds, output_hidden_states=True, use_cache=False):
        return SimpleNamespace(hidden_states=[inputs_embeds])


class _IncrementWrite(torch.nn.Module):
    """mem_write stand-in: emit a new value per call, same shape as input."""

    def __init__(self):
        super().__init__()
        self.calls = 0

    def forward(self, x):
        self.calls += 1
        return torch.ones_like(x) * float(self.calls)


def _model(slots: int) -> GatedQwenRMT:
    torch.manual_seed(0)
    return GatedQwenRMT(_TinyBase(), memory=4, slots=slots)


def _ids(n: int = 3) -> "torch.Tensor":
    return torch.tensor([[1] * n])


def test_state_shape_per_slot():
    """slots=1 keeps the historical [B, memory, d]; slots=K exposes K banks."""
    with torch.no_grad():
        _, one = _model(1)(_ids(), None)
        _, four = _model(4)(_ids(), None)
    assert one.shape == (1, 4, 8)
    assert four.shape == (1, 16, 8)


def test_write_replaces_exactly_one_slot():
    """Each write changes exactly one slot; earlier slots are not rescaled.

    The current slots>1 rule is content addressing + hit overwrite + LRU, not
    round-robin. _TinyBase emits constant write blocks, which would make every
    write hit slot 0 with identical content. Patch mem_write to produce a new
    value per call so the slot-update invariant is actually measured; the
    assertion is "one slot changes", not a specific slot index.
    """
    model = _model(4)
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s0 = model(_ids(), None)
        _, s1 = model(_ids(), s0)
        _, s2 = model(_ids(), s1)
    first = (s1 - s0).abs().sum(-1)[0].view(4, 4).sum(-1)
    second = (s2 - s1).abs().sum(-1)[0].view(4, 4).sum(-1)
    assert int((first > 0).sum()) == 1
    assert int((second > 0).sum()) == 1
    assert (first == 0).sum() == 3
    assert (second == 0).sum() == 3


def test_slots_one_matches_legacy_overwrite():
    """slots=1 recomputes the whole state, so old adapters keep working."""
    model = _model(1)
    newer = torch.tensor([[2] * 3])
    with torch.no_grad():
        _, first = model(_ids(), None)
        _, after_write = model(newer, first)
        _, from_scratch = model(newer, None)
    assert first.shape == after_write.shape == (1, 4, 8)
    # an overwrite write does not add the previous state in: same input, same
    # resulting state whether or not a state was passed in
    assert torch.allclose(after_write, from_scratch)


def test_rejects_invalid_slot_count():
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=0)


def test_rejects_invalid_key_mode():
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, key_mode="nope")


def test_empty_slot_init_is_selectable():
    """zeros = historical; mem = non-zero empty slots (avoids NaN backward)."""
    with torch.no_grad():
        _, zero_state = GatedQwenRMT(_TinyBase(), memory=4, slots=4)(_ids(), None)
        _, mem_state = GatedQwenRMT(_TinyBase(), memory=4, slots=4, empty_init="mem")(_ids(), None)

    def occupied(state) -> int:
        return int((state[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).sum())

    assert occupied(zero_state) == 1  # only the slot just written
    assert occupied(mem_state) == 4  # 3 empty slots keep the memory prior


def test_rejects_invalid_empty_init():
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, empty_init="nope")


def test_read_address_keeps_state_shape():
    """Read-time slot weighting is shape-preserving and opt-in."""
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, read_address=True)
    with torch.no_grad():
        _, state = model(_ids(), None)
    assert state.shape == (1, 16, 8)
    assert hasattr(model, "read_query_proj")


def test_read_only_turn_leaves_state_and_metadata_untouched():
    """write=False: the question may not consume/evict a slot (or its LRU/key)."""
    model = _model(4)
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s0 = model(_ids(), None)
    keys_before = model.slot_keys.clone()
    lru_before = model.slot_lru.clone()
    with torch.no_grad():
        _, s1 = model(_ids(), s0, write=False)
    assert torch.equal(s1, s0)
    assert torch.equal(model.slot_keys, keys_before)
    assert torch.equal(model.slot_lru, lru_before)
