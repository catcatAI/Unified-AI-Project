# ANGELA-MATRIX: L3 [βγδ] [A] [L3+]
"""Round-7 arm: the store is part of the one state, and nothing else changed.

Round 6's conclusion was a design requirement, not a score: addressability does
not emerge from overwriting one 128-d vector twice. This arm adds a key-addressed
store **inside the same state object** and keeps everything else - the
recurrence, the two step functions, the weights hash, the checkpoint format.

These pin the contract properties before the scored run:

* one substrate (R1): ``ai_step`` and ``al_step`` share one weights set and one
  state object; the store is written only by ``ai_step``;
* explicit reset (R5): the store is created by ``init_state`` and round-trips
  through ``CoreState``/checkpointing with identical logits;
* the ablation (R4) removes the store and keeps every parameter;
* the geometry (slots/dims) is part of the weights identity, so a checkpoint
  cannot be loaded into a differently shaped store and silently answer;
* zero time is the identity for the controller and leaves the store alone.

No training happens here.
"""

from __future__ import annotations

import copy

import pytest
from ai.core.core_state import CoreState, CoreStateInvalid
from ai.core.stateful_decoder import SlotMemoryCore

torch = pytest.importorskip("torch")


def _model(**kwargs) -> SlotMemoryCore:
    options = {"hidden": 16, "emb": 8, "seed": 0, "slots": 4, "slot_dim": 8, "value_dim": 8}
    options.update(kwargs)
    return SlotMemoryCore(26, **options).eval()


def _tokens(batch: int, length: int) -> "torch.Tensor":
    generator = torch.Generator().manual_seed(7)
    return torch.randint(0, 26, (batch, length), generator=generator)


def test_one_state_object_holds_the_controller_and_the_store():
    core = _model()
    state = core.init_state(3)
    assert set(state.tensors) == {"h", "slot_k", "slot_v"}
    assert state.tensors["slot_k"].shape == (3, 4, 8)
    assert state.tensors["slot_v"].shape == (3, 4, 8)
    assert state.model_kind == "slots"


def test_both_step_functions_mutate_the_same_object():
    core = _model()
    state = core.init_state(2)
    version = state.state_version
    core.ai_step(_tokens(2, 3), state)
    after_ai = state.state_version
    core.al_step(120.0, state)
    assert version < after_ai < state.state_version
    assert state.ticks >= 1


def test_zero_time_is_the_identity_and_does_not_touch_the_store():
    core = _model()
    state = core.init_state(2)
    core.ai_step(_tokens(2, 2), state)
    before = {name: value.clone() for name, value in state.tensors.items()}
    ticks = state.ticks
    returned = core.al_step(0.0, state)
    assert returned is state
    assert state.ticks == ticks
    for name, value in before.items():
        assert torch.equal(state.tensors[name], value), name


def test_per_sample_dt_only_advances_the_samples_with_time_left():
    core = _model()
    state = core.init_state(2)
    core.ai_step(_tokens(2, 2), state)
    hidden = state.tensors["h"].clone()
    core.al_step(torch.tensor([0.0, 60.0]), state)
    assert torch.equal(state.tensors["h"][0], hidden[0])
    assert not torch.allclose(state.tensors["h"][1], hidden[1])


def test_the_store_is_written_only_by_ai_step():
    core = _model()
    state = core.init_state(2)
    keys, values = state.tensors["slot_k"].clone(), state.tensors["slot_v"].clone()
    assert float(keys.abs().sum()) == 0.0 and float(values.abs().sum()) == 0.0
    core.ai_step(_tokens(2, 4), state)
    assert float(state.tensors["slot_k"].abs().sum()) > 0.0
    assert float(state.tensors["slot_v"].abs().sum()) > 0.0


def test_the_ablation_keeps_every_parameter_and_writes_nothing():
    full = _model()
    ablated = _model(memory=False)
    assert full.parameter_count() == ablated.parameter_count()
    state = ablated.init_state(2)
    ablated.ai_step(_tokens(2, 4), state)
    assert float(state.tensors["slot_v"].abs().sum()) == 0.0
    assert float(ablated.read_vector(state).abs().sum()) == 0.0


def test_the_store_geometry_is_part_of_the_weights_identity(tmp_path):
    core = _model()
    path = tmp_path / "slots.pt"
    core.save_weights(str(path))
    other = _model(slots=8)
    with pytest.raises(RuntimeError):
        other.load_weights(str(path))


def test_state_round_trips_through_core_state_with_identical_logits():
    core = _model()
    with torch.no_grad():
        state = core.init_state(2)
        logits, state = core.ai_step(_tokens(2, 5), state)
        exported = core.export_state(state)
        assert isinstance(exported, CoreState)
        assert set(exported.tensors) == {"h", "slot_k", "slot_v"}
        attached = core.attach_state(exported)
        again, _ = core.ai_step(_tokens(2, 1), copy.deepcopy(attached))
        once, _ = core.ai_step(_tokens(2, 1), copy.deepcopy(state))
    assert torch.allclose(again, once, atol=1e-6)


def test_a_state_from_another_arm_is_refused():
    core = _model()
    foreign = core.init_state(1)
    object.__setattr__(foreign, "model_kind", "gru")
    with pytest.raises(CoreStateInvalid):
        core.attach_state(foreign)


def test_the_weights_hash_covers_the_store_parameters():
    core = _model()
    before = core.weights_hash()
    with torch.no_grad():
        core.value_proj.weight[0, 0] += 1.0
    core.invalidate_hash()
    assert core.weights_hash() != before


def test_the_trace_reports_the_read_before_that_token_writes():
    """The diagnostic must measure the read the answer was decoded from.

    Reading the state *after* ``ai_step`` would report the store once the
    question had already written itself into it - a different number, and the
    wrong one for "which slot did this answer come from".
    """
    torch = pytest.importorskip("torch")
    core = _model()
    with torch.no_grad():
        state = core.init_state(2)
        core.ai_step(_tokens(2, 4), state)
        logits, traced_state, trace = core.ai_step(_tokens(2, 1), state, return_trace=True)
        assert trace["read"].shape == (2, 1, core.value_dim)
        assert trace["attention"].shape == (2, 1, core.slots)
        assert torch.allclose(trace["attention"].sum(dim=-1), torch.ones(2, 1), atol=1e-6)
        # The flag must not change the computation itself.
        plain_state = core.init_state(2)
        core.ai_step(_tokens(2, 4), plain_state)
        plain, _ = core.ai_step(_tokens(2, 1), plain_state)
        assert torch.allclose(logits, plain, atol=1e-6)
        assert torch.allclose(traced_state.tensors["slot_v"], plain_state.tensors["slot_v"])
        # The post-hoc read has moved on, because the token wrote itself first.
        assert not torch.allclose(trace["read"][:, -1], core.read_vector(traced_state))


def test_the_ablation_traces_a_zero_read():
    torch = pytest.importorskip("torch")
    core = _model(memory=False)
    with torch.no_grad():
        state = core.init_state(2)
        _, _, trace = core.ai_step(_tokens(2, 3), state, return_trace=True)
    assert float(trace["read"].abs().sum()) == 0.0
    assert trace["attention"] is None


def test_the_default_write_rule_is_the_blend():
    """The content write rule is opt-in: every earlier stage stays bit-identical."""
    core = _model()
    assert core.write_rule == "blend"
    assert core.config()["write_rule"] == "blend"


def test_the_blend_touches_every_slot_and_the_content_write_one():
    """The defect is the distribution, not the gate or the width.

    One token through ``ai_step`` with the default rule leaves a non-zero key in
    every slot (every write decays all of them and smears itself across them);
    the same token with ``write_rule="content"`` writes exactly one slot, with
    the same parameters.
    """
    torch = pytest.importorskip("torch")
    tokens = _tokens(1, 1)
    blend = _model()
    content = _model(write_rule="content")
    assert blend.parameter_count() == content.parameter_count()
    with torch.no_grad():
        _, blend_state = blend.ai_step(tokens, blend.init_state(1))
        _, content_state = content.ai_step(tokens, content.init_state(1))
    blend_touched = int((blend_state.tensors["slot_k"].norm(dim=-1) > 1e-6).sum())
    content_touched = int((content_state.tensors["slot_k"].norm(dim=-1) > 1e-6).sum())
    assert blend_touched == blend.slots
    assert content_touched == 1


def test_a_content_write_rebinds_the_slot_that_holds_the_key():
    """A rebind must overwrite in place instead of adding a second address."""
    torch = pytest.importorskip("torch")
    core = _model(write_rule="content")
    with torch.no_grad():
        hidden = torch.randn(1, core.hidden, generator=torch.Generator().manual_seed(11))
        keys = torch.zeros(1, core.slots, core.slot_dim)
        keys[0, 2] = torch.nn.functional.normalize(core.key_proj(hidden), dim=-1)[0]
        weight = core._content_weight(hidden, keys)
    assert int(weight.argmax(dim=-1)) == 2
    assert float(weight.sum()) == pytest.approx(1.0)


def test_a_content_write_takes_the_first_empty_slot():
    """Empty slots all score 0, so a bare argmax would send every early write to
    slot 0; the first-empty rule is what makes the store fill."""
    torch = pytest.importorskip("torch")
    core = _model(write_rule="content")
    with torch.no_grad():
        hidden = torch.randn(1, core.hidden, generator=torch.Generator().manual_seed(5))
        empty = torch.zeros(1, core.slots, core.slot_dim)
        first = core._content_weight(hidden, empty)
        keys = empty.clone()
        keys[0, 0] = torch.nn.functional.normalize(-core.key_proj(hidden), dim=-1)[0]
        second = core._content_weight(hidden, keys)
    assert int(first.argmax(dim=-1)) == 0
    assert int(second.argmax(dim=-1)) == 1


def test_the_write_rule_is_part_of_the_checkpoint_identity(tmp_path):
    """A blend checkpoint must not load into a content core.

    The parameter shapes are identical (the rule only replaces the write
    distribution), so a silent load would change what the store receives without
    changing the weights hash.
    """
    core = _model()
    path = tmp_path / "blend.pt"
    core.save_weights(str(path))
    with pytest.raises(CoreStateInvalid):
        _model(write_rule="content").load_weights(str(path))
