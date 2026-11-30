#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Experiment B baseline: can a state from model A be attached to model B?

SSCE charter §4 experiment B asks whether identity/duty/experience survive a
MODEL SWAP. The honest first measurement is the barrier, not a success story:

  A = GRUCore (state h, model_kind='gru', its own weights_hash)
  B = QwenRMTStep (state h, model_kind='qwen_rmt', different weights_hash)

Question: can B.attach_state(A's exported state)? Expected: REFUSED, because
attach_state checks model_kind + weights_hash. That refusal is correct (R3)
and is exactly why a Canonical/u-state -> Native adapter is needed.

Pre-registered (before run):
  * record the refusal reason for (a) direct cross-model attach, (b) same-kind
    but wrong weights_hash, (c) a native->u->native round trip on the SAME model
  * NO claim of cross-model continuity; this is a BARRIER measurement
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))

import numpy as np
import torch

from ai.core.core_state import CoreState, CoreStateError  # noqa: E402
from ai.core.stateful_decoder import GRUCore  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "cross_model_baseline.json")
    )
    args = p.parse_args()

    torch.manual_seed(0)
    gru = GRUCore(token_count=32, hidden=16, emb=8, device="cpu")
    st = gru.init_state(batch_size=1, user_id="u", session_id="s")
    exported = gru.export_state(st)

    results: dict = {}
    # (a) cross-model attach: change model_kind + weights_hash to simulate B
    fake = CoreState(
        schema_version=exported.schema_version,
        model_kind="qwen_rmt",
        weights_hash="sha256:" + "b" * 64,
        user_id=exported.user_id,
        session_id=exported.session_id,
        born_at=exported.born_at,
        last_update=exported.last_update,
        ticks=exported.ticks,
        last_dt_s=exported.last_dt_s,
        state_version=exported.state_version,
        tensors=dict(exported.tensors),
    )
    try:
        gru.attach_state(fake)
        results["cross_model_attach"] = "ACCEPTED (unexpected)"
    except CoreStateError as exc:
        results["cross_model_attach"] = f"REFUSED: {type(exc).__name__}: {str(exc)[:120]}"

    # (b) same kind but wrong weights_hash
    wrong_hash = CoreState(
        schema_version=exported.schema_version,
        model_kind="gru",
        weights_hash="sha256:" + "0" * 64,
        user_id=exported.user_id,
        session_id=exported.session_id,
        born_at=exported.born_at,
        last_update=exported.last_update,
        ticks=exported.ticks,
        last_dt_s=exported.last_dt_s,
        state_version=exported.state_version,
        tensors=dict(exported.tensors),
    )
    try:
        gru.attach_state(wrong_hash)
        results["wrong_hash_attach"] = "ACCEPTED (unexpected)"
    except CoreStateError as exc:
        results["wrong_hash_attach"] = f"REFUSED: {type(exc).__name__}"

    # (c) same-model native -> export -> attach round trip (control)
    try:
        back = gru.attach_state(exported)
        results["same_model_roundtrip"] = (
            f"OK state_version={back.state_version} " f"tensor={list(back.tensors.keys())}"
        )
    except CoreStateError as exc:
        results["same_model_roundtrip"] = f"REFUSED (unexpected): {exc}"

    report = {
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "experiment": "B baseline — cross-model state attach",
        "results": results,
        "interpretation": (
            "Cross-model attach is refused by design (R3). A Canonical/u-state -> "
            "Native adapter is required; this is NOT a bug to bypass."
        ),
        "core_score_changed": False,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
