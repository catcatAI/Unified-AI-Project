"""DSDC receiving-point observation at the ``CoreStep`` boundary.

This module only *records* what the model interface returned. A plain
``(logits, state)`` return is ``RETURN_OBSERVED``: it is never turned into a
T1/T2 trigger. A model-requested trigger exists only when the interface
carries an explicit structured request, which the current ``CoreStep``
contract does not provide (see ``model_request`` below).

The record is a JSON-safe dict shaped for the Mainspace contract
(``applications.unified_ai.trigger_contracts``); admission and any memory I/O
belong to the DCCC, not here.
"""
from __future__ import annotations

from typing import Any

CLAIM_RETURN_OBSERVED = "return_observed"
CLAIM_MODEL_REQUESTED = "model_requested"

#: Keys of the observation record; the Mainspace ``ReturnObservation``
#: contract mirrors this schema (kept in sync by tests on both sides).
OBSERVATION_KEYS = (
    "receiver",
    "claim",
    "session_id",
    "task_id",
    "step_id",
    "state_version",
    "has_logits",
    "logits_shape",
    "has_state",
    "returned_state_is_input",
    "model_request",
)


def observe_ai_step(
    *,
    session_id: str,
    task_id: str,
    step_id: int,
    state_version: int,
    returned: Any,
    input_state: Any,
) -> dict:
    """Describe one ``ai_step`` return without interpreting it as a request."""
    if not isinstance(returned, tuple) or len(returned) != 2:
        raise ValueError("ai_step must return (logits, state)")
    logits, returned_state = returned
    logits_shape = list(logits.shape) if hasattr(logits, "shape") else None
    return {
        "receiver": "ai_step",
        "claim": CLAIM_RETURN_OBSERVED,
        "session_id": session_id,
        "task_id": task_id,
        "step_id": step_id,
        "state_version": state_version,
        "has_logits": logits is not None,
        "logits_shape": logits_shape,
        "has_state": returned_state is not None,
        "returned_state_is_input": returned_state is input_state,
        # The CoreStep contract has no channel for a structured memory
        # request, so there is nothing to record here yet.
        "model_request": None,
    }
