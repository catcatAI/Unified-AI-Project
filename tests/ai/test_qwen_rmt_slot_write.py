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

from train_qwen_rmt_gate import GatedQwenRMT, make_fact_key  # noqa: E402
from probe_rmt_oracle_decode import answer_token_logprob, mask_state_to_slot  # noqa: E402
from train_qwen_rmt_fact import fresh_fact  # noqa: E402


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


@pytest.mark.xfail(strict=True, reason="V1 known defect: slot metadata is shared across sessions")
def test_interleaved_sessions_do_not_share_the_address_book():
    """A second session must not reorder the first session's read."""
    torch.manual_seed(0)
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, recency_order=True, slot_rule="round_robin"
    )
    model.mem_write = _IncrementWrite()
    ids_a = _ids()
    ids_b = torch.tensor([[2] * 3])
    with torch.no_grad():
        _, state_a = model(ids_a, None)  # session A
        model(ids_b, None)  # session B starts -> resets the SHARED address book
        model(ids_a, state_a)  # A resumes
    # A's own newest slot is slot 0; B's write must not outrank it.
    assert int(model.last_read_order[0]) == 0


def test_two_tier_dedup_against_hot_version():
    """A retrieved version must not come back if its correction is still hot."""
    model = GatedQwenRMT(
        _TinyBase(),
        memory=4,
        slots=4,
        slot_rule="round_robin",
        two_tier=True,
        hot_slots=1,
        two_tier_dedup_hot=True,
    )
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)  # v1 hot
        _, s2 = model(_ids(), s1)  # v1 evicted, v2 hot
    assert len(model.external) == 1
    with torch.no_grad():
        model(_ids(), s2)  # read: v1 looks like the hot v2 -> skipped
    assert model.last_retrieved == 0


def test_delta_write_is_finite_and_has_a_learned_beta():
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", write_rule="delta"
    )
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        _, s2 = model(_ids(), s1)
    assert torch.isfinite(s2).all()
    assert isinstance(model.beta_logit, torch.nn.Parameter)
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, write_rule="nope")


def test_delta_accepts_a_fact_key():
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", write_rule="delta"
    )
    with torch.no_grad():
        _, s = model(_ids(), None, fact_key=torch.randn(8))
    assert torch.isfinite(s).all()


def test_key_channel_writes_the_key_into_the_slot():
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin", key_channel=True)
    key = torch.zeros(8)
    key[0] = 1.0
    with torch.no_grad():
        _, s = model(_ids(), None, fact_key=key)
    assert torch.equal(s[0, 0], key)  # slot 0, memory vector 0


def test_readout_head_is_finite_and_starts_near_zero():
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, readout_head=True)
    with torch.no_grad():
        logits, _ = model(_ids(), None)
    assert torch.isfinite(logits).all()
    assert float(torch.sigmoid(model.readout_gate)) < 0.01  # ~no-op at step 0


def test_fifo_uses_the_in_state_label_area():
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="fifo", label_dims=1)
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        before = s1.clone()
        _, s2 = model(_ids(), s1)
    assert torch.equal(s1, before)  # the input state is never mutated in place
    labels = s2[0, :, -1].view(4, 4).mean(-1)
    assert labels[1] > labels[0] > 0  # slot 1 was written after slot 0


def test_two_tier_evicts_and_retrieves():
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", two_tier=True, hot_slots=2
    )
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)  # hot slot 0
        _, s2 = model(_ids(), s1)  # hot slot 1
        _, s3 = model(_ids(), s2)  # overwrite slot 0 -> one eviction
    assert len(model.external) == 1
    with torch.no_grad():
        model(_ids(), s3)  # the read retrieves the evicted memory
    assert model.last_retrieved == 1


def test_two_tier_dedup_keeps_the_newest_version():
    model = GatedQwenRMT(
        _TinyBase(),
        memory=4,
        slots=4,
        slot_rule="round_robin",
        two_tier=True,
        hot_slots=2,
        two_tier_dedup=True,
    )
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s = model(_ids(), None)
        for _ in range(3):  # 4 writes -> 2 evictions, identical token ids
            _, s = model(_ids(), s)
    assert len(model.external) == 2
    with torch.no_grad():
        model(_ids(), s)  # read retrieves; the write afterwards is irrelevant
    assert model.last_retrieved == 1  # both look like the same fact -> newest only


def test_slot_dropout_only_applies_in_training():
    torch.manual_seed(0)
    plain = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin")
    torch.manual_seed(0)
    dropped = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", slot_dropout=0.5
    )
    plain.eval()
    dropped.eval()
    with torch.no_grad():
        _, a = plain(_ids(), None)
        _, b = dropped(_ids(), None)
    assert torch.equal(a, b)
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_dropout=1.0)


def test_version_top1_reads_only_the_newest_slot():
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin", version_top1=True)
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        _, s2 = model(_ids(), s1)
        model(_ids(), s2)
    assert model.last_read_mask.tolist() == [0.0, 1.0, 0.0, 0.0]


def test_version_read_starts_as_a_noop():
    """Zero read-query and zero version vectors = the plain round-robin read."""
    torch.manual_seed(0)
    plain = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin")
    torch.manual_seed(0)
    versioned = GatedQwenRMT(
        _TinyBase(),
        memory=4,
        slots=4,
        slot_rule="round_robin",
        read_address=True,
        version_read=True,
    )
    with torch.no_grad():
        _, a = plain(_ids(), None)
        _, b = versioned(_ids(), None)
    assert torch.equal(a, b)


def test_recency_order_reads_newest_first_without_touching_state():
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", recency_order=True
    )
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        _, s2 = model(_ids(), s1)
        _, s3 = model(_ids(), s2)
    # After two writes slot_lru = [1, 0, 2, 2] -> slot 1 is the newest.
    assert model.last_read_order.tolist() == [1, 0, 2, 3]
    occupied = (s3[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).tolist()
    assert occupied == [True, True, True, False]  # writes keep the real order


def test_new_session_resets_the_address_book():
    """state=None must start from empty slot keys, not the previous session's."""
    model = _model(4)
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        model(_ids(), None)  # session 1: writes slot 0
        _, s2 = model(_ids(), None)  # session 2: must reuse slot 0
    occupied = (s2[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).tolist()
    assert occupied == [True, False, False, False]


def test_round_robin_writes_consecutive_slots():
    """The pre-2026-12-01 rule: one new slot per write, in order."""
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin")
    model.mem_write = _IncrementWrite()
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        _, s2 = model(_ids(), s1)
    occ1 = (s1[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).tolist()
    occ2 = (s2[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).tolist()
    assert occ1 == [True, False, False, False]
    assert occ2 == [True, True, False, False]
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="nope")


def test_round_robin_hit_overwrites_instead_of_advancing():
    """A matching write replaces its slot; it does not consume the next one."""
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin_hit", key_mode="content"
    )
    with torch.no_grad():
        _, s1 = model(_ids(), None)
        _, s2 = model(_ids(), s1)

    def occupied(state) -> list:
        return (state[0].view(4, 4, -1).abs().sum(-1).sum(-1) > 0).tolist()

    assert occupied(s1) == [True, False, False, False]
    assert occupied(s2) == [True, False, False, False]  # hit-overwrite, no advance


def test_recency_read_starts_as_a_noop():
    """Zero-initialised age vectors must not change the baseline at step 0."""
    torch.manual_seed(0)
    plain = GatedQwenRMT(_TinyBase(), memory=4, slots=4, slot_rule="round_robin")
    torch.manual_seed(0)
    recency = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, slot_rule="round_robin", recency_read=True
    )
    with torch.no_grad():
        _, a = plain(_ids(), None)
        _, b = recency(_ids(), None)
    assert torch.equal(a, b)


def test_aux_recon_reports_a_finite_loss():
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, read_address=True, aux_recon=True)
    with torch.no_grad():
        model(_ids(), None)
    assert model.last_aux_loss is not None
    assert torch.isfinite(model.last_aux_loss)
    assert GatedQwenRMT(_TinyBase(), memory=4, slots=4).last_aux_loss is None


def test_aux_recon_target_is_selectable():
    model = GatedQwenRMT(
        _TinyBase(), memory=4, slots=4, read_address=True, aux_recon=True, aux_target="write"
    )
    with torch.no_grad():
        model(_ids(), None)
    assert model.last_aux_loss is not None
    assert torch.isfinite(model.last_aux_loss)
    with pytest.raises(ValueError):
        GatedQwenRMT(_TinyBase(), memory=4, slots=4, aux_target="nope")


def test_hard_read_keeps_state_shape():
    """One-hot slot selection is shape-preserving."""
    model = GatedQwenRMT(_TinyBase(), memory=4, slots=4, read_address=True, hard_read=True)
    with torch.no_grad():
        _, state = model(_ids(), None)
    assert state.shape == (1, 16, 8)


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


def test_fact_key_matches_training_and_heldout_paraphrases():
    """Every generated teach/ask pair must carry one shared canonical identity."""
    import random

    for seed in range(100):
        rng = random.Random(seed)
        for kwargs in ({"diverse": True}, {"diverse": True, "heldout": True}):
            session, _ = fresh_fact(rng, **kwargs)
            teach_key = make_fact_key(session[0][0], hidden_size=8)
            ask_key = make_fact_key(session[1][0], hidden_size=8)
            assert teach_key is not None, session[0][0]
            assert ask_key is not None, session[1][0]
            assert torch.equal(teach_key, ask_key), (session[0][0], session[1][0])


def test_fact_key_parser_rejects_unrelated_text():
    assert make_fact_key("請問今天的天氣如何？", hidden_size=8) is None



def test_oracle_slot_mask_keeps_only_selected_slot_without_mutation():
    state = torch.arange(1 * 12 * 3, dtype=torch.float32).reshape(1, 12, 3)
    before = state.clone()
    masked = mask_state_to_slot(state, slots=3, memory=4, slot_index=1)
    shaped = masked.reshape(1, 3, 4, 3)
    assert torch.equal(shaped[:, 0], torch.zeros_like(shaped[:, 0]))
    assert torch.equal(shaped[:, 2], torch.zeros_like(shaped[:, 2]))
    assert torch.equal(shaped[:, 1], state.reshape(1, 3, 4, 3)[:, 1])
    assert torch.equal(state, before)


def test_oracle_slot_mask_rejects_invalid_state_and_slot():
    state = torch.zeros(1, 8, 3)
    with pytest.raises(IndexError):
        mask_state_to_slot(state, slots=2, memory=4, slot_index=2)
    with pytest.raises(ValueError):
        mask_state_to_slot(state, slots=3, memory=4, slot_index=0)


def test_teacher_forced_answer_logprob_uses_answer_span_only():
    logits = torch.tensor([[
        [0.0, 8.0, 0.0],
        [0.0, 0.0, 8.0],
        [8.0, 0.0, 0.0],
    ]])
    targets = torch.tensor([[1, 2, 0]])
    result = answer_token_logprob(logits, targets, answer_start=1)
    assert result["tokens"] == 2
    assert result["all_tokens_argmax"] is True
    assert result["mean_logprob"] < 0
    assert result["mean_nll"] > 0
