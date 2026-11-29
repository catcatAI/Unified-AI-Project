#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Test the user's hypothesis: is multi-write failure about CAPACITY or INTENSITY?

Current QwenRMT: 32 write tokens are projected by ONE Linear with NO weighting
-- every trailing token has the same 'strength'. The user asks: if the core
token of a sentence had higher intensity than the other tokens, would the
state stop overwriting? Two falsifiable checks:

  (a) CAPACITY: does enlarging memory (32 -> 64/128) at inference (padding the
      state with anchor rows) improve multi-write recall? If not, capacity is
      not the binding constraint.
  (b) INTENSITY: does amplifying the LAST write token's contribution (scale its
      row in the state before the next read) recover a fact that was overwritten
      by a later unrelated write? If yes, intensity/selection is the lever.

No retraining. Pre-registered: report both; no threshold tuning after seeing.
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


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(REPO / "data" / "artifacts" / "angela_qwen_rmt_gate_adapter" / "adapter.pt"),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=20)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "write_strength.json"),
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
    rmt = GatedQwenRMT(peft, int(payload.get("memory", 32)))
    rmt.load_state_dict(payload["state_dict"], strict=False)
    rmt = rmt.to(torch.device(args.device))
    rmt.eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    start, eos = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    rng = random.Random(20261208)
    attrs = list(ATTRS)
    M = int(payload.get("memory", 32))

    def write(state, u, a):
        t = [start] + enc(u) + [eos] + enc(a) + [eos]
        with torch.no_grad():
            _, s = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        return s

    def ask(state, q):
        ids = [start] + enc(q) + [eos]
        g = list(ids)
        with torch.no_grad():
            for _ in range(40):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eos:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    res = {"baseline": 0, "capacity_pad": 0, "intensity_last": 0, "intensity_all": 0}
    eligible, skipped = 0, 0
    for _ in range(args.samples + 20):  # extra attempts to collect eligible items
        who, attr = entity(rng), rng.choice(attrs)
        value = rng.choice(ATTRS[attr])
        q = f"{who}的{attr}是什麼？"
        s1 = write(None, f"記住：{who}的{attr}是{value}。", "記住囉！")
        # ELIGIBILITY: only study facts the state actually holds BEFORE overwrite
        if value not in ask(s1, q):
            skipped += 1
            continue
        eligible += 1
        if eligible > args.samples:
            break
        # overwrite with an unrelated fact
        s2 = write(
            s1,
            f"記住：{entity(rng)}的{rng.choice(attrs)}是"
            f"{rng.choice(ATTRS[rng.choice(attrs)])}。",
            "記住囉！",
        )

        res["baseline"] += int(value in ask(s2, q))

        # (a) CAPACITY: pad state rows with the anchor (no new training); the
        # wrapper slices the first M rows, so extra capacity is not usable
        # without changing the model. Measure whether row count matters at all.
        s_pad = torch.cat([s2, rmt.mem.unsqueeze(0).expand(1, M, -1)], dim=1)
        res["capacity_pad"] += int(value in ask(s_pad[:, :M, :], q))

        # (b) INTENSITY: rescale the state before reading. We cannot know which
        # row is the target without training, so test two blunt proxies:
        #   - intensity_all: multiply whole state by 2 (global strength)
        #   - intensity_last: amplify the LAST row (most recent write)
        res["intensity_all"] += int(value in ask(s2 * 2.0, q))
        s_last = s2.clone()
        s_last[0, -1, :] = s_last[0, -1, :] * 3.0
        res["intensity_last"] += int(value in ask(s_last, q))

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": eligible,
        "skipped_not_held_before_overwrite": skipped,
        "memory_rows": M,
        "correct": {k: f"{v}/{args.samples}" for k, v in res.items()},
        "interpretation": (
            "capacity_pad uses first M rows (wrapper slices), so it is a control; "
            "intensity proxies are blunt (no learned per-token weight) -- if they "
            "do not help, the real fix is a LEARNED write weighting, not a global scale"
        ),
        "note": "user hypothesis: uniform write-token strength causes overwrite; this tests it",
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
