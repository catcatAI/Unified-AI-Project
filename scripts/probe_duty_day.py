#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""E2 one-day smoke: duty continuity with history vs persistent state.

DUTY_LIFE_PLAN §10 step 1, SCALED DOWN to 1 day (6 events) before any 7-day run.
Two mechanisms, SAME model/adapter, SAME events, SAME final quiz:

  A history : each quiz question gets the full event history in context.
  B state   : events written ONCE into RMT state, then each quiz question reads
              that SAME state (6 reuses -> E1b crossover ~8, near break-even).

Events (one "day"): 3 taught facts + a correction (new value overrides an old
one) + a no-instruction gap + a continuation question. Final quiz asks the
3 facts, including the corrected one. This measures duty-memory correctness
and cost, NOT autonomy/identity (those are later layers).

Pre-registered (written before run):
  * B correctness >= A correctness - 1/3 (no catastrophic loss from state)
  * report B/A cumulative latency + tokens honestly; crossover may need >6
    reuses (E1b) -- if B cost > A at 6 reuses, say so, do not extend post hoc.
  * core score unchanged; this is a capability measurement, not scoring.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402

from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402


def make_day(rng: random.Random):
    """6 events: 3 facts, a correction, an idle gap, a continuation.

    HONEST NOTE (2026-11-30): despite the file/probe name "duty_day", the quiz
    below asks "{who}的{attr}是什麼？" -- FACT RECALL, not duty continuity.
    What this measures is multi-event (incl. correction/idle) fact retention,
    NOT whether an individual maintains a duty. Do not cite this as evidence
    of duty/role continuity. A real duty probe must ask duty/commitment items.
    """
    who = [entity(rng) for _ in range(3)]
    events = []
    answers = {}
    for i in range(3):
        attr = list(ATTRS)[i]
        v1 = rng.choice(ATTRS[attr])
        events.append((f"記住：{who[i]}的{attr}是{v1}。", "記住囉！"))
        answers[attr] = v1
    # correction: override the FIRST fact's value
    attr0 = list(ATTRS)[0]
    v2 = rng.choice([x for x in ATTRS[attr0] if x != answers[attr0]])
    events.append((f"更正：{who[0]}的{attr0}其實是{v2}。", "了解，已更正。"))
    answers[attr0] = v2  # new value wins
    events.append(("", ""))  # idle gap (no instruction)
    # continuation: restate a later fact (reuse)
    events.append((f"順便提醒，{who[2]}的{list(ATTRS)[2]}是{answers[list(ATTRS)[2]]}。", "好。"))
    quiz = []
    for idx, attr in enumerate(list(ATTRS)[:3]):
        quiz.append((f"{who[idx]}的{attr}是什麼？", answers[attr]))
    return events, quiz


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--max-gen", type=int, default=32)
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "duty_day_smoke.json"),
    )
    args = p.parse_args()

    base = AutoModelForCausalLM.from_pretrained(
        args.base, dtype=torch.float32, trust_remote_code=True
    )
    peft = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.adapter, map_location="cpu", weights_only=False)
    rmt = GatedQwenRMT(peft, int(payload.get("memory", 32)), slots=int(payload.get("slots", 1)))
    rmt.load_state_dict(payload["state_dict"], strict=False)
    rmt = rmt.to(torch.device(args.device))
    rmt.eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    start, eos = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(20261205)

    def answer(ids: list, state) -> str:
        g = list(ids)
        s = state
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, s = rmt(torch.tensor([g], device=rmt.device), s)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    def answer_plain(ids: list) -> str:
        """A control: full history via the PLAIN language path (no RMT memory).
        Fairness: A_history must not be distorted by the adapter's write-memory
        reacting to a long prompt (GPT-caught issue)."""
        g = list(ids)
        with torch.no_grad(), peft.disable_adapter():
            for _ in range(args.max_gen):
                logits = peft(input_ids=torch.tensor([g], device=rmt.device)).logits
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    def answer_state_off(ids: list) -> str:
        """Fair control (GPT 2026-11-30): SAME adapter / LoRA / write-memory,
        ONLY the read-memory zeroed. So A2 vs B differ solely in state read."""
        g = list(ids)
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), None, state_off=True)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    hits = {"A_history": 0, "A2_same_lora_state_off": 0, "B_state": 0}
    costs = {"A_history": [], "A2_same_lora_state_off": [], "B_state": []}
    total_q = 0
    for _ in range(args.samples):
        events, quiz = make_day(rng)

        # B: write all events into state ONCE (6 events -> state reused at quiz)
        t0 = time.perf_counter()
        state = None
        for u, a in events:
            if not u:
                continue
            t = [start] + enc(u) + [eos] + enc(a) + [eos]
            with torch.no_grad():
                _, state = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        write_cost = time.perf_counter() - t0

        for q, gold in quiz:
            total_q += 1
            q_ids = [start] + enc(q) + [eos]
            # A: full history in context
            hist = []
            for u, a in events:
                if u:
                    hist += [start] + enc(u) + [eos] + enc(a) + [eos]
            t0 = time.perf_counter()
            got_a = answer_plain(hist + q_ids)  # plain LM, no memory interference
            costs["A_history"].append((time.perf_counter() - t0, len(hist + q_ids)))
            hits["A_history"] += int(gold in got_a)
            # A2: same LoRA/adapter, only state read zeroed (GPT fairness arm)
            t0 = time.perf_counter()
            got_a2 = answer_state_off(hist + q_ids)
            costs["A2_same_lora_state_off"].append(
                (time.perf_counter() - t0, len(hist + q_ids) + 2 * int(payload.get("memory", 32)))
            )
            hits["A2_same_lora_state_off"] += int(gold in got_a2)
            # B: carried state (write cost amortized over quiz questions)
            t0 = time.perf_counter()
            got_b = answer(q_ids, state)
            costs["B_state"].append(
                (
                    time.perf_counter() - t0 + write_cost / len(quiz),
                    len(q_ids) + 2 * int(payload.get("memory", 32)),
                )
            )
            hits["B_state"] += int(gold in got_b)

    summary = {
        k: {
            "correct": f"{v}/{total_q}",
            "mean_latency_s": round(sum(c[0] for c in costs[k]) / len(costs[k]), 3),
            "mean_seq_tokens": round(sum(c[1] for c in costs[k]) / len(costs[k]), 1),
        }
        for k, v in hits.items()
    }
    correctness_ok = hits["B_state"] >= hits["A_history"] - total_q // 3
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples_days": args.samples,
        "quiz_questions": total_q,
        "mechanisms": summary,
        "correctness_non_catastrophic": correctness_ok,
        "pre_registered": "B correct >= A - n/3; report cost honestly (crossover may need >6 reuses)",
        "note": "1-day smoke only; not autonomy/identity; core score unchanged",
        "core_score_changed": False,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
