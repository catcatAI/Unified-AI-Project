#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Contract probe for the one-model state core (T4 restart + T5 cycle switch).

Uses the SAME trained adapter and the SAME state object through both entry
points. No new scoring definition: this adds the two missing R4 pieces to the
state evidence that already had T1 (ablation) measured separately.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from ai.core.core_state import CoreState  # noqa: E402
from ai.core.qwen_rmt_step import QwenRMTStep  # noqa: E402
from train_qwen_rmt_fact import fresh_fact  # noqa: E402


def teach_and_question(core, rng, samples: int, dt_s: float | None):
    """Fresh facts -> teach turn -> optional al_step -> question."""
    import torch

    hits = 0
    shown = []
    for _ in range(samples):
        session, value = fresh_fact(rng, diverse=True, heldout=True)
        teach, ask = session[0], session[1]
        state = core.init_state()
        # teaching turn (write): user + reply, both ended with EOS
        t = [core.start_id] + core.encode(teach[0]) + [core.eos_id]
        t += core.encode(teach[1]) + [core.eos_id]
        _, state = core.ai_step(torch.tensor([t]), state)
        if dt_s is not None:
            state = core.al_step(dt_s, state)
        q = [core.start_id] + core.encode(ask[0]) + [core.eos_id]
        gen = list(q)
        for _ in range(48):
            with torch.no_grad():
                logits, _ = core.ai_step(torch.tensor([gen]), state)
            nxt = int(logits[0, -1].argmax())
            gen.append(nxt)
            if nxt == core.eos_id:
                break
        got = core.decode(gen[len(q) :]).strip()
        ok = value in got
        hits += int(ok)
        if len(shown) < 2:
            shown.append({"gold": value, "got": got[:80], "ok": ok})
    return hits, shown


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=6)
    p.add_argument("--tau", type=float, default=10800.0, help="al_step decay time constant (s)")
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_contract.json")
    )
    args = p.parse_args()

    began = time.time()
    import random

    core = QwenRMTStep(args.adapter, args.base, device=args.device, al_tau_s=args.tau)
    rng = random.Random(20261130)

    # R1: one weights hash, shared by both entry points.
    s0 = core.init_state(user_id="u1", session_id="s1")
    r1 = s0.weights_hash == core.weights_hash()

    # R3: refuse a foreign state (kind mismatch + weights_hash mismatch).
    refusals = []
    try:
        other = core.init_state()
        other.model_kind = "gru"
        core.attach_state(other)
    except Exception as exc:
        refusals.append(type(exc).__name__)
    try:
        other = core.init_state()
        other.weights_hash = "sha256:" + "0" * 64
        core.attach_state(other)
    except Exception as exc:
        refusals.append(type(exc).__name__)

    # T4: save -> load -> same input; hash mismatch rejected on load.
    import torch

    t = [core.start_id] + core.encode("記住：Zakebe的出生的城市是巴黎。") + [core.eos_id]
    t += core.encode("記住囉！") + [core.eos_id]
    _, saved_state = core.ai_step(torch.tensor([t]), s0)
    with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
        core.export_state(saved_state).save(tmp)
        loaded = CoreState.load(tmp, expected_weights_hash=core.weights_hash())
        q = [core.start_id] + core.encode("Zakebe的出生的城市是什麼？") + [core.eos_id]
        gen = list(q)
        for _ in range(32):
            with torch.no_grad():
                logits, _ = core.ai_step(torch.tensor([gen]), loaded)
            nxt = int(logits[0, -1].argmax())
            gen.append(nxt)
            if nxt == core.eos_id:
                break
        restart_answer = core.decode(gen[len(q) :]).strip()
        t4_reject = False
        try:
            CoreState.load(tmp, expected_weights_hash="sha256:" + "0" * 64)
        except Exception:
            t4_reject = True
        shutil.rmtree(tmp, ignore_errors=True)

    # T5: zero-time is bitwise identity; a long dt degrades carried memory.
    zero_state = core.al_step(0.0, s0)
    t5_identity = all(
        (a == b).all() if hasattr(a, "__iter__") else a == b
        for a, b in zip(zero_state.tensors["h"].flatten(), s0.tensors["h"].flatten())
    )
    no_al, _ = teach_and_question(core, rng, args.samples, dt_s=None)
    long_al, shown = teach_and_question(core, rng, args.samples, dt_s=7200.0)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "al_tau_s": args.tau,
        "samples": args.samples,
        "R1_shared_weights_hash": r1,
        "R3_state_refusals": refusals,
        "T4_restart_answer": restart_answer[:80],
        "T4_hash_mismatch_rejected": t4_reject,
        "T5_zero_time_bitwise_identity": t5_identity,
        "T5_no_al_step": f"{no_al}/{args.samples}",
        "T5_long_dt_7200s": f"{long_al}/{args.samples}",
        "T5_direction_as_predicted": long_al <= no_al,
        "samples_shown": shown,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
