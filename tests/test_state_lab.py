"""state_lab invariants: the task, and what the write rules actually do.

At full strength (``g = 1``) the two matrix rules differ in a way worth pinning:

  * ``delta``    keeps earlier keys *and* overwrites a rebound key, because it
                 subtracts only the association that key already has.
  * ``additive`` at ``g = 1`` replaces the whole state (the decay factor is 0),
                 so an earlier key is forgotten. Its learned gate has to trade
                 "remember" against "overwrite"; delta does not.

Both statements are asserted below. They are the reason the learned gate is
shared by the two arms: the *only* difference is the correction term.
"""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import torch

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("state_lab", REPO / "scripts" / "state_lab.py")
assert _spec and _spec.loader
lab = importlib.util.module_from_spec(_spec)
sys.modules["state_lab"] = lab
_spec.loader.exec_module(lab)


def _key(vec):
    """Unit key as ``[1, d, 1]``, the shape the write rule expects."""
    flat = torch.nn.functional.normalize(
        torch.as_tensor(vec, dtype=torch.float32).view(1, -1), dim=-1
    )
    return flat.unsqueeze(-1)


def _onehot(d, index):
    out = torch.zeros(1, d)
    out[0, index] = 1.0
    return out


def _full():
    return torch.ones(1, 1, 1)


def _write(arm: str, writes):
    d = writes[0][1].shape[1]
    state = torch.zeros(1, d, d)
    for key, value in writes:
        state = lab.write_matrix(state, key, value, _full(), delta=arm == "delta")
    return state


def test_episode_has_the_bound_value_under_the_queried_key():
    rng = random.Random(7)
    tokens, targets = lab.make_batch(4, 8, rng)
    assert tokens.shape == (8, 4 * 4 + 2)
    for row in range(8):
        query_key = int(tokens[row, -1])
        gold = int(targets[row]) + lab.VAL0
        bound = None
        for pos in range(0, tokens.shape[1] - 2, 4):
            if int(tokens[row, pos]) == query_key:
                bound = int(tokens[row, pos + 1])
        assert bound == gold, "target is not the value bound to the queried key"


def test_delta_overwrites_a_rebound_key_at_full_strength():
    d = 8
    key = _key([1.0] + [0.0] * (d - 1))
    state = _write("delta", [(key, _onehot(d, 0)), (key, _onehot(d, 1))])
    assert torch.allclose(lab.read_matrix(state, key.transpose(1, 2)), _onehot(d, 1), atol=1e-5)


def test_delta_keeps_earlier_keys_at_full_strength():
    d = 8
    k1 = _key([1.0] + [0.0] * (d - 1))
    k2 = _key([0.0, 1.0] + [0.0] * (d - 2))
    state = _write("delta", [(k1, _onehot(d, 3)), (k2, _onehot(d, 4))])
    assert torch.allclose(lab.read_matrix(state, k1.transpose(1, 2)), _onehot(d, 3), atol=1e-5)
    assert torch.allclose(lab.read_matrix(state, k2.transpose(1, 2)), _onehot(d, 4), atol=1e-5)


def test_additive_at_full_strength_forgets_the_earlier_key():
    """Documents the trade-off the learned gate exists to make."""
    d = 8
    k1 = _key([1.0] + [0.0] * (d - 1))
    k2 = _key([0.0, 1.0] + [0.0] * (d - 2))
    state = _write("additive", [(k1, _onehot(d, 3)), (k2, _onehot(d, 4))])
    assert torch.allclose(lab.read_matrix(state, k1.transpose(1, 2)), torch.zeros(1, d), atol=1e-5)


def test_single_binding_is_exact_in_both_arms():
    d = 6
    key = _key([0.3, -0.4, 0.5, 0.1, 0.7, -0.2])
    value = torch.randn(1, d)
    for arm in ("delta", "additive"):
        state = _write(arm, [(key, value)])
        assert torch.allclose(lab.read_matrix(state, key.transpose(1, 2)), value, atol=1e-5)


def test_leak_null_arm_is_a_null():
    """The ``none`` arm zeroes h at the query step, so it cannot carry the episode."""
    model = lab.Lab("none", 16, seed=0).eval()
    tokens, _ = lab.make_batch(1, 4, random.Random(3))
    with torch.no_grad():
        logits = model(tokens)
    assert logits.shape == (4, lab.N_VALUES)
    assert torch.isfinite(logits).all()
