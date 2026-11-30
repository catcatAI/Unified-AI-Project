#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Experiment B behaviour surface (minimal): does canonical state CHANGE a
different model's computation?

Honest scope: we do NOT claim a new model "understands" the old individual.
The minimal falsifiable question is: when the same question is fed to two
different Native formats carrying DIFFERENT u-states, does the model's output
distribution differ? If yes, state actually participates in computation (SSCE
"state computation"); if no, the container is inert for that model.

Two arms, same GRUCore (a candidate engine), two u-states A/B with different
duty facts, both encoded through UStateAdapter into their own NativeFormat
(different model_kind/weights_hash/dim). We measure:
  - logits divergence between state-A and state-B for the SAME question
  - and that decoding each native state returns its OWN canonical items
    (container portability, already tested; rechecked here for the pair)

Pre-registered: report the divergence; a LATER trained reader would be tested
by "both arms answer a duty question >=24/30 with <=10pp gap" (registry item).
This probe only establishes the mechanism precondition: state changes output.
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

from ai.core.state_adapter import NativeFormat, UStateAdapter, _universe  # noqa: E402
from ai.core.stateful_decoder import GRUCore  # noqa: E402
from ai.core.ustate import UItem, UState  # noqa: E402


def make_state(duty: str, alt: str) -> UState:
    u = UState(identity={"name": "Angela", "role": "butler"})
    u.put("duties", UItem("inventory", duty, source="user", confidence=0.9, user_confirmed=True))
    u.put(
        "recall", UItem("preference", alt, source="inferred", confidence=0.5, model_inferred=True)
    )
    return u


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "cross_model_behavior.json")
    )
    args = p.parse_args()

    torch.manual_seed(0)
    a = make_state("every Monday", "tea")
    b = make_state("every Friday", "coffee")
    items_a, items_b = a.recoverable_items(), b.recoverable_items()
    universe = _universe(items_a + items_b)

    fmt_a = NativeFormat("engine_a", "gru", "sha256:" + "a" * 64, 256)
    fmt_b = NativeFormat("engine_b", "gru", "sha256:" + "b" * 64, 256)
    ad_a = UStateAdapter(fmt_a, universe)
    ad_b = UStateAdapter(fmt_b, universe)

    native_a = ad_a.encode(a)
    native_b = ad_b.encode(b)
    # detach model_kind/weights mismatch for the GRU reader: the GRU reads the
    # h tensor; the adapter's format identity is only for portability checks.
    core = GRUCore(token_count=64, hidden=256, emb=16, device="cpu")
    q = torch.tensor([[0, 1, 2, 3, 4]], dtype=torch.long)

    def logits_for(native):
        st = core.init_state(1, user_id="u", session_id="s")
        st.tensors["h"] = torch.as_tensor(np.asarray(native.tensors["h"]), dtype=torch.float32)
        with torch.no_grad():
            out, _ = core.ai_step(q, st)
        return out[0, -1].detach().numpy()

    la = logits_for(native_a)
    lb = logits_for(native_b)
    # cosine similarity of output distributions: 1.0 = state had NO effect
    cos = float(np.dot(la, lb) / (np.linalg.norm(la) * np.linalg.norm(lb) + 1e-8))
    l2 = float(np.linalg.norm(la - lb))
    argmax_a, argmax_b = int(np.argmax(la)), int(np.argmax(lb))

    # container portability recheck for this exact pair
    round_a = {(i.key, i.value) for i in ad_a.decode(native_a)}
    round_b = {(i.key, i.value) for i in ad_b.decode(native_b)}
    expected_a = {(i.key, i.value) for i in items_a}
    expected_b = {(i.key, i.value) for i in items_b}

    report = {
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "experiment": "B behaviour surface — does canonical state change a model's output?",
        "output_cosine_A_vs_B": round(cos, 6),
        "output_l2_distance": round(l2, 6),
        "top_token_A": argmax_a,
        "top_token_B": argmax_b,
        "output_changed_by_state": cos < 0.999,
        "container_roundtrip_A": round_a == expected_a,
        "container_roundtrip_B": round_b == expected_b,
        "honest_scope": (
            "state changes output = mechanism precondition; NOT an answer. "
            "A trained reader must still be tested for >=24/30 duty accuracy."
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
