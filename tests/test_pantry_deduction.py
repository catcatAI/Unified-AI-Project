# ANGELA-MATRIX: L3 [βγδ] [B] [L2]
"""Stage P's contract: the registered corpus, the solver's targets, the gates.

These tests do not measure a model. They check the apparatus that §49 registers:

* the corpus is the same generator call as stage L - both digests, both sizes -
  because a different corpus would make P's held-out set a different test;
* the turn-by-turn runner is bitwise the contract's ``ai_step``/``al_step``
  sequence, including ``state_version`` and ``ticks`` (batching must not change
  what the state is);
* every target comes from ``derive()``, not from the culprit field: the full
  session has one answer on 200/200, and the pre-correction prefix has exactly
  one - the trap - on the 98 sessions §49.6 names;
* the format control replaces the answer with a real *other* actor, so it can
  only learn format;
* gate verdicts are recomputed from recorded numbers, and ``verdict`` counts
  booleans only (the §46.11 bug: a number in the checks dict made a perfect run
  impossible);
* a smoke report can never be picked up as the F-rand control.

The end-to-end pieces here are tiny (8 hidden); a random-weight run failing
G1-G10 is expected and is not the point.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "train_pantry_deduction.py"


@pytest.fixture(scope="module")
def stage():
    spec = importlib.util.spec_from_file_location("pantry_deduction_under_test", SCRIPT)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules["pantry_deduction_under_test"] = loaded
    spec.loader.exec_module(loaded)
    return loaded


@pytest.fixture(scope="module")
def corpus(stage):
    return stage.load_corpus()


# --------------------------------------------------------------------------- #
# the registered corpus
# --------------------------------------------------------------------------- #
def test_corpus_is_the_stage_l_call(stage, corpus):
    meta = corpus["meta"]
    assert meta["train_sessions"] == stage.TRAIN_SESSIONS == 800
    assert meta["heldout_sessions"] == stage.HOLDOUT_SESSIONS == 200
    assert meta["train_bytes"] == stage.TRAIN_BYTES == 1_014_924
    assert meta["heldout_bytes"] == stage.HOLDOUT_BYTES == 254_050
    assert meta["train_digest"] == stage.TRAIN_DIGEST
    assert meta["heldout_digest"] == stage.HOLDOUT_DIGEST
    assert meta["registered_sizes_match"] is True
    assert meta["registered_digests_match"] is True


def test_registered_constants_did_not_drift(stage):
    assert stage.TASK_VERSION == "pantry-deduction-v1"
    assert stage.SEED == 20261118
    assert stage.LEARNING_RATE == 5e-4
    assert stage.BATCH == 8
    assert stage.EPOCHS == 20
    assert stage.VOCAB_SIZE == 259
    assert stage.HIDDEN == 128 and stage.EMB == 64
    assert stage.CHUNK_SECONDS == 60.0
    assert stage.MAX_ANSWER_BYTES == 8
    assert stage.L_PARAMS == 124_611
    assert stage.L_WEIGHTS_HASH.startswith("sha256:")
    assert stage.L_INIT_HASH.startswith("sha256:")
    assert stage.L_WEIGHTS_HASH != stage.L_INIT_HASH
    assert len(stage.L_CHECKPOINT_SHA256) == 64
    assert stage.FIT_SESSIONS == 200
    assert stage.FIT_FLOOR == 0.25
    assert stage.SURFACE_BASELINE_UPPER == 0.25
    assert stage.GAP_MIN == 0.25
    assert stage.FLIP_MIN == 0.50
    assert stage.CHANCE_MARGIN == 0.10
    assert stage.TOP_SHARE_MAX == 0.35


def test_render_and_turn_tokens_are_the_same_stream(stage, corpus):
    for session in corpus["heldout"][:20]:
        tokens = stage.turn_tokens(session)
        rebuilt = b"".join(bytes(token - stage.BYTE_OFFSET for token in row) for row in tokens)
        assert rebuilt == stage.render_session(session)
        assert all(token >= stage.BYTE_OFFSET for row in tokens for token in row)
        assert all(row[-1] == stage.BYTE_OFFSET + 10 for row in tokens)  # newline


def test_every_session_has_eleven_turns_and_zero_first_gap(stage, corpus):
    for session in corpus["train"][:50] + corpus["heldout"][:50]:
        gaps = stage.turn_gaps(session)
        assert len(session["turns"]) == len(gaps) == 11
        assert gaps[0] == 0.0 and all(gap >= 0.0 for gap in gaps)


def test_leak_check_is_clean_and_rejects_a_leaky_session(stage, corpus):
    clean = stage.leak_report(corpus["heldout"])
    assert clean["clean"] is True, clean["problems"]

    leaky = json.loads(json.dumps(corpus["heldout"][0]))
    oracle = leaky["ground_truth_oracle"]
    leaky["turns"][0]["user_input"] += " " + oracle["evidence_tag"]
    broken = stage.leak_report([leaky])
    assert broken["clean"] is False
    assert any("evidence_tag" in problem for problem in broken["problems"])

    named = json.loads(json.dumps(corpus["heldout"][0]))
    named["turns"][-1]["user_input"] += " " + named["ground_truth_oracle"]["culprit"]
    assert stage.leak_report([named])["clean"] is False


# --------------------------------------------------------------------------- #
# the solver decides every target
# --------------------------------------------------------------------------- #
def test_full_testimony_derives_exactly_the_culprit(stage, corpus):
    module = stage._load_generator()
    for session in corpus["heldout"]:
        candidates = stage.solver_candidates(module, session, set())
        assert candidates == [session["ground_truth_oracle"]["culprit"]]


def test_pre_correction_prefix_is_singleton_on_98_and_is_not_the_culprit(stage, corpus):
    module = stage._load_generator()
    singleton = []
    chains = {}
    for session in corpus["heldout"]:
        dropped = stage.drop_indices(session, "no_correction")
        assert len(dropped) == 1
        candidates = stage.solver_candidates(module, session, dropped)
        if len(candidates) == 1:
            singleton.append(session)
            chain = session["session_meta"]["chain"]
            chains[chain] = chains.get(chain, 0) + 1
            assert candidates != [session["ground_truth_oracle"]["culprit"]]
    assert len(singleton) == 98
    assert chains == {"apron": 52, "badge": 46}


def test_ablation_turns_exist_everywhere_and_never_remove_the_question(stage, corpus):
    for session in corpus["heldout"]:
        last = len(session["turns"]) - 1
        for variant, count in (("no_roster", 1), ("no_correction", 1), ("no_bounds", 2)):
            dropped = stage.drop_indices(session, variant)
            assert len(dropped) == count, (variant, dropped)
            assert max(dropped) < last, (variant, dropped)
        assert stage.drop_indices(session, "full") == set()
        assert stage.drop_indices(session, "reset") == set()
        assert stage.drop_indices(session, "skip_al") == set()


def test_no_roster_removes_the_only_place_the_answer_can_come_from(stage, corpus):
    module = stage._load_generator()
    for session in corpus["heldout"][:40]:
        candidates = stage.solver_candidates(
            module, session, stage.drop_indices(session, "no_roster")
        )
        assert len(candidates) > 1  # the roster was what named one person


# --------------------------------------------------------------------------- #
# the runner is the contract's sequence
# --------------------------------------------------------------------------- #
def test_turn_runner_is_bitwise_ai_step_plus_al_step(stage, corpus):
    torch = pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=7)
    session = corpus["heldout"][0]
    turns = stage.turn_tokens(session)
    gaps = stage.turn_gaps(session)

    state = core.init_state(1)
    expected = None
    for index, row in enumerate(turns):
        if index > 0:
            gap = torch.as_tensor([gaps[index]], dtype=torch.float32)
            state = core.al_step(gap, state)
        _, state = core.ai_step(torch.as_tensor([row], dtype=torch.long), state)
        expected = state.tensors["h"].detach().clone()

    resulting, hidden = stage.run_session(core, [turns], [gaps])
    assert torch.allclose(hidden, expected, atol=1e-6)
    assert resulting.ticks == state.ticks
    assert resulting.state_version == state.state_version
    assert resulting.state_version == 2 * len(turns) - 1


def test_batching_does_not_change_a_sample_state(stage, corpus):
    torch = pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=11)
    sessions = corpus["heldout"][:3]
    turns = [stage.turn_tokens(session) for session in sessions]
    gaps = [stage.turn_gaps(session) for session in sessions]

    # different turn lengths inside one turn is the interesting case
    assert len({len(turns[0][0]), len(turns[1][0]), len(turns[2][0])}) > 1

    _, batched = stage.run_session(core, turns, gaps)
    for index in range(len(sessions)):
        _, alone = stage.run_session(core, [turns[index]], [gaps[index]])
        assert torch.allclose(batched[index : index + 1], alone, atol=1e-6)


def test_reset_variant_sees_only_the_last_turn(stage, corpus):
    torch = pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=13)
    session = corpus["heldout"][0]
    turns = stage.turn_tokens(session)
    gaps = stage.turn_gaps(session)

    _, reset = stage.run_session(core, [turns], [gaps], reset_before_last=True)
    fresh = core.init_state(1)
    _, expected = core.ai_step(torch.as_tensor([turns[-1]], dtype=torch.long), fresh)
    assert torch.allclose(reset, expected.tensors["h"].detach(), atol=1e-6)


def test_skip_al_changes_the_answer_when_the_next_turn_is_short(stage):
    """A 124-byte turn washes out a random GRU's state, so use short turns.

    This is not a detail: with random weights the update gate forgets the
    incoming state within a few dozen bytes, which is exactly why the trained
    run has to learn to hold it. The test only checks that ``al_step`` is on the
    path at all.
    """
    torch = pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=17)
    session = stage.load_corpus()["heldout"][1]
    turns = stage.turn_tokens(session)
    short = [turns[0][:6], turns[1][:6], [stage.BYTE_OFFSET + ord("A")]]
    gaps = [0.0, 3600.0, 7200.0]

    _, with_time = stage.run_session(core, [short], [gaps])
    _, without = stage.run_session(core, [short], [[0.0] * len(gaps)])
    assert not torch.allclose(with_time, without, atol=1e-6)


# --------------------------------------------------------------------------- #
# the format control and the answer loss
# --------------------------------------------------------------------------- #
def test_random_answer_is_a_real_actor_and_never_the_culprit(stage, corpus):
    for session in corpus["heldout"][:60]:
        first = stage.random_answer_ids(session, stage.SEED)
        again = stage.random_answer_ids(session, stage.SEED)
        assert first == again
        text = bytes(token - stage.BYTE_OFFSET for token in first).decode("utf-8")
        assert text.endswith("\n")
        name = text[:-1]
        assert name in session["environment"]["actors"]
        assert name != session["ground_truth_oracle"]["culprit"]


def test_answer_ids_are_the_culprit(stage, corpus):
    for session in corpus["heldout"][:20]:
        ids = stage.answer_ids(session)
        text = bytes(token - stage.BYTE_OFFSET for token in ids).decode("utf-8")
        assert text == session["ground_truth_oracle"]["culprit"] + "\n"
        assert len(ids) <= stage.MAX_ANSWER_BYTES + 1


def test_build_samples_switches_arm(stage, corpus):
    sessions = corpus["heldout"][:5]
    scored = stage.build_samples(sessions, seed=stage.SEED, control=None)
    control = stage.build_samples(sessions, seed=stage.SEED, control="rand")
    for left, right, session in zip(scored, control, sessions):
        assert left["answer"] == stage.answer_ids(session)
        assert right["answer"] == stage.random_answer_ids(session, stage.SEED)
        assert left["turns"] == right["turns"]
        assert left["gaps"] == right["gaps"]


# --------------------------------------------------------------------------- #
# decoding and scoring
# --------------------------------------------------------------------------- #
def test_generate_and_rank_are_bounded_and_deterministic(stage, corpus):
    pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=19)
    core.eval()
    session = corpus["heldout"][0]
    turns = stage.turn_tokens(session)
    gaps = stage.turn_gaps(session)
    with core._torch.no_grad():
        _, hidden = stage.run_session(core, [turns], [gaps])
        first = stage.generate_bytes(core, hidden)
        second = stage.generate_bytes(core, hidden)
    assert first == second
    assert len(first) == 1 and 0 <= len(first[0]) <= stage.MAX_ANSWER_BYTES

    ranked = stage.rank_actor(core, hidden, session["environment"]["actors"])
    assert ranked in session["environment"]["actors"]


def test_summarise_reports_chance_and_shares(stage):
    records = [
        {
            "session_id": "a",
            "chain": "apron",
            "actors": 4,
            "target": "Alex",
            "prediction": "Alex",
            "ranking": "Alex",
        },
        {
            "session_id": "b",
            "chain": "apron",
            "actors": 4,
            "target": "Betty",
            "prediction": "Alex",
            "ranking": "Betty",
        },
        {
            "session_id": "c",
            "chain": "badge",
            "actors": 5,
            "target": None,
            "prediction": "Alex",
            "ranking": "Alex",
        },
    ]
    summary = stage.summarise(records)
    assert summary["n"] == 2
    assert summary["correct"] == 1
    assert summary["exact"] == 0.5
    assert summary["ranking_correct"] == 2
    assert summary["chance"] == round((0.25 + 0.25) / 2, 4)
    assert summary["distinct_predictions"] == 1
    assert summary["top_share"] == round(3 / 3, 4)
    assert summary["per_chain"]["apron"]["n"] == 2
    assert "badge" not in summary["per_chain"]  # nothing targeted there


def test_flip_needs_both_sides_right(stage):
    full = [
        {"session_id": "a", "chain": "apron", "target": "Alex", "prediction": "Alex"},
        {"session_id": "b", "chain": "badge", "target": "Betty", "prediction": "Chris"},
    ]
    pre = [
        {"session_id": "a", "chain": "apron", "target": "David", "prediction": "David"},
        {"session_id": "b", "chain": "badge", "target": "Elena", "prediction": "Elena"},
    ]
    summary = stage.flip_summary(full, pre)
    assert summary["n"] == 2
    assert summary["flipped"] == 1
    assert summary["flip_rate"] == 0.5
    assert summary["changed_rate"] == 1.0
    assert summary["full_exact_on_subset"] == 0.5


def test_wilson_is_not_a_point_estimate(stage):
    low, high = stage.wilson(0, 200)
    assert low == 0.0 and high < 0.05
    low, high = stage.wilson(40, 200)
    assert 0.15 < low < 0.20 < high < 0.27
    assert stage.wilson(0, 0) == (0.0, 1.0)


# --------------------------------------------------------------------------- #
# gates
# --------------------------------------------------------------------------- #
def _perfect_report(stage):
    return {
        "corpus": {
            "registered_sizes_match": True,
            "registered_digests_match": True,
            "train_digest": stage.TRAIN_DIGEST,
            "heldout_digest": stage.HOLDOUT_DIGEST,
        },
        "start": {
            "checkpoint": "data/text_stage/x.pt",
            "weights_hash": stage.L_WEIGHTS_HASH,
            "checkpoint_sha256": stage.L_CHECKPOINT_SHA256,
            "params": stage.L_PARAMS,
        },
        "results": {
            "full": {
                "chance": 0.1591,
                "exact": 0.40,
                "wilson_lower": 0.35,
                "ranking_exact": 0.42,
                "ranking_lower": 0.36,
                "top_share": 0.20,
            },
            "reset": {"exact": 0.10},
            "train_fit": {"exact": 0.55},
            "flip": {"flip_rate": 0.60, "full_exact_on_subset": 0.40},
        },
        "control": {"exact": 0.16, "ranking_exact": 0.15},
        "cost": {"params": stage.L_PARAMS, "train_seconds": 10.0, "device": "cpu"},
    }


def test_all_gates_pass_on_a_perfect_report(stage):
    checks = stage.gate_values(_perfect_report(stage))
    assert all(checks.values()), checks


def test_gates_are_recomputed_not_trusted(stage):
    # G8: a format control that learned the answer is not a control
    leaky = _perfect_report(stage)
    leaky["control"]["exact"] = 0.40
    assert stage.gate_values(leaky)["G8_format_control_at_chance"] is False

    # G7: a reset that scores as well as the full session means the answer was
    # never in the state
    amnesiac = _perfect_report(stage)
    amnesiac["results"]["reset"]["exact"] = 0.39
    assert stage.gate_values(amnesiac)["G7_answer_lives_in_the_state"] is False

    # G4: the lower bound is the bar, not the point estimate
    noisy = _perfect_report(stage)
    noisy["results"]["full"]["wilson_lower"] = 0.24
    assert stage.gate_values(noisy)["G4_heldout_exact_beats_surface"] is False

    # G9: one name for every session is not selection
    constant = _perfect_report(stage)
    constant["results"]["full"]["top_share"] = 0.9
    assert stage.gate_values(constant)["G9_not_a_constant_answer"] is False

    # G1: starting anywhere other than stage L is a different experiment
    elsewhere = _perfect_report(stage)
    elsewhere["start"]["weights_hash"] = "sha256:" + "0" * 64
    assert stage.gate_values(elsewhere)["G1_start_is_stage_l"] is False

    # G6: the strong reading needs both sides right
    no_flip = _perfect_report(stage)
    no_flip["results"]["flip"]["flip_rate"] = 0.10
    assert stage.gate_values(no_flip)["G6_retraction_flips_the_answer"] is False


def test_verdict_counts_booleans_only(stage):
    assert stage.verdict({"a": True, "b": True}) is True
    assert stage.verdict({"a": True, "b": False}) is False
    assert stage.verdict({"a": 0.99}) is False
    assert stage.verdict({}) is False
    assert stage.verdict({"a": True, "b": 0.1557}) is True  # the §46.11 bug


# --------------------------------------------------------------------------- #
# the control report must be the right one
# --------------------------------------------------------------------------- #
def test_control_lookup_ignores_smoke_and_the_scored_arm(stage, tmp_path):
    def write(name, arm, smoke=False):
        path = tmp_path / name
        payload = {
            "task_version": stage.TASK_VERSION,
            "control_arm": arm,
            "smoke": smoke,
            "corpus": {"heldout_digest": stage.HOLDOUT_DIGEST},
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    write("pantry_deduction_0001.json", "answer")
    write("pantry_deduction_0002.json", "smoke", smoke=True)
    control = write("pantry_deduction_0003.json", "rand")
    assert stage._find_control_report(tmp_path) == control


def test_control_lookup_is_empty_without_a_control(stage, tmp_path):
    assert stage._find_control_report(tmp_path) is None
    assert stage._find_control_report(tmp_path / "missing") is None


def test_check_report_refuses_a_wrong_version_and_a_missing_file(stage, tmp_path):
    assert stage.check_report(tmp_path / "nope.json")

    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"task_version": "text-stage-v1"}), encoding="utf-8")
    problems = stage.check_report(wrong)
    assert any("task_version" in problem for problem in problems)


def test_stage_l_report_hash_named_the_initialisation(stage):
    """§48.7: L recorded the pre-training hash under ``weights_hash``.

    This test preserves the diagnosis instead of the mistake: the value in L's
    report is reproduced by the seed's initialisation, not by the checkpoint.
    """
    pytest.importorskip("torch")
    from ai.core.stateful_decoder import GRUCore

    core = GRUCore(259, hidden=128, emb=64, chunk_seconds=60.0, seed=20261116, device="cpu")
    assert core.weights_hash() == stage.L_INIT_HASH


def test_start_point_is_the_stage_l_artifact(stage):
    path = REPO_ROOT / stage.L_CHECKPOINT
    if not path.exists():
        pytest.skip("the stage-L checkpoint is a gitignored artifact")
    pytest.importorskip("torch")
    core = stage.build_core(device="cpu")
    assert stage.load_stage_l(core, path) == stage.L_WEIGHTS_HASH


def test_registered_corpus_reproduces_on_demand(stage):
    """The generator is deterministic: a second call must give the same bytes."""
    again = stage.load_corpus()
    assert again["meta"]["train_digest"] == stage.TRAIN_DIGEST
    assert again["meta"]["heldout_digest"] == stage.HOLDOUT_DIGEST


def test_baselines_are_below_the_registered_bar(stage):
    """§49.6: 0.25 is the strongest surface baseline's upper bound, not a mood."""
    audit = stage._load_generator().shortcut_audit(stage.load_corpus()["heldout"])
    assert audit
    upper = max(row["upper95"] for row in audit.values())
    assert math.isclose(upper, stage.SURFACE_BASELINE_UPPER, abs_tol=5e-3)
    assert all(row["upper95"] <= stage.SURFACE_BASELINE_UPPER + 5e-3 for row in audit.values())


# --------------------------------------------------------------------------- #
# stage Q (§50): one auxiliary readout per turn, and one calibration arm
# --------------------------------------------------------------------------- #
def _aux_report(stage, *, overfit=False, aux_lambda=1.0, fit_exact=0.55):
    report = _perfect_report(stage)
    report["config"] = {"aux_lambda": aux_lambda}
    report["overfit"] = overfit
    report["results"]["train_fit"]["exact"] = fit_exact
    report["training"] = {
        "history": [
            {
                "epoch": 1,
                "mean_loss": 2.0,
                "mean_main_loss": 1.5,
                "mean_aux_loss": 0.5,
                "aux_lambda": aux_lambda,
            }
        ]
    }
    report["diagnostics"] = {
        "readout": {
            "turns": [
                {"turn": 0, "n": 0, "correct": 0, "exact": None},
                {"turn": 10, "n": 200, "correct": 17, "exact": 0.085},
            ]
        }
    }
    return report


def test_aux_loss_zero_keeps_stage_p_bitwise(stage, corpus):
    """λ=0 must be P's computation, not a numerically similar one."""
    torch = pytest.importorskip("torch")
    session = corpus["heldout"][0]
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=41)
    turns = [stage.turn_tokens(session)]
    gaps = [stage.turn_gaps(session)]
    answers = [stage.answer_ids(session)]

    _, hidden = stage.run_session(core, turns, gaps)
    boundaries: list = []
    _, with_hook = stage.run_session(core, turns, gaps, boundaries=boundaries)
    assert torch.equal(hidden, with_hook)  # the hook must not change the forward pass
    assert len(boundaries) == len(session["turns"]) == 11
    assert boundaries[-1] is with_hook

    main = stage._answer_loss(core, hidden, answers)
    total, recorded_main, aux = stage._training_loss(core, boundaries, answers, 0.0)
    assert aux is None
    assert torch.equal(total, main) and torch.equal(recorded_main, main)


def test_auxiliary_term_is_the_mean_of_the_earlier_turns(stage, corpus):
    torch = pytest.importorskip("torch")
    session = corpus["heldout"][0]
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=43)
    boundaries: list = []
    stage.run_session(
        core, [stage.turn_tokens(session)], [stage.turn_gaps(session)], boundaries=boundaries
    )
    answers = [stage.answer_ids(session)]

    main = stage._answer_loss(core, boundaries[-1], answers)
    manual = sum(stage._answer_loss(core, h, answers) for h in boundaries[:-1]) / len(
        boundaries[:-1]
    )
    total, recorded_main, aux = stage._training_loss(core, boundaries, answers, 1.0)
    assert torch.equal(recorded_main, main)
    assert torch.allclose(aux, manual, atol=1e-6)
    assert torch.allclose(total, main + manual, atol=1e-6)
    # the last turn is counted once (main), not again as an auxiliary boundary
    assert len(boundaries[:-1]) == len(session["turns"]) - 1 == 10


def test_auxiliary_loss_gives_every_turn_a_gradient(stage, corpus):
    """The mechanism Q exists for: without it, turn 0 gets nothing (§49.16)."""
    torch = pytest.importorskip("torch")
    sessions = corpus["heldout"][:2]
    turns = [stage.turn_tokens(session) for session in sessions]
    gaps = [stage.turn_gaps(session) for session in sessions]
    answers = [stage.answer_ids(session) for session in sessions]

    def profile(aux_lambda):
        core = stage.build_core(hidden=8, emb=4, device="cpu", seed=47)
        boundaries: list = []
        stage.run_session(core, turns, gaps, boundaries=boundaries)
        for hidden in boundaries:
            hidden.retain_grad()
        total, main, aux = stage._training_loss(core, boundaries, answers, aux_lambda)
        for parameter in core.parameters():
            parameter.grad = None
        total.backward()
        norms = [0.0 if h.grad is None else float(h.grad.norm()) for h in boundaries]
        return norms, main, aux

    without, main_without, aux_without = profile(0.0)
    with_aux, main_with, aux_with = profile(1.0)
    assert aux_without is None and aux_with is not None
    # the same initialisation and the same forward pass => the main term agrees
    assert torch.allclose(main_without, main_with, atol=1e-6)
    # the early turns are exactly what the auxiliary readout changes
    assert without[0] == 0.0 and without[1] == 0.0
    assert all(norm > 0.0 for norm in with_aux)
    assert with_aux[0] > 0.0


def test_prefix_candidates_resolve_at_the_roster_and_the_correction(stage, corpus):
    module = stage._load_generator()
    session = corpus["heldout"][0]
    assert stage.prefix_candidates(module, session, 10) == [
        session["ground_truth_oracle"]["culprit"]
    ]
    # before the roster nobody is named by a value, so nothing is decidable
    assert len(stage.prefix_candidates(module, session, 0)) > 1


def test_readout_profile_counts_only_resolved_prefixes(stage, corpus):
    pytest.importorskip("torch")
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=53)
    sessions = corpus["heldout"][:20]
    profile = stage.readout_profile(core, sessions, module=stage._load_generator(), batch=8)
    assert profile["sessions"] == 20
    assert len(profile["turns"]) == 11
    # turns 0-5 name everyone (a roll call), so they are not scoreable at all
    assert all(row["n"] == 0 and row["exact"] is None for row in profile["turns"][:6])
    # from the roster on, the solver has one answer on every session
    assert all(row["n"] == 20 for row in profile["turns"][7:])
    assert "diagnostic" in profile["note"]


def test_aux_gates_are_named_and_recomputed_from_numbers(stage):
    report = _aux_report(stage)
    checks = stage.gate_values(report)
    assert set(checks) == {
        "Q1_overfit_calibration",
        "Q2_instrument_fits_train",
        "Q3_heldout_exact_beats_surface",
        "Q4_heldout_ranking_beats_surface",
        "Q5_retraction_flips_the_answer",
        "Q6_answer_lives_in_the_state",
        "Q7_format_control_at_chance",
        "Q8_not_a_constant_answer",
        "Q9_cost_and_auxiliary_recorded",
    }
    assert checks["Q1_overfit_calibration"] is None  # not an overfit arm
    assert all(value is True for value in checks.values() if isinstance(value, bool))
    assert stage.verdict(checks) is True

    # the same numbers stage P would fail are failed here too (Q3 = G4)
    leaky = _aux_report(stage)
    leaky["results"]["full"]["wilson_lower"] = 0.24
    assert stage.gate_values(leaky)["Q3_heldout_exact_beats_surface"] is False


def test_overfit_calibration_is_q1_and_disables_the_score_gates(stage):
    passing = _aux_report(stage, overfit=True, fit_exact=stage.OVERFIT_FLOOR)
    checks = stage.gate_values(passing)
    assert checks["Q1_overfit_calibration"] is True
    assert all(checks[name] is None for name in checks if not name.startswith(("Q1", "Q9")))
    assert stage.verdict(checks) is True

    failing = _aux_report(stage, overfit=True, fit_exact=stage.OVERFIT_FLOOR - 0.01)
    assert stage.gate_values(failing)["Q1_overfit_calibration"] is False
    assert stage.verdict(stage.gate_values(failing)) is False


def test_q9_needs_the_auxiliary_loss_in_every_epoch(stage):
    missing = _aux_report(stage)
    missing["training"]["history"][0]["mean_aux_loss"] = None
    assert stage.gate_values(missing)["Q9_cost_and_auxiliary_recorded"] is False

    no_readout = _aux_report(stage)
    no_readout["diagnostics"] = {}
    assert stage.gate_values(no_readout)["Q9_cost_and_auxiliary_recorded"] is False

    no_history = _aux_report(stage)
    no_history["training"]["history"] = []
    assert stage.gate_values(no_history)["Q9_cost_and_auxiliary_recorded"] is False


def test_aux_lambda_selects_the_gate_set(stage):
    plain = _perfect_report(stage)
    assert set(stage.gate_values(plain)) == {
        "G1_start_is_stage_l",
        "G2_corpus_is_registered",
        "G3_instrument_fits_train",
        "G4_heldout_exact_beats_surface",
        "G5_heldout_ranking_beats_surface",
        "G6_retraction_flips_the_answer",
        "G7_answer_lives_in_the_state",
        "G8_format_control_at_chance",
        "G9_not_a_constant_answer",
        "G10_cost_recorded",
    }
    zero = _aux_report(stage, aux_lambda=0.0)
    assert "G1_start_is_stage_l" in stage.gate_values(zero)


def test_control_lookup_skips_overfit_and_matches_the_auxiliary_loss(stage, tmp_path):
    def write(name, aux_lambda, overfit=False):
        path = tmp_path / name
        payload = {
            "task_version": stage.TASK_VERSION,
            "control_arm": "rand",
            "corpus": {"heldout_digest": stage.HOLDOUT_DIGEST},
            "config": {"aux_lambda": aux_lambda},
            "overfit": overfit,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    write("pantry_deduction_0001.json", 0.0)
    q_control = write("pantry_deduction_0002.json", 1.0)
    write("pantry_deduction_0003.json", 1.0, overfit=True)

    assert stage._find_control_report(tmp_path, aux_lambda=1.0) == q_control
    assert stage._find_control_report(tmp_path, aux_lambda=0.0).name.endswith("0001.json")
    assert stage._find_control_report(tmp_path, aux_lambda=0.5) is None


# --------------------------------------------------------------------------- #
# stage R (§51): supervise only the boundaries that already have an answer
# --------------------------------------------------------------------------- #
def test_resolvable_prefixes_start_at_the_roster(stage, corpus):
    """§50.13 measured where an answer exists; the loss must agree with it."""
    module = stage._load_generator()
    rows = stage.build_samples(
        corpus["train"][:32], seed=20261118, control=None, prefix_module=module
    )
    counts = [
        sum(1 for row in rows if row["prefix_answers"][boundary] is not None)
        for boundary in range(10)
    ]
    # turns 0-5 are a roll call: nobody is decidable yet, so nothing is asked
    assert counts[:6] == [0] * 6
    # turn 6 resolves to the pre-correction name on half of them, 7-9 to the culprit
    assert counts[6] == 16
    assert counts[7:] == [32, 32, 32]


def test_resolvable_loss_skips_boundaries_that_have_no_answer(stage, corpus):
    torch = pytest.importorskip("torch")
    session = corpus["heldout"][0]
    core = stage.build_core(hidden=8, emb=4, device="cpu", seed=67)
    boundaries: list = []
    stage.run_session(
        core, [stage.turn_tokens(session)], [stage.turn_gaps(session)], boundaries=boundaries
    )
    answers = [stage.answer_ids(session)]

    # every earlier boundary is ambiguous: the auxiliary term is not a loss at
    # all, it is "nothing to supervise" - not a zero that pulls the head
    empty = [[None] * len(boundaries[:-1])]
    total, main, aux = stage._training_loss(core, boundaries, answers, 1.0, empty)
    assert aux is None
    assert torch.equal(total, main)

    # one resolvable boundary supervises exactly that boundary
    one = [[None] * len(boundaries[:-1])]
    one[0][6] = answers[0]
    total, main, aux = stage._training_loss(core, boundaries, answers, 1.0, one)
    assert torch.allclose(aux, stage._answer_loss(core, boundaries[6], answers), atol=1e-6)
    assert torch.allclose(total, main + aux, atol=1e-6)


def test_format_control_prefix_never_carries_the_real_answer(stage, corpus):
    """The control must stay format-only at every boundary, or R7 is void."""
    module = stage._load_generator()
    rows = stage.build_samples(
        corpus["train"][:4], seed=20261118, control="rand", prefix_module=module
    )
    for row in rows:
        truth = stage.answer_ids(row["session"])
        assert row["answer"] != truth
        assert all(entry == row["answer"] for entry in row["prefix_answers"])
        assert all(entry != truth for entry in row["prefix_answers"])


def test_resolvable_reports_are_graded_as_r_not_q(stage):
    report = _aux_report(stage)
    report["config"]["aux_mode"] = "resolvable"
    checks = stage.gate_values(report)
    assert set(checks) == {("R" + name[1:]) for name in stage.gate_values(_aux_report(stage))}
    assert "R1_overfit_calibration" in checks and "Q1_overfit_calibration" not in checks


def test_control_lookup_does_not_cross_aux_modes(stage, tmp_path):
    payload = {
        "task_version": stage.TASK_VERSION,
        "control_arm": "rand",
        "corpus": {"heldout_digest": stage.HOLDOUT_DIGEST},
        "config": {"aux_lambda": 1.0, "aux_mode": "all"},
        "overfit": False,
    }
    (tmp_path / "pantry_deduction_0001.json").write_text(json.dumps(payload), encoding="utf-8")
    assert stage._find_control_report(tmp_path, aux_lambda=1.0, aux_mode="all") is not None
    assert stage._find_control_report(tmp_path, aux_lambda=1.0, aux_mode="resolvable") is None


def test_gate_prefix_labels_a_stage_with_its_own_letter(stage):
    """§52: a stage that changes a different variable gets its own S1-S9."""
    report = _aux_report(stage)
    report["config"]["aux_mode"] = "resolvable"
    report["config"]["gate_prefix"] = "S"
    checks = stage.gate_values(report)
    assert len(checks) == 9
    assert all(name.startswith("S") for name in checks)
    assert "S1_overfit_calibration" in checks


def test_gate_prefix_defaults_by_aux_mode(stage):
    report = _aux_report(stage)
    assert "Q1_overfit_calibration" in stage.gate_values(report)
    report["config"]["aux_mode"] = "resolvable"
    assert "R1_overfit_calibration" in stage.gate_values(report)


def test_gate_prefix_must_be_one_upper_letter(stage):
    for bad in ("SS", "s", "1", ""):
        report = _aux_report(stage)
        report["config"]["gate_prefix"] = bad
        with pytest.raises(SystemExit):
            stage.gate_values(report)


def test_cli_rejects_a_bad_gate_prefix_before_running(stage):
    with pytest.raises(SystemExit):
        stage.main(["--overfit", "1", "--gate-prefix", "ss"])


# --------------------------------------------------------------------------- #
# stage S (§52.4): the width rung must widen, not replace, the carrier
# --------------------------------------------------------------------------- #
def _stage_l_and_widened(stage, widened_hidden):
    path = REPO_ROOT / stage.L_CHECKPOINT
    if not path.exists():
        pytest.skip("the stage-L checkpoint is a gitignored artifact")
    pytest.importorskip("torch")
    torch = pytest.importorskip("torch")
    narrow = stage.build_core(device="cpu")
    assert stage.load_stage_l(narrow, path) == stage.L_WEIGHTS_HASH
    wide = stage.build_core(hidden=widened_hidden, device="cpu")
    digest = stage.widen_from_stage_l(wide, path, source_hidden=stage.HIDDEN)
    return torch, narrow, wide, digest


def test_widened_core_is_behaviourally_stage_l(stage):
    """§52.4: the width rung may add capacity, not change the start point."""
    torch, narrow, wide, digest = _stage_l_and_widened(stage, 256)
    assert wide.hidden == 256 and wide.emb == narrow.emb
    assert digest != stage.L_WEIGHTS_HASH

    tokens = torch.as_tensor([[11, 12, 13, 14, 15], [21, 22, 23, 24, 25]], dtype=torch.long)
    narrow_state = narrow.init_state(2)
    wide_state = wide.init_state(2)
    narrow_logits, narrow_state = narrow.ai_step(tokens, narrow_state)
    wide_logits, wide_state = wide.ai_step(tokens, wide_state)
    assert torch.allclose(narrow_logits, wide_logits, atol=1e-6)

    narrow_state = narrow.al_step(180.0, narrow_state)
    wide_state = wide.al_step(180.0, wide_state)
    assert torch.allclose(narrow_state.tensors["h"], wide_state.tensors["h"][:, :128], atol=1e-6)
    follow = torch.as_tensor([[16], [26]], dtype=torch.long)
    narrow_logits, _ = narrow.ai_step(follow, narrow_state)
    wide_logits, _ = wide.ai_step(follow, wide_state)
    assert torch.allclose(narrow_logits, wide_logits, atol=1e-6)


def test_widening_keeps_l_block_and_zero_connects_the_new_units(stage):
    torch, narrow, wide, _ = _stage_l_and_widened(stage, 256)
    for gate in range(3):
        # L's rows are copied per gate; the new units' hidden rows never see L's
        assert torch.equal(
            wide.cell.weight_ih[gate * 256 : gate * 256 + 128],
            narrow.cell.weight_ih[gate * 128 : gate * 128 + 128],
        )
        assert torch.equal(
            wide.cell.weight_hh[gate * 256 : gate * 256 + 128, :128],
            narrow.cell.weight_hh[gate * 128 : gate * 128 + 128, :128],
        )
        assert torch.count_nonzero(wide.cell.weight_hh[gate * 256 : gate * 256 + 128, 128:]) == 0
        assert torch.equal(
            wide.cell.bias_ih[gate * 256 : gate * 256 + 128],
            narrow.cell.bias_ih[gate * 128 : gate * 128 + 128],
        )
        assert torch.equal(
            wide.cell.bias_hh[gate * 256 : gate * 256 + 128],
            narrow.cell.bias_hh[gate * 128 : gate * 128 + 128],
        )
    assert torch.equal(wide.head.weight[:, :128], narrow.head.weight)
    assert torch.count_nonzero(wide.head.weight[:, 128:]) == 0
    assert torch.equal(wide.embedding.weight, narrow.embedding.weight)
    assert torch.equal(wide.dt_proj.weight, narrow.dt_proj.weight)


def test_widened_start_is_accepted_only_when_it_names_stage_l(stage):
    ok = {
        "checkpoint": stage.L_CHECKPOINT,
        "checkpoint_sha256": stage.L_CHECKPOINT_SHA256,
        "weights_hash": stage.L_WEIGHTS_HASH,
        "params": stage.L_PARAMS,
    }
    assert stage.start_is_stage_l(ok)

    widened = {
        "checkpoint": stage.L_CHECKPOINT,
        "checkpoint_sha256": stage.L_CHECKPOINT_SHA256,
        "weights_hash": "sha256:" + "0" * 64,
        "params": stage.L_PARAMS + 1,
        "widened_from_hidden": 128,
        "source_weights_hash": stage.L_WEIGHTS_HASH,
        "hidden": 256,
    }
    assert stage.start_is_stage_l(widened)

    for broken in (
        {**widened, "source_weights_hash": "sha256:" + "f" * 64},
        {**widened, "widened_from_hidden": 64},
        {**widened, "hidden": 128},
        {**widened, "checkpoint_sha256": "0" * 64},
        {**widened, "params": stage.L_PARAMS},
        {**ok, "weights_hash": "sha256:" + "0" * 64},
        {**ok, "params": stage.L_PARAMS + 1},
        {**ok, "checkpoint": ""},
    ):
        assert not stage.start_is_stage_l(broken)

    # G1 is graded from this predicate: a widened start passes, a forged one does not
    report = _perfect_report(stage)
    report["start"] = widened
    assert stage.gate_values(report)["G1_start_is_stage_l"] is True
    report["start"] = {**widened, "source_weights_hash": "sha256:" + "f" * 64}
    assert stage.gate_values(report)["G1_start_is_stage_l"] is False


def test_cli_rejects_a_malformed_width_rung(stage):
    for argv in (
        ["--overfit", "1", "--widen-to", "128"],
        ["--overfit", "1", "--widen-to", "64"],
        ["--overfit", "1", "--widen-to", "256", "--hidden", "256"],
        ["--overfit", "1", "--widen-to", "256", "--emb", "32"],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


def test_updates_per_session_records_rehearsal_not_steps(stage):
    """§54: a fixed step budget is not a fixed rehearsal count when N changes."""
    assert stage.updates_per_session(400, 8, 1) == 400.0
    assert stage.updates_per_session(400, 8, 4) == 400.0
    assert stage.updates_per_session(400, 8, 8) == 400.0
    assert stage.updates_per_session(400, 8, 16) == 200.0
    assert stage.updates_per_session(400, 8, 32) == 100.0
    assert stage.updates_per_session(1600, 8, 8) == 1600.0
    assert stage.updates_per_session(1600, 8, 32) == 400.0
    assert stage.updates_per_session(6400, 8, 32) == 1600.0
    assert stage.updates_per_session(400, 8, 0) == 0.0


# --------------------------------------------------------------------------- #
# §56 stage G: a declared subset, graded on answer tuples it never saw
# --------------------------------------------------------------------------- #
def _subset_report(
    stage,
    *,
    core="turnstore",
    memory=True,
    fit=0.95,
    heldout=0.22,
    lower=0.17,
    chance=0.1591,
    subset=200,
    derived=True,
    weights_hash="sha256:" + "a" * 64,
):
    start = {
        "weights_hash": "sha256:" + "c" * 64 if derived else stage.L_WEIGHTS_HASH,
        "checkpoint_sha256": stage.L_CHECKPOINT_SHA256,
        "init_weights_hash": stage.L_INIT_HASH,
    }
    if derived:
        # a turnstore arm names the L it was copied from; a gru arm's weights_hash
        # is L's, so the pair check has to read both shapes (--stage-g does)
        start["source_weights_hash"] = stage.L_WEIGHTS_HASH
    return {
        "config": {
            "core": core,
            "memory": memory,
            "gate_prefix": "G",
            "train_subset": subset,
            "seed": stage.SEED,
            "lr": stage.LEARNING_RATE,
            "batch": stage.BATCH,
            "epochs": 400,
            "token_count": stage.VOCAB_SIZE,
            "hidden": stage.HIDDEN,
            "emb": stage.EMB,
            "aux_lambda": 1.0,
            "aux_mode": "resolvable",
        },
        "corpus": {
            "train_digest": stage.TRAIN_DIGEST,
            "heldout_digest": stage.HOLDOUT_DIGEST,
            "train_sessions_used": subset,
        },
        "start": start,
        "results": {
            "train_fit": {"exact": fit},
            "full": {"exact": heldout, "wilson_lower": lower, "chance": chance},
        },
        "cost": {"params": 168150, "train_seconds": 6000.0, "device": "cpu"},
        "overfit": False,
        "checkpoint": "unused.pt",
        "weights_hash": weights_hash,
    }


def test_stage_g_gates_are_g1_to_g4_and_the_pair_stays_none(stage):
    checks = stage.gate_values(_subset_report(stage))
    assert list(checks) == [
        "G1_fits_the_subset",
        "G2_heldout_beats_chance",
        "G3_store_beats_gru_on_heldout",
        "G4_cost_recorded",
    ]
    assert checks["G1_fits_the_subset"] is True
    assert checks["G2_heldout_beats_chance"] is True
    assert checks["G3_store_beats_gru_on_heldout"] is None  # one report cannot claim the pair
    assert checks["G4_cost_recorded"] is True


def test_stage_g_reads_the_lower_bound_not_the_point_estimate(stage):
    """22% of 200 is above 15.91%, but the Wilson lower bound is what decides."""
    report = _subset_report(stage, heldout=0.22, lower=0.15)
    assert stage.gate_values(report)["G2_heldout_beats_chance"] is False
    assert stage.gate_values(_subset_report(stage, lower=0.17))["G2_heldout_beats_chance"] is True


def test_stage_g_fit_floor_is_stage_t_s_floor(stage):
    assert stage.GENERAL_FIT_FLOOR == stage.STORE_FLOOR == 0.90
    assert stage.gate_values(_subset_report(stage, fit=0.89))["G1_fits_the_subset"] is False
    assert stage.gate_values(_subset_report(stage, fit=0.90))["G1_fits_the_subset"] is True


def test_mcnemar_is_exact_one_sided_and_ignores_agreement(stage):
    assert stage.mcnemar_one_sided(0, 0) is None  # no discordant pair carries no evidence
    assert stage.mcnemar_one_sided(0, 10) == 1.0  # the store never won
    assert math.isclose(stage.mcnemar_one_sided(10, 0), 1 / 1024)  # every pair went one way
    assert math.isclose(stage.mcnemar_one_sided(9, 1), 11 / 1024)
    assert math.isclose(stage.mcnemar_one_sided(5, 5), 0.623046875)


def test_stage_g_refuses_a_pair_that_is_not_the_registered_pair(stage):
    store = _subset_report(stage)
    gru = _subset_report(
        stage, core="gru", memory=None, derived=False, weights_hash="sha256:" + "b" * 64
    )

    with pytest.raises(SystemExit):
        stage.stage_g_comparison(store, _subset_report(stage))  # second arm is not a GRU

    with pytest.raises(SystemExit):
        stage.stage_g_comparison(_subset_report(stage, core="gru"), gru)  # first arm has no store

    with pytest.raises(SystemExit):
        stage.stage_g_comparison(store, dict(gru, overfit=True))

    mismatched = _subset_report(stage, core="gru", memory=None, derived=False, subset=100)
    mismatched["corpus"]["train_sessions_used"] = 100
    with pytest.raises(SystemExit):
        stage.stage_g_comparison(store, mismatched)

    off_letter = dict(store)
    off_letter["config"] = dict(store["config"], gate_prefix="T")
    with pytest.raises(SystemExit):
        stage.stage_g_comparison(off_letter, gru)

    # a different L (file hash or initialisation) is not the same start
    other_l = json.loads(json.dumps(gru))
    other_l["start"]["checkpoint_sha256"] = "0" * 64
    with pytest.raises(SystemExit):
        stage.stage_g_comparison(store, other_l)


def test_stage_g_pair_counts_only_discordant_sessions(stage, monkeypatch):
    """Equal wins and losses are not evidence; the exact test says so."""
    targets = {f"s{i}": "Alex" for i in range(30)}
    store_hits = set(range(28))  # 28 of 30
    gru_hits = set(range(3))  # 3 of 30, all inside the store's wins

    # store-only = 25, gru-only = 0 -> p = 2**-25
    def fake(report):
        hits = store_hits if report["config"]["core"] == "turnstore" else gru_hits
        return {
            sid: (
                {
                    "session_id": sid,
                    "target": target,
                    "prediction": target if index in hits else "Kevin",
                }
            )
            for index, (sid, target) in enumerate(targets.items())
        }

    monkeypatch.setattr(stage, "_heldout_predictions", fake)
    outcome = stage.stage_g_comparison(
        _subset_report(stage),
        _subset_report(
            stage, core="gru", memory=None, derived=False, weights_hash="sha256:" + "b" * 64
        ),
    )
    assert outcome["wins"] == 25 and outcome["losses"] == 0
    assert outcome["p_value"] < 0.05
    assert outcome["checks"]["G3_store_beats_gru_on_heldout"] is True
    assert outcome["all_pass"] is True


def test_stage_g_pair_does_not_call_a_tie_a_win(stage, monkeypatch):
    targets = {f"s{i}": "Alex" for i in range(30)}
    store_hits = set(range(10))
    gru_hits = set(range(10))  # identical answers: zero discordant pairs

    def fake(report):
        hits = store_hits if report["config"]["core"] == "turnstore" else gru_hits
        return {
            sid: {
                "session_id": sid,
                "target": target,
                "prediction": target if index in hits else "Kevin",
            }
            for index, (sid, target) in enumerate(targets.items())
        }

    monkeypatch.setattr(stage, "_heldout_predictions", fake)
    outcome = stage.stage_g_comparison(
        _subset_report(stage),
        _subset_report(
            stage, core="gru", memory=None, derived=False, weights_hash="sha256:" + "b" * 64
        ),
    )
    assert outcome["wins"] == 0 and outcome["losses"] == 0
    assert outcome["p_value"] is None
    assert outcome["checks"]["G3_store_beats_gru_on_heldout"] is False


def test_stage_g_branch_is_mechanical(stage):
    fit = {
        "G1_fits_the_subset": True,
        "G2_heldout_beats_chance": True,
        "G3_store_beats_gru_on_heldout": True,
        "G4_cost_recorded": True,
    }
    assert "data scaling" in stage.stage_g_branch(fit)
    assert "not shown to be why" in stage.stage_g_branch(
        dict(fit, G3_store_beats_gru_on_heldout=False)
    )
    assert "memorisation diagnosis" in stage.stage_g_branch(
        dict(fit, G2_heldout_beats_chance=False)
    )
    assert "per-turn regional losses" in stage.stage_g_branch(dict(fit, G1_fits_the_subset=False))


def test_cli_refuses_a_subset_arm_that_is_not_stage_g(stage):
    for argv in (
        ["--train-sessions", "200", "--overfit", "32", "--gate-prefix", "G"],
        ["--train-sessions", "200", "--limit", "50", "--gate-prefix", "G"],
        ["--train-sessions", "200", "--smoke", "--gate-prefix", "G"],
        ["--train-sessions", "200"],  # no gate prefix: would be graded by Q/R
        ["--train-sessions", "200", "--gate-prefix", "T"],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


def test_stage_g_fit_reads_the_declared_subset_when_it_is_larger_than_the_cap(stage):
    """§57: "fits the subset" is the sessions it was trained on, not the first 200.

    §49.6 capped the stage-P fit readout at 200 sessions for cost; on a
    400-session arm those are a sample *of* the subset, so the gate must read
    ``train_fit_subset`` when the report carries it (and fall back when it does not).
    """
    capped_only = _subset_report(stage, fit=0.95)
    assert "train_fit_subset" not in capped_only["results"]
    assert stage.gate_values(capped_only)["G1_fits_the_subset"] is True

    under = _subset_report(stage, fit=0.95)
    under["results"]["train_fit_subset"] = {"exact": 0.80}
    assert stage.gate_values(under)["G1_fits_the_subset"] is False

    over = _subset_report(stage, fit=0.95)
    over["results"]["train_fit_subset"] = {"exact": 0.9125}
    assert stage.gate_values(over)["G1_fits_the_subset"] is True

    # the capped readout alone cannot lift a failing subset over the floor
    mixed = _subset_report(stage, fit=0.10)
    mixed["results"]["train_fit_subset"] = {"exact": 0.10}
    assert stage.gate_values(mixed)["G1_fits_the_subset"] is False


# --------------------------------------------------------------------------- #
# §60: the weighted region loss
# --------------------------------------------------------------------------- #
def _fake_core(stage, torch):
    """A core whose logits are ``h`` and whose step adds the consumed token.

    The region loss is arithmetic over log-probabilities; with random weights the
    losing candidates are tens of nats behind and the cross-entropy rounds to
    zero, which would let a broken implementation pass. This core makes the
    numbers exact (bias ``token % 5`` at every position, ``+1`` on the consumed
    token) so the restricted softmax, the target, and the padding mask are all
    observable in the result.
    """

    class Fake:
        _torch = torch

        def __init__(self):
            self.bias = torch.arange(stage.VOCAB_SIZE, dtype=torch.float32) % 5

        def token_logits(self, view):
            return view["h"]

        def consume(self, tokens, view):
            return {
                "h": view["h"]
                + torch.nn.functional.one_hot(tokens, stage.VOCAB_SIZE).to(view["h"].dtype)
            }

    return Fake()


def _fake_boundary(stage, core, rows):
    import torch

    return {"h": core.bias.unsqueeze(0).repeat(rows, 1)}


def _manual_log_prob(stage, core, view, tokens):
    """Teacher-forced log p(tokens) for row 0 of ``view``."""
    import torch
    import torch.nn.functional as functional

    total = view["h"].new_zeros(())
    cursor = view
    for token in tokens:
        log_probs = functional.log_softmax(core.token_logits(cursor), dim=-1)
        total = total + log_probs[0, token]
        cursor = core.consume(
            torch.as_tensor([token], dtype=torch.long, device=cursor["h"].device), cursor
        )
    return total


def test_region_loss_is_the_answer_loss_restricted_to_the_candidates(stage):
    """The softmax runs over the roster, not over 259 byte tokens."""
    import torch

    core = _fake_core(stage, torch)
    boundary = _fake_boundary(stage, core, 1)
    view = stage._decode_view(boundary)
    candidates = ["Alex", "David", "Kevin"]
    produced = stage._candidate_region_loss(
        core, boundary, [candidates], [stage.candidates_tokens("Kevin")]
    )[0]

    scores = torch.stack(
        [_manual_log_prob(stage, core, view, stage.candidates_tokens(name)) for name in candidates]
    )
    expected = -scores[-1] + torch.logsumexp(scores, dim=0)
    assert float(produced) == pytest.approx(float(expected), rel=1e-5)
    # a real value, not a rounded-to-zero one: the fake core keeps the
    # candidates within a few nats of each other
    assert 0.1 < float(produced) < 20.0

    # a one-name "region" is exactly zero by construction (nothing to choose)
    assert float(
        stage._candidate_region_loss(core, boundary, [["Alex"]], [stage.candidates_tokens("Alex")])[
            0
        ]
    ) == pytest.approx(0.0, abs=1e-6)


def test_region_loss_masks_short_names_and_moves_each_candidate_independently(stage):
    """Names of different byte lengths are scored on their own bytes only."""
    import torch

    core = _fake_core(stage, torch)
    boundary = _fake_boundary(stage, core, 1)
    view = stage._decode_view(boundary)
    target = stage.candidates_tokens("Alex")
    produced = stage._candidate_region_loss(core, boundary, [["Alex", "Bartholomew"]], [target])[0]

    short = _manual_log_prob(stage, core, view, target)
    long_name = _manual_log_prob(stage, core, view, stage.candidates_tokens("Bartholomew"))
    expected = -short + torch.logsumexp(torch.stack([short, long_name]), dim=0)
    assert float(produced) == pytest.approx(float(expected), rel=1e-5)
    # the alternative is 7 bytes longer and the fake core makes every extra
    # token unlikely, so the two scores are far apart - if the masked positions
    # leaked into the score this equality above would not hold
    assert abs(float(short) - float(long_name)) > 1.0

    # and the alternative is actually what moves the loss: a different name of a
    # different length gives a different value
    other = stage._candidate_region_loss(core, boundary, [["Alex", "Zed"]], [target])[0]
    assert float(other) != pytest.approx(float(produced))


def test_region_loss_refuses_a_target_that_is_not_in_the_candidate_set(stage):
    """The corpus's derive() puts the culprit in C; a mismatch is a bug, not a loss."""
    import torch

    core = _fake_core(stage, torch)
    boundary = _fake_boundary(stage, core, 1)
    with pytest.raises(SystemExit):
        stage._candidate_region_loss(
            core, boundary, [["Alex", "David"]], [stage.candidates_tokens("Kevin")]
        )


def test_region_loss_reads_a_store_boundary_not_only_h(stage):
    """§60 runs on the per-turn store, whose boundary is a tensor mapping.

    A `_select` that only moved `h` would leave the store on the batch's rows and
    score candidate *i* against sample 0's store - wrong, and silent. This pins
    the restricted CE against a hand computation on the same boundary.
    """
    import torch

    core = stage.build_core(hidden=8, emb=4, device="cpu", kind="turnstore")
    core.eval()
    boundaries = []
    stage.run_session(
        core,
        [[[3, 4, 5], [6, 7]], [[9, 10], [11, 12, 13]]],
        [[60.0, 120.0], [60.0, 120.0]],
        boundaries=boundaries,
    )
    early = boundaries[0]
    assert set(stage._decode_view(early)) > {"h"}  # h + the store

    candidates = ["Alex", "Bartholomew"]
    target = stage.candidates_tokens("Alex")
    produced = stage._candidate_region_loss(core, early, [candidates, candidates], [target, target])
    with torch.no_grad():
        first = _manual_log_prob(stage, core, stage._select(early, torch.tensor([0])), target)
        second = _manual_log_prob(stage, core, stage._select(early, torch.tensor([1])), target)
        long_first = _manual_log_prob(
            stage,
            core,
            stage._select(early, torch.tensor([0])),
            stage.candidates_tokens("Bartholomew"),
        )
    long_second = _manual_log_prob(
        stage, core, stage._select(early, torch.tensor([1])), stage.candidates_tokens("Bartholomew")
    )
    assert float(produced[0]) == pytest.approx(
        float(-first + torch.logsumexp(torch.stack([first, long_first]), dim=0)), rel=1e-4
    )
    assert float(produced[1]) == pytest.approx(
        float(-second + torch.logsumexp(torch.stack([second, long_second]), dim=0)), rel=1e-4
    )
    # and the store has to move with the row: scoring row 1 against row 0's
    # store gives a different log-probability (the fresh gating makes it small,
    # but it is far above float32 noise at this magnitude)
    mixed = dict(stage._decode_view(early))
    mixed["h"] = mixed["h"][1:2]
    for key in ("k", "v", "mask"):
        if key in mixed:
            mixed[key] = mixed[key][0:1]
    with torch.no_grad():
        leaked = _manual_log_prob(stage, core, mixed, target)
    assert abs(float(leaked) - float(second)) > 1e-5


def test_weighted_region_weights_each_boundary_by_one_over_roster_width(stage, monkeypatch):
    """``aux = Σ w·CE / Σ w`` with ``w = 1/|C|`` (not a plain mean over samples)."""
    import torch

    core = _fake_core(stage, torch)
    answers = [[1, 2, 3], [4, 5]]
    wide = ["A", "B", "C", "D", "E", "F", "G", "H"]
    sets = [[["A", "B"], wide], [["A", "B", "C", "D"], wide]]
    calls = []

    def fake(_core, boundary, names, targets):
        calls.append((len(boundary["h"]), [len(row) for row in names]))
        value = 1.0 if len(calls) == 1 else 3.0
        return torch.full((len(names),), value)

    monkeypatch.setattr(stage, "_candidate_region_loss", fake)
    aux = stage._weighted_region_auxiliary(
        core, [{"h": torch.zeros(2, 8)}, {"h": torch.zeros(2, 8)}], answers, sets
    )
    # boundary 0: 1/2 + 1/4 = 0.75, boundary 1: 1/8 + 1/8 = 0.25
    expected = (1.0 * 0.75 + 3.0 * 0.25) / (0.75 + 0.25)
    assert calls == [(2, [2, 4]), (2, [8, 8])]
    assert float(aux) == pytest.approx(expected)
    assert float(aux) != pytest.approx(2.0)  # a plain mean over boundaries


def test_a_boundary_with_no_choice_is_skipped_not_scored_as_zero(stage, monkeypatch):
    """``|C| < 2`` has a zero gradient; counting it would only dilute the rest."""
    import torch

    core = _fake_core(stage, torch)
    calls = []

    def fake(_core, boundary, names, targets):
        calls.append([len(row) for row in names])
        return torch.full((len(names),), 2.0)

    monkeypatch.setattr(stage, "_candidate_region_loss", fake)
    aux = stage._weighted_region_auxiliary(
        core,
        [{"h": torch.zeros(2, 8)}, {"h": torch.zeros(2, 8)}],
        [[1, 2], [3, 4]],
        [[["A", "B"], None], [["C"], None]],
    )
    # the size-1 entry and the None boundary are both skipped: only the real
    # two-name choice is scored
    assert calls == [[2]]
    assert float(aux) == pytest.approx(2.0)

    assert (
        stage._weighted_region_auxiliary(
            core, [{"h": torch.zeros(2, 8)}], [[1, 2], [3, 4]], [[None], [None]]
        )
        is None
    )


def test_training_loss_routes_candidate_sets_to_the_region_term(stage):
    """The main term is still the last boundary; the auxiliary is the region CE."""
    import torch

    core = _fake_core(stage, torch)
    early = _fake_boundary(stage, core, 2)
    final = _fake_boundary(stage, core, 2)
    answers = [stage.candidates_tokens("Alex"), stage.candidates_tokens("Kevin")]
    sets = [[["Alex", "David"]], [["Kevin", "Lena"]]]
    total, main_loss, aux_loss = stage._training_loss(
        core, [early, final], answers, 1.0, None, sets
    )
    expected_main = stage._answer_loss(core, final, answers)
    expected_aux = stage._weighted_region_auxiliary(core, [early], answers, sets)
    assert torch.allclose(main_loss, expected_main, atol=1e-6)
    assert torch.allclose(aux_loss, expected_aux, atol=1e-6)
    assert torch.allclose(total, main_loss + aux_loss, atol=1e-6)

    # λ=0 keeps stage P's objective: no region term is computed at all
    total0, _, aux0 = stage._training_loss(core, [early, final], answers, 0.0, None, sets)
    assert aux0 is None
    assert torch.allclose(total0, stage._answer_loss(core, final, answers), atol=1e-6)


def test_build_samples_records_the_candidate_sets_of_every_earlier_boundary(stage, corpus):
    session = corpus["heldout"][0]
    rows = stage.build_samples(
        [session], seed=stage.SEED, control=None, region_module=corpus["module"]
    )
    sets = rows[0]["candidate_sets"]
    assert len(sets) == len(session["turns"]) - 1
    actors = set(session["environment"]["actors"])
    for candidates in sets:
        if candidates is None:
            continue
        assert len(candidates) >= 2
        assert len(set(candidates)) == len(candidates)
        assert set(candidates) <= actors
    # the roster is early; by the last boundary the prefix names the culprit
    assert sets[-1] is None
    assert rows[0]["answer"] == stage.answer_ids(session)

    # and it is absent unless asked for (stage P/Q reports stay reproducible)
    plain = stage.build_samples([session], seed=stage.SEED, control=None)
    assert "candidate_sets" not in plain[0]


def test_region_stats_records_what_the_objective_scores(stage):
    samples = [
        {"candidate_sets": [["A", "B"], None, ["A", "B", "C"]]},
        {"candidate_sets": [None, ["A", "B"], None]},
    ]
    stats = stage.region_stats(samples)
    assert stats == {
        "boundaries_scored": 3,
        "boundaries_skipped": 3,
        "candidate_pairs_per_epoch": 2 + 3 + 2,
        "mean_width": 2.3333,
        "max_width": 3,
    }


def test_cli_refuses_weighted_region_combinations_that_change_the_arm(stage):
    for argv in (
        [
            "--overfit",
            "1",
            "--aux-mode",
            "weighted-region",
            "--aux-loss",
            "0",
            "--core",
            "turnstore",
        ],
        [
            "--overfit",
            "1",
            "--aux-mode",
            "weighted-region",
            "--control",
            "rand",
            "--core",
            "turnstore",
        ],
        ["--overfit", "1", "--aux-mode", "weighted-region", "--core", "gru"],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


def test_summarise_records_the_in_roster_rate_and_its_content_free_expectation(stage):
    """§60.3 W3: "the prediction came from this session's roster" must be readable."""
    records = [
        {
            "session_id": "a",
            "chain": "ledger",
            "actors": 2,
            "roster": ["Alex", "Kevin"],
            "target": "Alex",
            "prediction": "Alex",
            "ranking": "Alex",
        },
        {
            "session_id": "b",
            "chain": "ledger",
            "actors": 2,
            "roster": ["Kevin", "Lena"],
            "target": "Kevin",
            "prediction": "Alex",  # a global name that is not in this roster
            "ranking": "Kevin",
        },
    ]
    block = stage.summarise(records)
    assert block["in_roster"] == 1
    assert block["in_roster_exact"] == 0.5
    # three names in the corpus, two per roster -> 2/3 by chance
    assert block["in_roster_chance"] == 0.6667
    assert "roster" not in block["samples"][0]


# --------------------------------------------------------------------------- #
# §61: the counterfactual corpus
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def counterfactual(stage):
    return stage.load_corpus(counterfactual=True)


def test_counterfactual_twin_changes_only_the_roster_turn(stage, counterfactual):
    """The claim §61 rests on: same text everywhere except the roster line.

    If a twin differed in a witness account or a badge id, the difference could
    come from the text the model reads; that is exactly what this arm must rule
    out, so the equality is asserted byte-for-byte rather than sampled.
    """
    module = stage._load_generator()
    twins = [row for row in counterfactual["train"] if row["session_meta"].get("counterfactual_of")]
    originals = {row["session_id"]: row for row in counterfactual["train"]}
    assert len(twins) == stage.COUNTERFACTUAL_STRUCTURES == 200

    for twin in twins:
        original = originals[twin["session_meta"]["counterfactual_of"]]
        roster_turn = int(original["session_meta"]["roster_turn"])
        assert twin["session_id"].endswith("_cf")
        assert twin["session_meta"]["index"] == original["session_meta"]["index"] + 10_000
        assert twin["session_meta"]["split"] == "train"
        assert twin["environment"] == original["environment"]
        assert twin["session_meta"]["timeline"] == original["session_meta"]["timeline"]
        assert len(twin["turns"]) == len(original["turns"])
        for left, right in zip(original["turns"], twin["turns"]):
            if int(left["turn_id"]) != roster_turn:
                assert left["user_input"] == right["user_input"]
        old_map = dict(module._roster_item(original)[1]["value"])
        new_map = dict(module._roster_item(twin)[1]["value"])
        assert set(old_map) == set(new_map)
        assert set(old_map.values()) == set(new_map.values())
        assert sum(old_map[key] != new_map[key] for key in old_map) == 2


def test_counterfactual_twin_is_derived_by_the_solver_and_keeps_the_trap(stage, counterfactual):
    """The swap must move the derived answer without moving the pre-correction trap."""
    module = stage._load_generator()
    twins = [row for row in counterfactual["train"] if row["session_meta"].get("counterfactual_of")]
    originals = {row["session_id"]: row for row in counterfactual["train"]}
    changed_chains = set()
    for twin in twins:
        original = originals[twin["session_meta"]["counterfactual_of"]]
        actors = twin["environment"]["actors"]
        assert module.derive(module._all_asserts(twin), actors) == [
            twin["ground_truth_oracle"]["culprit"]
        ]
        assert twin["turns"][-1]["expected_final_deduction"] == (
            twin["ground_truth_oracle"]["culprit"]
        )
        assert twin["ground_truth_oracle"]["culprit"] != (
            original["ground_truth_oracle"]["culprit"]
        )
        assert module.derive(module._pre_correction(twin), actors) == module.derive(
            module._pre_correction(original), actors
        )
        changed_chains.add(twin["ground_truth_oracle"]["chain"])
    # the twins are not all one chain: the effect is not a chain artefact
    assert changed_chains == {"apron", "badge", "ledger", "window"}


def test_counterfactual_corpus_keeps_the_registered_heldout_split(stage, counterfactual):
    """§61 must be graded on §60's held-out items, not a regenerated set."""
    meta = counterfactual["meta"]
    assert meta["counterfactual"] is True
    assert meta["heldout_digest_registered"] is True
    assert meta["heldout_digest"] == stage.HOLDOUT_DIGEST
    assert len(counterfactual["heldout"]) == stage.HOLDOUT_SESSIONS == 200
    # the original 800 structures are still there behind the pair head
    originals = [
        row for row in counterfactual["train"] if not row["session_meta"].get("counterfactual_of")
    ]
    assert len(originals) == stage.TRAIN_SESSIONS == 800


def test_counterfactual_corpus_head_is_the_interleaved_pairs(stage, counterfactual):
    head = counterfactual["train"][: stage.COUNTERFACTUAL_TRAIN_ITEMS]
    assert len(head) == 400
    for position in range(0, len(head), 2):
        original, twin = head[position], head[position + 1]
        assert twin["session_meta"]["counterfactual_of"] == original["session_id"]
        assert not original["session_meta"].get("counterfactual_of")


def test_counterfactual_corpus_passes_its_own_gates(stage, counterfactual):
    module = stage._load_generator()
    assert (
        module.validate_counterfactual(counterfactual, structures=stage.COUNTERFACTUAL_STRUCTURES)
        == []
    )
    # and the shortcut audit §49.3 already runs on the original corpus
    assert module._validate_shortcuts(counterfactual["train"] + counterfactual["heldout"]) == []


def test_counterfactual_gate_catches_a_twin_that_kept_the_culprit(stage, counterfactual):
    """A silent no-op twin would make the arm measure nothing; the gate must fire."""
    import copy

    # the corpus dict also carries the generator module, which is not deepcopyable
    broken = {
        "train": copy.deepcopy(counterfactual["train"]),
        "heldout": copy.deepcopy(counterfactual["heldout"]),
    }
    twin = broken["train"][1]
    original = broken["train"][0]
    twin["ground_truth_oracle"]["culprit"] = original["ground_truth_oracle"]["culprit"]
    problems = stage._load_generator().validate_counterfactual(
        broken, structures=stage.COUNTERFACTUAL_STRUCTURES
    )
    assert any("did not change the culprit" in problem for problem in problems)


def test_counterfactual_pair_report_counts_same_predictions_and_both_correct(stage):
    records = [
        {"session_id": "x", "target": "Alex", "prediction": "Alex"},
        {"session_id": "x_cf", "target": "Betty", "prediction": "Betty"},
        {"session_id": "y", "target": "Alex", "prediction": "Kevin"},
        {"session_id": "y_cf", "target": "Betty", "prediction": "Kevin"},
    ]
    report = stage.counterfactual_pair_report(records)
    assert report["n_pairs"] == 2
    assert report["targets_differ"] == 2
    assert report["same_prediction"] == 1
    assert report["same_prediction_rate"] == 0.5
    assert report["both_correct"] == 1
    assert report["both_correct_rate"] == 0.5
    assert report["structure_correct"] == 1
    assert report["twin_correct"] == 1


def test_cli_refuses_counterfactual_combinations_that_change_the_arm(stage):
    for argv in (
        ["--counterfactual", "--train-sessions", "200"],
        [
            "--counterfactual",
            "--train-sessions",
            "400",
            "--core",
            "turnstore",
            "--aux-loss",
            "1.0",
            "--aux-mode",
            "weighted-region",
            "--eval-limit",
            "8",
        ],
        ["--counterfactual", "--overfit", "1"],
        ["--counterfactual", "--smoke", "--control", "rand"],
        [
            "--counterfactual",
            "--train-sessions",
            "400",
            "--core",
            "gru",
            "--aux-loss",
            "1.0",
            "--aux-mode",
            "all",
        ],
        [
            "--counterfactual",
            "--train-sessions",
            "400",
            "--core",
            "turnstore",
            "--aux-loss",
            "0.0",
            "--aux-mode",
            "all",
        ],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


# --------------------------------------------------------------------------- #
# §62: the minimal binding corpus (two people, one live value)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def minimal(stage):
    return stage.load_corpus(minimal_binding=True)


def test_minimal_corpus_is_the_declared_shape(stage, minimal):
    meta = minimal["meta"]
    assert meta["minimal_binding"] is True
    assert meta["minimal_binding_structures"] == stage.MINIMAL_STRUCTURES == 200
    assert meta["minimal_binding_twins"] == stage.MINIMAL_STRUCTURES == 200
    assert meta["minimal_binding_chance"] == 0.5
    assert meta["heldout_twins"] == stage.MINIMAL_HELDOUT_ITEMS == 200
    assert len(minimal["train"]) == stage.MINIMAL_TRAIN_ITEMS == 400
    assert len(minimal["heldout"]) == stage.MINIMAL_HELDOUT_ITEMS == 200
    assert len(minimal["heldout_twins"]) == stage.MINIMAL_HELDOUT_ITEMS == 200
    # it is a separate corpus, never the registered one
    assert meta["registered_sizes_match"] is False
    assert meta["registered_digests_match"] is False
    assert meta["heldout_digest_registered"] is False


def test_minimal_corpus_is_deterministic(stage, minimal):
    again = stage.load_corpus(minimal_binding=True)
    assert again["meta"]["train_digest"] == minimal["meta"]["train_digest"]
    assert again["meta"]["heldout_digest"] == minimal["meta"]["heldout_digest"]


def test_minimal_corpus_passes_its_own_gates(stage, minimal):
    module = stage._load_generator()
    splits = {
        "train": minimal["train"],
        "heldout": minimal["heldout"],
        "heldout_twins": minimal["heldout_twins"],
    }
    assert (
        module.validate_minimal_binding(
            splits, structures=stage.MINIMAL_STRUCTURES, heldout=stage.MINIMAL_HELDOUT_ITEMS
        )
        == []
    )


def test_minimal_structure_has_two_actors_one_live_value_and_no_trap(stage, minimal):
    module = stage._load_generator()
    for session in minimal["train"][:40] + minimal["heldout"][:40]:
        actors = session["environment"]["actors"]
        assert len(actors) == 2
        assert len(session["turns"]) == 4
        roster_turn, roster_assert = module._roster_item(session)
        assert roster_turn == 1
        assert set(roster_assert["value"].values()) == set(actors)
        evidence = [
            item
            for turn in session["turns"]
            for item in turn.get("asserts", [])
            if item["kind"] in {"seen", "entry", "checkout", "access"}
        ]
        assert len(evidence) == 1 and evidence[0]["kind"] == "seen"
        live = evidence[0]["value"]
        # §63: the live value may sit first or second - §62 always wrote it second
        assert live in roster_assert["value"]
        # without the evidence turn the roster cannot answer: the question is
        # genuinely a choice between the two people
        prefix = [
            (turn["turn_id"], item)
            for turn in session["turns"]
            if int(turn["turn_id"]) <= roster_turn
            for item in turn.get("asserts", [])
        ]
        assert module.derive(prefix, actors) == sorted(actors)


def test_minimal_dead_value_never_appears_as_evidence(stage, minimal):
    for session in minimal["train"] + minimal["heldout"]:
        evidence_values = {
            item["value"]
            for turn in session["turns"]
            for item in turn.get("asserts", [])
            if item["kind"] == "seen"
        }
        roster = dict(stage._load_generator()._roster_item(session)[1]["value"])
        assert evidence_values <= set(roster)
        dead = set(roster) - evidence_values
        assert len(dead) == 1


def test_minimal_twin_differs_only_on_the_roster_line(stage, minimal):
    module = stage._load_generator()
    for original in minimal["train"][::2][:50]:
        twin = next(
            row
            for row in minimal["train"]
            if row["session_meta"].get("counterfactual_of") == original["session_id"]
        )
        assert twin["session_id"] == original["session_id"] + "_cf"
        assert twin["session_meta"]["index"] == original["session_meta"]["index"] + 10_000
        assert twin["ground_truth_oracle"]["culprit"] != original["ground_truth_oracle"]["culprit"]
        for left, right in zip(original["turns"], twin["turns"]):
            if left["turn_id"] == original["session_meta"]["roster_turn"]:
                assert left["user_input"] != right["user_input"]
            else:
                assert left["user_input"] == right["user_input"]
        old_map = dict(module._roster_item(original)[1]["value"])
        new_map = dict(module._roster_item(twin)[1]["value"])
        assert old_map != new_map
        assert set(old_map) == set(new_map)
        assert sorted(old_map.values()) == sorted(new_map.values())
        assert module.derive(module._all_asserts(twin), twin["environment"]["actors"]) == [
            twin["ground_truth_oracle"]["culprit"]
        ]


def test_minimal_heldout_twins_are_linked_and_swap_the_answer(stage, minimal):
    module = stage._load_generator()
    for structure, twin in zip(minimal["heldout"], minimal["heldout_twins"]):
        assert twin["session_meta"]["counterfactual_of"] == structure["session_id"]
        assert twin["session_id"].endswith("_cf")
        assert twin["ground_truth_oracle"]["culprit"] != structure["ground_truth_oracle"]["culprit"]
        roster_turn = structure["session_meta"]["roster_turn"]
        for left, right in zip(structure["turns"], twin["turns"]):
            if left["turn_id"] != roster_turn:
                assert left["user_input"] == right["user_input"]
        assert module.derive(module._all_asserts(twin), twin["environment"]["actors"]) == [
            twin["ground_truth_oracle"]["culprit"]
        ]


def test_minimal_pair_report_reads_two_person_pairs(stage):
    records = [
        {"session_id": "m", "target": "Hana", "prediction": "Hana"},
        {"session_id": "m_cf", "target": "Grace", "prediction": "Hana"},
        {"session_id": "n", "target": "Hana", "prediction": "Grace"},
        {"session_id": "n_cf", "target": "Grace", "prediction": "Hana"},
    ]
    report = stage.counterfactual_pair_report(records)
    assert report["n_pairs"] == 2
    assert report["same_prediction"] == 1
    assert report["both_correct"] == 0
    assert report["structure_correct"] == 1
    assert report["twin_correct"] == 0


def test_cli_refuses_minimal_binding_combinations_that_change_the_arm(stage):
    objective = ["--core", "turnstore", "--aux-loss", "1.0", "--aux-mode", "resolvable"]
    for argv in (
        # §61 and §62 are different corpora with different chance levels
        ["--minimal-binding", "--counterfactual", "--gate-prefix", "M"],
        # the registered arm is 400 items
        ["--minimal-binding", "--train-sessions", "200", "--gate-prefix", "M"],
        # the whole pair head and the whole held-out set are the test
        [
            "--minimal-binding",
            "--train-sessions",
            "400",
            "--gate-prefix",
            "M",
            *objective,
            "--eval-limit",
            "8",
        ],
        # §62 holds the objective fixed
        ["--minimal-binding", "--train-sessions", "400", "--gate-prefix", "M"],
        # a format control has no twin
        ["--minimal-binding", "--control", "rand", "--gate-prefix", "M"],
        # not a Q1 calibration
        ["--minimal-binding", "--overfit", "4", "--gate-prefix", "M"],
        # the corpus builds itself; --sessions does not apply
        ["--minimal-binding", "--sessions", "800", "--gate-prefix", "M"],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


def test_cli_requires_the_m_prefix_for_the_minimal_binding_arm(stage):
    # §63 adds M5, so the scored arm must be graded under M; a §62 report keeps
    # the prefix it recorded and stays checkable.
    with pytest.raises(SystemExit):
        stage.main(["--minimal-binding", "--train-sessions", "400", "--gate-prefix", "G"])
    with pytest.raises(SystemExit):
        stage.main(["--minimal-binding", "--train-sessions", "400"])


# --------------------------------------------------------------------------- #
# §63: the positional control (M5) and the balanced roster order
# --------------------------------------------------------------------------- #
def _culprit_position(module, session):
    _, item = module._roster_item(session)
    names = list(dict(item["value"]).values())
    return names.index(session["ground_truth_oracle"]["culprit"])


def test_balanced_corpus_puts_the_culprit_first_and_second_equally(stage, minimal):
    module = stage._load_generator()
    train = minimal["train"]
    groups = {
        "train structures": train[::2],
        "train twins": train[1::2],
        "heldout": minimal["heldout"],
        "heldout twins": minimal["heldout_twins"],
    }
    for label, rows in groups.items():
        positions = [_culprit_position(module, row) for row in rows]
        assert len(positions) == 200
        assert positions.count(0) == 100 and positions.count(1) == 100, label


def test_balanced_corpus_does_not_let_a_second_entry_reader_win(stage, minimal):
    # A "second entry" reader is right on a structure iff the culprit is second;
    # on the twin the live value's key is unchanged, so it wins the same half.
    # Across a pair that is half the items, i.e. chance for two names.
    module = stage._load_generator()
    for rows in (minimal["heldout"], minimal["heldout_twins"]):
        hits = sum(1 for row in rows if _culprit_position(module, row) == 1)
        assert hits == 100


def test_legacy_roster_order_reproduces_the_section_62_digests(stage):
    legacy = stage.load_corpus(minimal_binding=True, minimal_roster_order="culprit_second")
    assert (
        legacy["meta"]["train_digest"]
        == "6e99f629584cb0885f1e244d80db9432c3fd878d9c85fe47ebf19ab98bd06e19"
    )
    assert (
        legacy["meta"]["heldout_digest"]
        == "6e19fd0546800519eaded2601bff3dc780df32c7f385952deb8491a9f3a62561"
    )
    assert legacy["meta"]["minimal_roster_order"] == "culprit_second"
    module = stage._load_generator()
    assert all(
        _culprit_position(module, row) == 1 for row in legacy["train"][::2] + legacy["heldout"]
    )
    # the balanced corpus is a different corpus, not a relabelling
    assert (
        legacy["meta"]["train_digest"]
        != stage.load_corpus(minimal_binding=True)["meta"]["train_digest"]
    )


def test_legacy_validator_still_accepts_the_legacy_corpus(stage):
    module = stage._load_generator()
    legacy = stage.load_corpus(minimal_binding=True, minimal_roster_order="culprit_second")
    splits = {
        "train": legacy["train"],
        "heldout": legacy["heldout"],
        "heldout_twins": legacy["heldout_twins"],
    }
    assert (
        module.validate_minimal_binding(
            splits,
            structures=stage.MINIMAL_STRUCTURES,
            heldout=stage.MINIMAL_HELDOUT_ITEMS,
            roster_order="culprit_second",
        )
        == []
    )


def test_balanced_validator_rejects_a_corpus_where_the_culprit_always_sits_second(stage):
    module = stage._load_generator()
    balanced = stage.load_corpus(minimal_binding=True)
    splits = {
        "train": list(balanced["train"]),
        "heldout": list(balanced["heldout"]),
        "heldout_twins": list(balanced["heldout_twins"]),
    }
    # move every structure's culprit onto the second roster entry: the balanced
    # validator must notice that a positional reader would be free again
    for session in splits["heldout"]:
        turn, item = module._roster_item(session)
        mapping = dict(item["value"])
        culprit = session["ground_truth_oracle"]["culprit"]
        other = next(name for name in mapping.values() if name != culprit)
        flipped = {
            next(value for value, name in mapping.items() if name == culprit): culprit,
            next(value for value, name in mapping.items() if name == other): other,
        }
        item["value"] = flipped
        session["turns"][turn]["user_input"] = module._roster_text("apron", flipped)
    problems = module.validate_minimal_binding(
        splits, structures=stage.MINIMAL_STRUCTURES, heldout=stage.MINIMAL_HELDOUT_ITEMS
    )
    assert any("positional shortcut" in problem for problem in problems)


def test_reorder_roster_keeps_the_answer_and_moves_the_entries(stage):
    module = stage._load_generator()
    corpus = stage.load_corpus(minimal_binding=True)
    for session in corpus["heldout"][:40]:
        reordered = stage.reorder_roster(session, module)
        assert module.derive(
            module._all_asserts(reordered), reordered["environment"]["actors"]
        ) == [session["ground_truth_oracle"]["culprit"]]
        assert (
            reordered["ground_truth_oracle"]["culprit"] == session["ground_truth_oracle"]["culprit"]
        )
        assert _culprit_position(module, reordered) == 1 - _culprit_position(module, session)
        assert reordered["turns"][1]["user_input"] != session["turns"][1]["user_input"]
        for left, right in zip(session["turns"], reordered["turns"]):
            if left["turn_id"] != session["session_meta"]["roster_turn"]:
                assert left["user_input"] == right["user_input"]


def _minimal_report(prefix="M", **overrides):
    pair = {
        "n_pairs": 200,
        "same_prediction": 0,
        "both_correct": 200,
        "structure_correct": 200,
        "twin_correct": 200,
        "targets_differ": 200,
    }
    report = {
        "config": {"gate_prefix": prefix, "aux_lambda": 1.0},
        "results": {
            "train_fit_subset": {"exact": 1.0},
            "full": {"exact": 1.0, "wilson_lower": 0.9812, "chance": 0.5},
        },
        "cost": {"params": 168150, "train_seconds": 1845.2, "device": "cpu"},
        "diagnostics": {
            "minimal_pairs": dict(pair),
            "minimal_heldout_pairs": dict(pair),
            "minimal_roster_permutation": {"exact": 0.9},
        },
    }
    for key, value in overrides.items():
        section, _, field = key.partition("__")
        if field:
            report[section][field] = value
        else:
            report[section] = value
    return report


def test_m5_reads_the_roster_permutation_control(stage):
    gates = stage.gate_values(_minimal_report())
    assert set(gates) == {
        "M1_fits_the_declared_items",
        "M2_heldout_beats_chance",
        "M3_pairs_recorded",
        "M4_cost_recorded",
        "M5_answer_follows_the_mapping",
    }
    assert gates["M5_answer_follows_the_mapping"] is True
    assert stage.verdict(gates) is True

    positional = _minimal_report()
    positional["diagnostics"]["minimal_roster_permutation"] = {
        "exact": 0.0,
        "follows_second_entry": 200,
        "follows_second_entry_rate": 1.0,
    }
    gates = stage.gate_values(positional)
    assert gates["M5_answer_follows_the_mapping"] is False
    assert stage.verdict(gates) is False


def test_m5_is_unreadable_when_the_arm_does_not_fit(stage):
    report = _minimal_report()
    report["results"]["train_fit_subset"] = {"exact": 0.5}
    gates = stage.gate_values(report)
    assert gates["M1_fits_the_declared_items"] is False
    assert gates["M5_answer_follows_the_mapping"] is None
    assert stage.verdict(gates) is False


def test_m5_is_false_when_the_control_was_not_run(stage):
    report = _minimal_report()
    del report["diagnostics"]["minimal_roster_permutation"]
    gates = stage.gate_values(report)
    assert gates["M5_answer_follows_the_mapping"] is False


def test_roster_permutation_report_reads_a_positional_model(stage):
    module = stage._load_generator()
    corpus = stage.load_corpus(minimal_binding=True)
    sessions = corpus["heldout"][:20]

    class FakeCore:
        def __getattr__(self, name):
            raise AttributeError(name)

    # drive `evaluate` through its own module hook: a positional reader answers
    # the second roster entry of the *reordered* session, so it gets every twin
    # answer right and every structure answer wrong - the §62 shape.
    original_evaluate = stage.evaluate

    def fake_evaluate(core, rows, variant, module=None, read_at="token"):
        out = []
        for row in rows:
            names = list(dict(module._roster_item(row)[1]["value"]).values())
            out.append(
                {
                    "session_id": row["session_id"],
                    "target": row["ground_truth_oracle"]["culprit"],
                    "prediction": names[-1],
                    "ranking": names[-1],
                }
            )
        return out

    stage.evaluate = fake_evaluate
    try:
        report = stage.roster_permutation_report(FakeCore(), sessions, module=module)
    finally:
        stage.evaluate = original_evaluate
    assert report["n"] == 20
    assert report["follows_second_entry"] == 20
    assert report["follows_second_entry_rate"] == 1.0
    assert 0 <= report["correct"] <= 20


# --------------------------------------------------------------------------- #
# §64: order augmentation (the same structure in both roster orders)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def order_augmented(stage):
    return stage.load_corpus(minimal_binding=True, order_augmented=True)


def test_order_augmented_corpus_is_the_declared_shape(stage, order_augmented):
    meta = order_augmented["meta"]
    assert meta["minimal_binding"] is True
    assert meta["minimal_order_augmented"] is True
    assert meta["minimal_roster_order"] == "balanced"
    assert meta["minimal_binding_structures"] == stage.MINIMAL_STRUCTURES == 200
    assert meta["minimal_binding_twins"] == stage.MINIMAL_STRUCTURES == 200
    assert meta["minimal_order_twins"] == stage.MINIMAL_STRUCTURES == 200
    assert len(order_augmented["train"]) == 400
    assert len(order_augmented["heldout"]) == 200
    assert len(order_augmented["heldout_twins"]) == 200
    # held-out is untouched, so its digest must equal the §63 corpus's digest
    balanced = stage.load_corpus(minimal_binding=True)
    assert meta["heldout_digest"] == balanced["meta"]["heldout_digest"]
    # the training split is a different corpus, not a relabelling
    assert meta["train_digest"] != balanced["meta"]["train_digest"]


def test_order_augmented_twin_reverses_only_the_roster_and_keeps_the_answer(stage, order_augmented):
    module = stage._load_generator()
    train = order_augmented["train"]
    for original, twin in zip(train[::2][:40], train[1::2][:40]):
        assert twin["session_id"] == original["session_id"] + "_ro"
        assert twin["session_meta"]["order_augmented_of"] == original["session_id"]
        original_map = dict(module._roster_item(original)[1]["value"])
        twin_map = dict(module._roster_item(twin)[1]["value"])
        assert twin_map == original_map
        assert list(twin_map) == list(reversed(list(original_map)))
        assert twin["ground_truth_oracle"]["culprit"] == original["ground_truth_oracle"]["culprit"]
        assert module.derive(module._all_asserts(twin), twin["environment"]["actors"]) == [
            twin["ground_truth_oracle"]["culprit"]
        ]
        for left, right in zip(original["turns"], twin["turns"]):
            if int(left["turn_id"]) != int(original["session_meta"]["roster_turn"]):
                assert left["user_input"] == right["user_input"]
        assert original["turns"][1]["user_input"] != twin["turns"][1]["user_input"]


def test_order_augmented_positions_are_balanced_in_both_halves(stage, order_augmented):
    module = stage._load_generator()
    positions = [_culprit_position(module, row) for row in order_augmented["train"]]
    assert positions[:200].count(0) == 100 and positions[:200].count(1) == 100
    assert positions[200:].count(0) == 100 and positions[200:].count(1) == 100


def test_order_augmented_validator_accepts_the_corpus(stage, order_augmented):
    module = stage._load_generator()
    splits = {
        "train": order_augmented["train"],
        "heldout": order_augmented["heldout"],
        "heldout_twins": order_augmented["heldout_twins"],
    }
    assert (
        module.validate_minimal_binding(
            splits,
            structures=stage.MINIMAL_STRUCTURES,
            heldout=stage.MINIMAL_HELDOUT_ITEMS,
            order_augmented=True,
        )
        == []
    )
    # the §63 validator must not accept an order-augmented corpus as a name-swap one
    problems = module.validate_minimal_binding(
        splits, structures=stage.MINIMAL_STRUCTURES, heldout=stage.MINIMAL_HELDOUT_ITEMS
    )
    assert any(
        "expected 200 twins" in problem or "is not the twin" in problem for problem in problems
    )


def test_order_augmented_validator_rejects_a_twin_that_keeps_the_order(stage, order_augmented):
    module = stage._load_generator()
    splits = {
        "train": list(order_augmented["train"]),
        "heldout": order_augmented["heldout"],
        "heldout_twins": order_augmented["heldout_twins"],
    }
    original, twin = splits["train"][0], splits["train"][1]
    turn, item = module._roster_item(twin)
    # revert the twin to the original order, in the asserts and in the rendered line
    _, original_item = module._roster_item(original)
    item["value"] = dict(original_item["value"])
    twin["turns"][turn]["user_input"] = original["turns"][turn]["user_input"]
    problems = module.validate_minimal_binding(
        splits,
        structures=stage.MINIMAL_STRUCTURES,
        heldout=stage.MINIMAL_HELDOUT_ITEMS,
        order_augmented=True,
    )
    assert any("did not reverse the roster entries" in problem for problem in problems)


def test_m3_accepts_the_order_pair_reading(stage):
    report = _minimal_report()
    report["diagnostics"]["minimal_order_pairs"] = report["diagnostics"].pop("minimal_pairs")
    # the order twin's answer is its structure's, so targets_differ is 0 by design
    report["diagnostics"]["minimal_order_pairs"]["targets_differ"] = 0
    gates = stage.gate_values(report)
    assert gates["M3_pairs_recorded"] is True


def test_roster_permutation_report_records_the_order_retention(stage):
    module = stage._load_generator()
    corpus = stage.load_corpus(minimal_binding=True)
    sessions = corpus["heldout"][:20]
    original_evaluate = stage.evaluate

    def make_fake(literal):
        """A reader that answers the mapping, or one that memorised its entry order.

        A pure position rule is at chance on a balanced corpus in both orders, so
        the only model retention can separate is one that learned the literal
        order: it answers the culprit when the roster is in the order it was
        trained on and the other person when the entries are reversed.
        """
        known_order = {}

        def fake_evaluate(core, rows, variant, module=None, read_at="token"):
            out = []
            for row in rows:
                _, item = module._roster_item(row)
                mapping = dict(item["value"])
                names = list(mapping.values())
                culprit = row["ground_truth_oracle"]["culprit"]
                if not literal:
                    answer = culprit
                else:
                    order = tuple(mapping)
                    known = known_order.setdefault(row["session_id"], order)
                    if order == known:
                        answer = culprit
                    else:
                        answer = next(name for name in names if name != culprit)
                out.append(
                    {
                        "session_id": row["session_id"],
                        "target": culprit,
                        "prediction": answer,
                        "ranking": answer,
                    }
                )
            return out

        return fake_evaluate

    class FakeCore:
        def __getattr__(self, name):
            raise AttributeError(name)

    try:
        stage.evaluate = make_fake(literal=False)
        reader = stage.roster_permutation_report(FakeCore(), sessions, module=module)
        assert reader["original_exact"] == 1.0
        assert reader["exact"] == 1.0
        assert reader["retention"] == 1.0

        stage.evaluate = make_fake(literal=True)
        literal = stage.roster_permutation_report(FakeCore(), sessions, module=module)
        assert literal["original_exact"] == 1.0
        assert literal["exact"] == 0.0
        assert literal["retention"] == 0.0
    finally:
        stage.evaluate = original_evaluate


def test_cli_order_augmentation_requires_the_minimal_corpus(stage):
    with pytest.raises(SystemExit):
        stage.main(["--order-augmented", "--train-sessions", "400", "--gate-prefix", "M"])


def test_cli_order_augmentation_refuses_other_corpora_and_calibrations(stage):
    objective = ["--core", "turnstore", "--aux-loss", "1.0", "--aux-mode", "resolvable"]
    for argv in (
        ["--minimal-binding", "--order-augmented", "--counterfactual", "--gate-prefix", "M"],
        [
            "--minimal-binding",
            "--order-augmented",
            "--train-sessions",
            "200",
            "--gate-prefix",
            "M",
            *objective,
        ],
        [
            "--minimal-binding",
            "--order-augmented",
            "--train-sessions",
            "400",
            "--gate-prefix",
            "M",
            *objective,
            "--overfit",
            "4",
        ],
        [
            "--minimal-binding",
            "--order-augmented",
            "--train-sessions",
            "400",
            "--gate-prefix",
            "M",
            *objective,
            "--eval-limit",
            "8",
        ],
        [
            "--minimal-binding",
            "--order-augmented",
            "--train-sessions",
            "400",
            "--gate-prefix",
            "G",
            *objective,
        ],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


# --------------------------------------------------------------------------- #
# §65: capacity curve (roster size 2/3/4/5, everything else held fixed)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def curve(stage):
    return {
        size: stage.load_corpus(minimal_binding=True, order_augmented=True, roster_size=size)
        for size in stage.MINIMAL_ROSTER_SIZES
    }


def test_roster_size_two_is_the_registered_corpus_byte_for_byte(stage, curve):
    """§65 must not disturb the corpora §62-§64 were graded on."""
    balanced = stage.load_corpus(minimal_binding=True)
    augmented = stage.load_corpus(minimal_binding=True, order_augmented=True)
    assert curve[2]["meta"]["train_digest"] == augmented["meta"]["train_digest"]
    assert curve[2]["meta"]["heldout_digest"] == augmented["meta"]["heldout_digest"]
    assert balanced["meta"]["train_digest"] != augmented["meta"]["train_digest"]
    assert balanced["meta"]["heldout_digest"] == augmented["meta"]["heldout_digest"]


def test_roster_sizes_are_the_declared_curve(stage):
    assert tuple(stage.MINIMAL_ROSTER_SIZES) == (2, 3, 4, 5)


def test_each_rung_holds_items_steps_and_split_shape_fixed(stage, curve):
    for size, corpus in curve.items():
        meta = corpus["meta"]
        assert meta["minimal_roster_size"] == size
        assert meta["minimal_binding"] is True
        assert meta["minimal_order_augmented"] is True
        assert meta["minimal_binding_structures"] == stage.MINIMAL_STRUCTURES == 200
        assert meta["minimal_binding_twins"] == stage.MINIMAL_STRUCTURES == 200
        assert meta["minimal_order_twins"] == stage.MINIMAL_STRUCTURES == 200
        assert len(corpus["train"]) == 400
        assert len(corpus["heldout"]) == 200
        assert len(corpus["heldout_twins"]) == 200
        # a guess has k options, and the M2 gate reads this field
        assert meta["minimal_binding_chance"] == round(1.0 / size, 4)


def test_each_rung_lists_exactly_that_many_people(stage, curve):
    module = stage._load_generator()
    for size, corpus in curve.items():
        for session in corpus["train"][:20] + corpus["heldout"][:20]:
            actors = list(session["environment"]["actors"])
            mapping = dict(module._roster_item(session)[1]["value"])
            assert len(actors) == size
            assert len(mapping) == size
            assert set(mapping.values()) == set(actors)
            assert session["session_meta"]["slots"] == len(actors) + 3


def test_each_rung_is_position_balanced_in_both_halves(stage, curve):
    module = stage._load_generator()
    for size, corpus in curve.items():
        for rows, label in ((corpus["train"][::2], "train"), (corpus["heldout"], "heldout")):
            positions = [_culprit_position(module, row) for row in rows]
            counts = [positions.count(slot) for slot in range(size)]
            assert sum(counts) == len(rows), label
            assert max(counts) - min(counts) <= 1, (size, label, counts)


def test_each_rung_derives_its_culprit_from_the_roster_only(stage, curve):
    module = stage._load_generator()
    for size, corpus in curve.items():
        for session in corpus["train"][::2][:30] + corpus["heldout"][:30]:
            actors = list(session["environment"]["actors"])
            assert module.derive(module._all_asserts(session), actors) == [
                session["ground_truth_oracle"]["culprit"]
            ]


def test_validator_accepts_every_rung(stage, curve):
    for size, corpus in curve.items():
        splits = {
            "train": corpus["train"],
            "heldout": corpus["heldout"],
            "heldout_twins": corpus["heldout_twins"],
        }
        module = stage._load_generator()
        assert (
            module.validate_minimal_binding(
                splits,
                structures=stage.MINIMAL_STRUCTURES,
                heldout=stage.MINIMAL_HELDOUT_ITEMS,
                order_augmented=True,
                roster_size=size,
            )
            == []
        )


def test_validator_rejects_a_rung_with_a_free_slot(stage, curve):
    """The guard §65 rests on: no roster slot may hold the culprit more often."""
    module = stage._load_generator()
    corpus = curve[4]
    # the fixture is module-scoped, so the damage must not leak into later tests
    splits = {
        "train": [json.loads(json.dumps(row)) for row in corpus["train"]],
        "heldout": [json.loads(json.dumps(row)) for row in corpus["heldout"]],
        "heldout_twins": [json.loads(json.dumps(row)) for row in corpus["heldout_twins"]],
    }
    # force every held-out culprit into slot 0 (swap the roster's first two
    # entries wherever it is not there)
    for session in splits["heldout"]:
        for _ in range(4):
            turn, item = module._roster_item(session)
            mapping = dict(item["value"])
            names = list(mapping.values())
            culprit = session["ground_truth_oracle"]["culprit"]
            if names.index(culprit) == 0:
                break
            values = list(mapping)
            culprit_value = values[names.index(culprit)]
            first_value = values[0]
            mapping[first_value], mapping[culprit_value] = (
                mapping[culprit_value],
                mapping[first_value],
            )
            item["value"] = dict(mapping)
            session["turns"][turn]["user_input"] = module._roster_text("apron", mapping)
    problems = module.validate_minimal_binding(
        splits,
        structures=stage.MINIMAL_STRUCTURES,
        heldout=stage.MINIMAL_HELDOUT_ITEMS,
        order_augmented=True,
        roster_size=4,
    )
    assert any("roster slot counts" in problem for problem in problems)


def test_name_swap_twin_still_changes_the_answer_on_wider_rosters(stage, curve):
    """§65 generalised the swap: the twin must always name someone else."""
    module = stage._load_generator()
    for size, corpus in curve.items():
        for session, twin in zip(corpus["heldout"][:40], corpus["heldout_twins"][:40]):
            original_map = dict(module._roster_item(session)[1]["value"])
            twin_map = dict(module._roster_item(twin)[1]["value"])
            assert set(original_map) == set(twin_map)
            assert original_map != twin_map
            assert (
                twin["ground_truth_oracle"]["culprit"] != session["ground_truth_oracle"]["culprit"]
            )
            assert module.derive(module._all_asserts(twin), twin["environment"]["actors"]) == [
                twin["ground_truth_oracle"]["culprit"]
            ]


def test_roster_size_rejects_values_outside_the_curve(stage):
    module = stage._load_generator()
    for size in (1, 6):
        with pytest.raises(ValueError):
            module.build_minimal_binding(roster_size=size)
    with pytest.raises(ValueError):
        module.build_minimal_binding(roster_size=3, roster_order="culprit_second")


def test_roster_permutation_report_records_the_roster_size(stage):
    module = stage._load_generator()
    corpus = stage.load_corpus(minimal_binding=True, order_augmented=True, roster_size=5)
    sessions = corpus["heldout"][:20]
    original_evaluate = stage.evaluate

    def fake_evaluate(core, rows, variant, module=None, read_at="token"):
        out = []
        for row in rows:
            _, item = module._roster_item(row)
            names = list(dict(item["value"]).values())
            out.append(
                {
                    "session_id": row["session_id"],
                    "target": row["ground_truth_oracle"]["culprit"],
                    "prediction": names[-1],
                    "ranking": names[-1],
                }
            )
        return out

    class FakeCore:
        def __getattr__(self, name):
            raise AttributeError(name)

    try:
        stage.evaluate = fake_evaluate
        reader = stage.roster_permutation_report(FakeCore(), sessions, module=module)
    finally:
        stage.evaluate = original_evaluate
    assert reader["roster_size"] == 5
    assert reader["follows_last_entry"] == len(sessions)
    # the legacy key keeps carrying the same count for §62-§64's two names
    assert reader["follows_second_entry"] == reader["follows_last_entry"]


def test_m2_scales_with_the_report_own_chance(stage):
    """§65 changes nothing in the gate: it reads the corpus's chance, not 0.5."""
    report = _minimal_report()
    report["results"]["full"]["chance"] = 0.3333
    report["results"]["full"]["wilson_lower"] = 0.40
    assert stage.gate_values(report)["M2_heldout_beats_chance"] is True
    report["results"]["full"]["wilson_lower"] = 0.30
    assert stage.gate_values(report)["M2_heldout_beats_chance"] is False


def test_cli_roster_size_requires_the_minimal_corpus(stage):
    with pytest.raises(SystemExit):
        stage.main(["--roster-size", "3", "--gate-prefix", "M"])


def test_cli_roster_size_requires_the_order_augmented_corpus(stage):
    with pytest.raises(SystemExit):
        stage.main(["--roster-size", "3", "--minimal-binding", "--gate-prefix", "M"])


def test_cli_roster_size_rejects_values_outside_the_curve(stage):
    with pytest.raises(SystemExit):
        stage.main(
            [
                "--roster-size",
                "6",
                "--minimal-binding",
                "--order-augmented",
                "--gate-prefix",
                "M",
            ]
        )


def test_cli_roster_size_three_runs_the_registered_arm(stage):
    if not (REPO_ROOT / stage.L_CHECKPOINT).exists():
        pytest.skip("the stage-L checkpoint is a gitignored artifact")
    """The declared k=3 command is accepted (smoke, so nothing is scored)."""
    stage.main(
        [
            "--minimal-binding",
            "--order-augmented",
            "--roster-size",
            "3",
            "--smoke",
            "--core",
            "turnstore",
            "--aux-loss",
            "1.0",
            "--aux-mode",
            "resolvable",
            "--gate-prefix",
            "M",
            "--device",
            "cpu",
            "--out",
            str(Path(tempfile.mkdtemp(prefix="pantry65-"))),
        ]
    )


# --------------------------------------------------------------------------- #
# §83: the read taken at the evidence boundary and carried through the decode
# --------------------------------------------------------------------------- #
def _store_boundaries(stage, corpus, *, seed=59, sessions=2):
    """`sessions` real sessions run on a store arm, with every boundary kept."""
    core = stage.build_core(hidden=8, emb=4, device="cpu", kind="turnstore", seed=seed)
    rows = corpus["heldout"][:sessions]
    boundaries: list = []
    stage.run_session(
        core,
        [stage.turn_tokens(session) for session in rows],
        [stage.turn_gaps(session) for session in rows],
        boundaries=boundaries,
    )
    return core, rows, boundaries


def test_read_at_token_is_bitwise_the_registered_objective(stage, corpus):
    """The default arm must be the computation every earlier stage trained."""
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    answers = [stage.answer_ids(session) for session in rows]
    default = stage._training_loss(core, boundaries, answers, 1.0)
    explicit = stage._training_loss(core, boundaries, answers, 1.0, read_at="token")
    assert torch.equal(default[0], explicit[0])
    assert torch.equal(default[1], explicit[1])
    assert torch.equal(default[2], explicit[2])


def test_decode_view_at_token_carries_nothing(stage, corpus):
    core, _, boundaries = _store_boundaries(stage, corpus)
    for index in (0, 1, len(boundaries) - 1):
        view = stage._decode_view_at(core, boundaries, index, "token")
        assert view == stage._decode_view(boundaries[index])
        assert "read" not in view


def test_read_at_boundary_carries_the_read_from_the_previous_boundary(stage, corpus):
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    for index in range(1, len(boundaries)):
        view = stage._decode_view_at(core, boundaries, index, "boundary")
        expected = core.read_vector(stage._decode_view(boundaries[index - 1]))
        assert torch.equal(view["read"], expected)
        # the state being decoded is still this boundary's, not the earlier one
        assert torch.equal(view["h"], stage._decode_view(boundaries[index])["h"])
        assert torch.equal(view["k"], stage._decode_view(boundaries[index])["k"])


def test_read_at_boundary_has_a_zero_read_before_the_first_boundary(stage, corpus):
    """Nothing has been written yet, so the carried read is ``memory=False``'s zero."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    view = stage._decode_view_at(core, boundaries, 0, "boundary")
    assert torch.equal(view["read"], torch.zeros_like(view["read"]))
    assert view["read"].shape == (view["h"].shape[0], core.value_dim)


def test_read_at_boundary_changes_the_answer_loss(stage, corpus):
    """The carried read must reach the decode, not sit unused in the view."""
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    answers = [stage.answer_ids(session) for session in rows]
    _, main_token, _ = stage._training_loss(core, boundaries, answers, 0.0)
    _, main_boundary, _ = stage._training_loss(core, boundaries, answers, 0.0, read_at="boundary")
    manual = stage._answer_loss(
        core, stage._decode_view_at(core, boundaries, len(boundaries) - 1, "boundary"), answers
    )
    assert torch.equal(main_boundary, manual)
    assert not torch.equal(main_token, main_boundary)


def test_read_at_boundary_reaches_every_auxiliary_boundary(stage, corpus):
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    answers = [stage.answer_ids(session) for session in rows]
    manual = sum(
        stage._answer_loss(
            core, stage._decode_view_at(core, boundaries, index, "boundary"), answers
        )
        for index in range(len(boundaries) - 1)
    ) / (len(boundaries) - 1)
    total, main, aux = stage._training_loss(core, boundaries, answers, 1.0, read_at="boundary")
    assert torch.allclose(aux, manual, atol=1e-6)
    assert torch.allclose(total, main + manual, atol=1e-6)


def test_decode_view_at_rejects_an_unknown_read_point(stage, corpus):
    core, _, boundaries = _store_boundaries(stage, corpus)
    with pytest.raises(ValueError):
        stage._decode_view_at(core, boundaries, 1, "turn")


def test_evaluate_decodes_with_the_carried_read(stage, corpus, monkeypatch):
    """`evaluate` must hand `generate_bytes` the same view the loss trained."""
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    seen = []
    original = stage.generate_bytes

    def spy(core_arg, record, limit=stage.MAX_ANSWER_BYTES):
        seen.append((record, "read" in record))
        return original(core_arg, record, limit=limit)

    monkeypatch.setattr(stage, "generate_bytes", spy)
    module = stage._load_generator()
    stage.evaluate(core, rows, "full", module=module, batch=len(rows), read_at="boundary")
    assert len(seen) == 1  # one decode per batch, and the batch is every row
    assert seen[0][1] is True
    assert seen[0][0]["read"].shape[0] == len(rows)

    seen.clear()
    stage.evaluate(core, rows, "full", module=module, batch=len(rows), read_at="token")
    assert len(seen) == 1
    assert seen[0][1] is False


def test_generate_bytes_holds_one_read_for_the_whole_decode(stage, corpus):
    """The carried vector is what `token_logits` sees at every step, not just step 0."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    view = stage._decode_view_at(core, boundaries, len(boundaries) - 1, "boundary")
    held = view["read"]
    advanced = core.consume(torch.zeros(view["h"].shape[0], dtype=torch.long), view)
    assert torch.equal(core.read_vector(advanced), held)


def test_cli_refuses_read_at_boundary_without_a_turnstore(stage):
    for argv in (
        ["--overfit", "1", "--read-at", "boundary"],
        ["--overfit", "1", "--core", "tokencache", "--read-at", "boundary"],
        ["--overfit", "1", "--core", "gru", "--read-at", "boundary"],
    ):
        with pytest.raises(SystemExit):
            stage.main(argv)


def test_cli_accepts_read_at_boundary_on_the_store_arm(stage):
    if not (REPO_ROOT / stage.L_CHECKPOINT).exists():
        pytest.skip("the stage-L checkpoint is a gitignored artifact")
    """Same store, same budget: the registered treatment is a valid command."""
    stage.main(
        [
            "--minimal-binding",
            "--order-augmented",
            "--roster-size",
            "2",
            "--smoke",
            "--core",
            "turnstore",
            "--address",
            "item",
            "--read-at",
            "boundary",
            "--aux-loss",
            "1.0",
            "--aux-mode",
            "weighted-region",
            "--gate-prefix",
            "M",
            "--device",
            "cpu",
            "--out",
            str(Path(tempfile.mkdtemp(prefix="pantry83-"))),
        ]
    )


# --------------------------------------------------------------------------- #
# §84: the read taken at the decode's own boundary and held through it
# --------------------------------------------------------------------------- #
def test_read_at_question_carries_the_read_from_its_own_boundary(stage, corpus):
    """The held vector is this boundary's own read, and the state is untouched."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    for index in range(len(boundaries)):
        view = stage._decode_view_at(core, boundaries, index, "question")
        expected = core.read_vector(stage._decode_view(boundaries[index]))
        assert torch.equal(view["read"], expected)
        assert torch.equal(view["h"], stage._decode_view(boundaries[index])["h"])
        assert torch.equal(view["k"], stage._decode_view(boundaries[index])["k"])


def test_read_at_question_is_the_token_arms_first_read(stage, corpus):
    """Holding the read must not change the vector the token arm starts from."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    last = len(boundaries) - 1
    question = stage._decode_view_at(core, boundaries, last, "question")
    token = stage._decode_view_at(core, boundaries, last, "token")
    assert torch.equal(question["read"], core.read_vector(token))


def test_read_at_question_differs_from_the_boundary_read(stage, corpus):
    """§84's only change is that the question turn's write is in the store."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    last = len(boundaries) - 1
    question = stage._decode_view_at(core, boundaries, last, "question")
    boundary = stage._decode_view_at(core, boundaries, last, "boundary")
    assert not torch.equal(question["read"], boundary["read"])


def test_read_at_question_has_no_zero_read_at_index_zero(stage, corpus):
    """Index 0 is the first boundary *after* its write, so its read is real."""
    torch = pytest.importorskip("torch")
    core, _, boundaries = _store_boundaries(stage, corpus)
    view = stage._decode_view_at(core, boundaries, 0, "question")
    assert not torch.equal(view["read"], torch.zeros_like(view["read"]))


def test_read_at_question_changes_the_answer_loss(stage, corpus):
    """The question read must reach the decode and differ from both other arms."""
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    answers = [stage.answer_ids(session) for session in rows]
    _, main_token, _ = stage._training_loss(core, boundaries, answers, 0.0)
    _, main_question, _ = stage._training_loss(core, boundaries, answers, 0.0, read_at="question")
    _, main_boundary, _ = stage._training_loss(core, boundaries, answers, 0.0, read_at="boundary")
    manual = stage._answer_loss(
        core, stage._decode_view_at(core, boundaries, len(boundaries) - 1, "question"), answers
    )
    assert torch.equal(main_question, manual)
    assert not torch.equal(main_token, main_question)
    assert not torch.equal(main_boundary, main_question)


def test_read_at_question_reaches_every_auxiliary_boundary(stage, corpus):
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    answers = [stage.answer_ids(session) for session in rows]
    manual = sum(
        stage._answer_loss(
            core, stage._decode_view_at(core, boundaries, index, "question"), answers
        )
        for index in range(len(boundaries) - 1)
    ) / (len(boundaries) - 1)
    total, main, aux = stage._training_loss(core, boundaries, answers, 1.0, read_at="question")
    assert torch.allclose(aux, manual, atol=1e-6)
    assert torch.allclose(total, main + manual, atol=1e-6)


def test_evaluate_decodes_with_the_question_read(stage, corpus, monkeypatch):
    """`evaluate` hands `generate_bytes` this boundary's read, held."""
    torch = pytest.importorskip("torch")
    core, rows, boundaries = _store_boundaries(stage, corpus)
    seen = []
    original = stage.generate_bytes

    def spy(core_arg, record, limit=stage.MAX_ANSWER_BYTES):
        seen.append((record, "read" in record))
        return original(core_arg, record, limit=limit)

    monkeypatch.setattr(stage, "generate_bytes", spy)
    module = stage._load_generator()
    stage.evaluate(core, rows, "full", module=module, batch=len(rows), read_at="question")
    assert len(seen) == 1
    assert seen[0][1] is True
    expected = core.read_vector(stage._decode_view(boundaries[len(boundaries) - 1]))
    assert torch.equal(seen[0][0]["read"], expected)


def test_cli_accepts_read_at_question_on_the_store_arm(stage):
    if not (REPO_ROOT / stage.L_CHECKPOINT).exists():
        pytest.skip("the stage-L checkpoint is a gitignored artifact")
    """Same store, same budget: §84's treatment is a valid command."""
    stage.main(
        [
            "--minimal-binding",
            "--order-augmented",
            "--roster-size",
            "2",
            "--smoke",
            "--core",
            "turnstore",
            "--address",
            "item",
            "--read-at",
            "question",
            "--aux-loss",
            "1.0",
            "--aux-mode",
            "weighted-region",
            "--gate-prefix",
            "M",
            "--device",
            "cpu",
            "--out",
            str(Path(tempfile.mkdtemp(prefix="pantry84-"))),
        ]
    )
