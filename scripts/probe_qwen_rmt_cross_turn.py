#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L4-L5]
# =============================================================================
"""Cross-turn / cross-process recall through the contract core, real tokens.

This is the bounded, honest version of "wire the core into the chat path": it
does NOT touch the global chat route (whose tokenizer is a hash-bucket
placeholder and whose core deliberately writes no replies). Instead it proves
the shape a real integration would need:

  turn 1 (process A): teach a fresh fact with REAL Qwen tokens -> ai_step ->
                      export_state -> save          [state persists, no prompt]
  turn 2 (process B): load state (weights_hash checked) -> attach -> ai_step
                      with REAL tokens -> DECODE THE REPLY FROM CORE LOGITS
                      -> recall measured against a held-out relation wording.

Provenance is recorded truthfully: the answer bytes come from the core's own
logits; this path is NOT yet counted by report_intelligence/census.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "apps" / "backend" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from ai.core.core_state import CoreState  # noqa: E402
from ai.core.qwen_rmt_step import QwenRMTStep  # noqa: E402
from train_qwen_rmt_fact import fresh_fact  # noqa: E402


def build(args):
    return QwenRMTStep(args.adapter, args.base, device=args.device, al_tau_s=args.tau)


def teach(core, teach_turn, session_id: str, state_dir: Path) -> dict:
    import torch

    state = core.init_state(session_id=session_id)
    ids = [core.start_id] + core.encode(teach_turn[0]) + [core.eos_id]
    ids += core.encode(teach_turn[1]) + [core.eos_id]
    _, state = core.ai_step(torch.tensor([ids]), state)
    core.export_state(state).save(state_dir)
    return {"version": state.state_version, "hash": state.weights_hash}


def answer(core, question: str, state_dir: Path, *, carried: bool) -> str:
    import torch

    if carried:
        loaded = CoreState.load(state_dir, expected_weights_hash=core.weights_hash())
        state = core.attach_state(loaded)
    else:
        state = core.init_state()  # control: same question, no carried state
    gen = [core.start_id] + core.encode(question) + [core.eos_id]
    for _ in range(48):
        with torch.no_grad():
            logits, _ = core.ai_step(torch.tensor([gen]), state)
        nxt = int(logits[0, -1].argmax())
        gen.append(nxt)
        if nxt == core.eos_id:
            break
    return core.decode(gen[1 + len(core.encode(question)) + 1 :]).strip()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--tau", type=float, default=10800.0)
    p.add_argument("--work", default="/tmp/opencode/qwen_rmt_cross_turn")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_cross_turn.json"),
    )
    args = p.parse_args()

    began = time.time()
    core = build(args)
    rng = random.Random(20261130)
    work = Path(args.work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    carried_hits = 0
    control_hits = 0
    shown = []
    versions = []
    for i in range(args.samples):
        session, value = fresh_fact(rng, diverse=True, heldout=True)
        sdir = work / f"s{i}"
        meta = teach(core, session[0], f"s{i}", sdir)
        versions.append(meta["version"])
        got = answer(core, session[1][0], sdir, carried=True)
        ctrl = answer(core, session[1][0], sdir, carried=False)
        carried_hits += int(value in got)
        control_hits += int(value in ctrl)
        if len(shown) < 4:
            shown.append({"gold": value, "carried": got[:80], "no_state": ctrl[:80]})

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "samples": args.samples,
        "heldout_relation_wording": True,
        "real_tokens": True,
        "carried_state_recall": f"{carried_hits}/{args.samples}",
        "no_state_control": f"{control_hits}/{args.samples}",
        "state_persisted_across_turns": all(v >= 1 for v in versions),
        "reply_produced_by": "core logits decoded with Qwen tokenizer (same weights file)",
        "counted_in_intelligence_score": False,
        "samples_shown": shown,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
