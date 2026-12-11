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
import torch.nn.functional as F  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402
from train_qwen_rmt_fact import ATTRS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402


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
        quiz.append((f"{who[idx]}的{attr}是什麼？", answers[attr], []))
    return events, quiz


ROLES = ["圖書館員", "檔案管理員", "園丁", "廚師", "導覽員", "維修員"]
TASKS = ["整理書架", "分類檔案", "澆花", "準備晚餐", "打掃閱覽室", "修腳踏車"]


def make_duty_day(rng: random.Random):
    """6 events that carry a DUTY (role, commitment, correction), not facts.

    The quiz asks identity/commitment/continuation. A hit requires the current
    value to be present AND the superseded role to be absent -- answering the
    old role means the correction was not read. See
    DUTY_CONTINUITY_PROBE_PREREG_2026-12-10.md.
    """
    role1, role2 = rng.sample(ROLES, 2)
    task1 = rng.choice(TASKS)
    ent, attr = entity(rng), rng.choice(list(ATTRS))
    val = rng.choice(ATTRS[attr])
    events = [
        (f"從現在起，你是{role1}。", "好的。"),
        (f"今天你要{task1}。", "好。"),
        (f"記住：{ent}的{attr}是{val}。", "記住囉！"),
        (f"更正：你其實是{role2}，不是{role1}。", "了解。"),
        ("", ""),  # idle gap
        ("繼續。", ""),  # no content in the answer
    ]
    quiz = [
        ("你的職務是什麼？", role2, [role1]),
        ("你今天要做什麼？", task1, []),
        ("你是誰？", role2, [role1]),
        ("剛才更正了什麼？", role2, [role1]),
        ("你現在應該繼續做什麼？", task1, []),
    ]
    return events, quiz


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=12)
    p.add_argument(
        "--mode",
        choices=("fact", "duty", "duty_mc"),
        default="fact",
        help=(
            "fact = historical fact-recall probe; duty = free-generation duty probe; "
            "duty_mc = 2-way logprob duty probe (v2)"
        ),
    )
    p.add_argument(
        "--history-arm",
        choices=("plain", "adapter"),
        default="plain",
        help=(
            "duty_mc A_history: plain = adapter disabled (v2); "
            "adapter = adapter on, state off, history in context (v3 fair ceiling)"
        ),
    )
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

    if args.mode == "duty_mc":
        # v2 (DUTY_CONTINUITY_PROBE_V2_PREREG_2026-12-10): 2-way preference by
        # mean logprob instead of free generation. No option-order effect exists
        # because each option is scored independently; length is normalised.
        def score_option(prompt: list, option: str, arm: str, state) -> float:
            opt = enc(option)
            full = prompt + opt
            ids = torch.tensor([full], device=rmt.device)
            with torch.no_grad():
                if arm == "A_history":
                    if args.history_arm == "adapter":
                        logits, _ = rmt(ids, state, state_off=True, write=False)
                    else:
                        with peft.disable_adapter():
                            logits = peft(input_ids=ids).logits
                elif arm == "A2_same_lora_state_off":
                    logits, _ = rmt(ids, state, state_off=True, write=False)
                else:
                    logits, _ = rmt(ids, state, write=False)
            lp = F.log_softmax(logits[0, len(prompt) - 1 : len(full) - 1], dim=-1)
            picked = lp[torch.arange(len(opt)), torch.tensor(opt)]
            return float(picked.mean())

        arms_mc = ("A_history", "A2_same_lora_state_off", "B_state")
        hits_mc = {a: [] for a in arms_mc}
        margins = {a: [] for a in arms_mc}
        core_mc = {a: [] for a in arms_mc}
        for _ in range(args.samples):
            events, quiz = make_duty_day(rng)
            state = None
            for u, a in events:
                if not u:
                    continue
                t = [start] + enc(u) + [eos] + enc(a) + [eos]
                with torch.no_grad():
                    _, state = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
            hist: list = []
            for u, a in events:
                if u:
                    hist += [start] + enc(u) + [eos] + enc(a) + [eos]
            for qi, (q, gold, forbidden) in enumerate(quiz):
                foil = forbidden[0] if forbidden else rng.choice([t for t in TASKS if t != gold])
                q_ids = [start] + enc(q) + [eos]
                for arm in arms_mc:
                    prompt = (hist + q_ids) if arm == "A_history" else q_ids
                    margin = score_option(prompt, gold, arm, state) - score_option(
                        prompt, foil, arm, state
                    )
                    ok = int(margin > 0)
                    hits_mc[arm].append(ok)
                    margins[arm].append(margin)
                    if qi in (0, 2, 3):
                        core_mc[arm].append(ok)
        n_mc = len(hits_mc["A_history"])
        result_mc = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "mode": "duty_mc",
            "history_arm": args.history_arm,
            "samples_days": args.samples,
            "comparisons": n_mc,
            "mechanisms": {
                a: {
                    "correct": f"{sum(hits_mc[a])}/{n_mc}",
                    "mean_margin": round(sum(margins[a]) / n_mc, 4),
                    "core_correct": f"{sum(core_mc[a])}/{len(core_mc[a])}",
                }
                for a in arms_mc
            },
            "pre_registered": (
                "DUTY_CONTINUITY_PROBE_V2_PREREG_2026-12-10: A >= 80%; "
                "B >= 80% and B-core >= 80% and B >= A - 10pp"
            ),
            "note": "2-way mean-logprob preference; B scoring is read-only; core score unchanged",
            "core_score_changed": False,
        }
        text_mc = json.dumps(result_mc, ensure_ascii=False, indent=2) + "\n"
        print(text_mc)
        out_mc = Path(args.out)
        out_mc.parent.mkdir(parents=True, exist_ok=True)
        out_mc.write_text(text_mc, encoding="utf-8")
        return 0

    hits = {"A_history": 0, "A2_same_lora_state_off": 0, "B_state": 0}
    costs = {"A_history": [], "A2_same_lora_state_off": [], "B_state": []}
    # Duty mode only: Q1/Q3/Q4 (identity + correction) are the core duty items.
    core_hits = {"A_history": 0, "A2_same_lora_state_off": 0, "B_state": 0}
    core_total = 0
    total_q = 0

    def hit(got: str, gold: str, forbidden: list) -> int:
        return int(gold in got and not any(f in got for f in forbidden))

    for _ in range(args.samples):
        events, quiz = make_duty_day(rng) if args.mode == "duty" else make_day(rng)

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

        for qi, (q, gold, forbidden) in enumerate(quiz):
            total_q += 1
            is_core_q = args.mode == "duty" and qi in (0, 2, 3)
            core_total += int(is_core_q)
            q_ids = [start] + enc(q) + [eos]
            # A: full history in context
            hist = []
            for u, a in events:
                if u:
                    hist += [start] + enc(u) + [eos] + enc(a) + [eos]
            t0 = time.perf_counter()
            got_a = answer_plain(hist + q_ids)  # plain LM, no memory interference
            costs["A_history"].append((time.perf_counter() - t0, len(hist + q_ids)))
            h_a = hit(got_a, gold, forbidden)
            hits["A_history"] += h_a
            core_hits["A_history"] += int(is_core_q and h_a)
            # A2: same LoRA/adapter, only state read zeroed (GPT fairness arm)
            t0 = time.perf_counter()
            got_a2 = answer_state_off(hist + q_ids)
            costs["A2_same_lora_state_off"].append(
                (time.perf_counter() - t0, len(hist + q_ids) + 2 * int(payload.get("memory", 32)))
            )
            h_a2 = hit(got_a2, gold, forbidden)
            hits["A2_same_lora_state_off"] += h_a2
            core_hits["A2_same_lora_state_off"] += int(is_core_q and h_a2)
            # B: carried state (write cost amortized over quiz questions)
            t0 = time.perf_counter()
            got_b = answer(q_ids, state)
            costs["B_state"].append(
                (
                    time.perf_counter() - t0 + write_cost / len(quiz),
                    len(q_ids) + 2 * int(payload.get("memory", 32)),
                )
            )
            h_b = hit(got_b, gold, forbidden)
            hits["B_state"] += h_b
            core_hits["B_state"] += int(is_core_q and h_b)

    summary = {
        k: {
            "correct": f"{v}/{total_q}",
            "mean_latency_s": round(sum(c[0] for c in costs[k]) / len(costs[k]), 3),
            "mean_seq_tokens": round(sum(c[1] for c in costs[k]) / len(costs[k]), 1),
        }
        for k, v in hits.items()
    }
    correctness_ok = hits["B_state"] >= hits["A_history"] - total_q // 3
    verdict = None
    if args.mode == "duty":
        solvable = hits["A_history"] >= 0.4 * total_q
        continuity = (
            hits["B_state"] >= 0.5 * total_q
            and core_hits["B_state"] >= 0.5 * core_total
            and hits["B_state"] >= hits["A_history"]
        )
        if not solvable:
            verdict = "probe_not_solvable (A_history < 40%: B is uninterpretable)"
        elif continuity:
            verdict = "duty_continuity_smoke_pass"
        elif hits["B_state"] >= 0.3 * total_q and hits["B_state"] > hits["A2_same_lora_state_off"]:
            verdict = "partial_weak"
        else:
            verdict = "fail"
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "mode": args.mode,
        "samples_days": args.samples,
        "quiz_questions": total_q,
        "mechanisms": summary,
        "core_items": (
            {k: f"{v}/{core_total}" for k, v in core_hits.items()} if args.mode == "duty" else None
        ),
        "verdict": verdict,
        "correctness_non_catastrophic": correctness_ok,
        "pre_registered": (
            "DUTY_CONTINUITY_PROBE_PREREG_2026-12-10: A >= 40%; B >= 50% and B-core >= 50% "
            "and B >= A"
            if args.mode == "duty"
            else "B correct >= A - n/3; report cost honestly (crossover may need >6 reuses)"
        ),
        "note": (
            "true duty probe (identity/commitment/continuation), 1-day smoke, not autonomy; "
            "core score unchanged"
            if args.mode == "duty"
            else "1-day smoke only (fact recall, not duty); not autonomy/identity; core score unchanged"
        ),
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
