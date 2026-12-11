#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Stage 1 (and 1b) of CONTENT_ADDRESS_PREREG_2026-12-01: is an ADDRESS key there?

No training happens here. The question is only: do Qwen RMT's own hidden states
carry something that ties a fact's WRITE to the same fact's (a) re-phrasing and
(b) question? Content addressing needs that before any write-rule change: the
lab's `slots_hard` (0.963) stands on a comparable key at write AND read time,
and RMT's `mem_write` has no key/value split at all.

Four key spaces, all read-only:

  mean / last      raw hidden states of the write/ask block
                   (mean of the non-special tokens / the last one)
  mean_c / last_c  the same keys after subtracting leave-one-sample-out μ,
                   i.e. after removing the shared direction that makes every
                   raw key cosine-similar to every other one (Stage 1b, §2.4)

Pre-registered gates (identical for all four, all three must hold):

  S1-a  re-phrasing top-1 within the 4 writes of a session   >= 108/120 (0.90)
  S1-b  mean cross-fact cosine (collapse check)              <= 0.50
  S1-c  question -> its fact's write top-1                   >= 90/120 (0.75)

S1-a is NOT "a key identifies itself" (cos(k,k)=1 is degenerate). It is: write
the same fact with a DIFFERENT relation phrasing and check the second write
lands on the first write's address -- the necessary condition for hit-overwrite.

Exit code 0 when at least one key space passes, 1 otherwise. A failure is a
result, not an error: it means "read-only addressing does not exist here".
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from train_qwen_rmt_fact import ATTRS, RELATIONS, entity  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402

KEYS = ("mean", "last")
SPACES = ("mean", "last", "mean_c", "last_c")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter",
        default=str(
            REPO / "data" / "artifacts" / "hf_upload" / "angela-qwen-rmt" / "adapter_sweet.pt"
        ),
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--seed", type=int, default=20261201)
    p.add_argument("--samples", type=int, default=30)
    p.add_argument("--facts", type=int, default=4)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--no-center", action="store_true", help="skip the Stage 1b spaces")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "rmt_addressing.json")
    )
    p.add_argument(
        "--dump-features",
        default=None,
        help="optional path: save the raw per-session keys (torch file) for later read-only analyses",
    )
    args = p.parse_args()

    began = time.time()
    base = AutoModelForCausalLM.from_pretrained(
        args.base, dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    payload = torch.load(args.adapter, map_location="cpu", weights_only=False)
    model = GatedQwenRMT(base, int(payload.get("memory", 32)), slots=int(payload.get("slots", 1)))
    model.load_state_dict(payload["state_dict"], strict=False)
    model = model.to(torch.device(args.device)).eval()
    read_len = model.slots * model.memory

    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)  # noqa: E731
    sid = tok.convert_tokens_to_ids("<|im_start|>")
    eid = tok.convert_tokens_to_ids("<|im_end|>")

    def hidden(text: str, state):
        """Forward one text; return (keys, state_after) for the input block."""
        ids = [sid] + enc(text) + [eid]
        with torch.no_grad():
            _, new_state, hs = model(
                torch.tensor([ids], device=model.device), state, return_hs=True
            )
        blk = hs[0, read_len : read_len + len(ids), :]
        keep = [j for j, t in enumerate(ids) if t not in (sid, eid)]
        if not keep:
            keep = list(range(len(ids)))
        sel = blk[keep]
        return {
            "mean": F.normalize(sel.mean(dim=0), dim=-1),
            "last": F.normalize(sel[-1], dim=-1),
        }, new_state

    rng = random.Random(args.seed)
    per_sample = []
    shown = []
    for _ in range(args.samples):
        # Random attributes per fact (may repeat): the real read task does not
        # give each fact a distinct attribute, so neither does this probe.
        ent = [entity(rng) for _ in range(args.facts)]
        attr = [rng.choice(list(ATTRS)) for _ in range(args.facts)]
        val = [rng.choice(ATTRS[a]) for a in attr]
        teach1 = [
            RELATIONS[a]["train"][0][0].format(e=e, a=a, v=v) for e, a, v in zip(ent, attr, val)
        ]
        teach2 = [
            RELATIONS[a]["train"][1][0].format(e=e, a=a, v=v) for e, a, v in zip(ent, attr, val)
        ]
        ask = [RELATIONS[a]["train"][0][1].format(e=e, a=a) for e, a in zip(ent, attr)]

        state = None
        first = []
        for text in teach1:  # accumulate a real session state
            keys, state = hidden(text, state)
            first.append(keys)
        second = [hidden(t, state)[0] for t in teach2]
        asked = [hidden(t, state)[0] for t in ask]
        per_sample.append(
            {
                "w1": {n: torch.stack([f[n] for f in first]) for n in KEYS},
                "w2": {n: torch.stack([s[n] for s in second]) for n in KEYS},
                "q": {n: torch.stack([a[n] for a in asked]) for n in KEYS},
            }
        )
        if len(shown) < 2:
            shown.append({"teach": teach1, "retell": teach2, "ask": ask})

    if args.dump_features:
        # Raw (already unit-normalised) keys, one row per session. Saved BEFORE
        # centering so later analyses can recompute the exact same LOO μ.
        dump = {
            "adapter": args.adapter,
            "seed": args.seed,
            "samples": args.samples,
            "facts": args.facts,
            "keys": {
                f"{slot}_{name}": torch.stack([s[slot][name] for s in per_sample])
                for slot in ("w1", "w2", "q")
                for name in KEYS
            },
        }
        target = Path(args.dump_features)
        target.parent.mkdir(parents=True, exist_ok=True)
        torch.save(dump, target)
        print(f"features dumped: {target}")

    # Stage 1b: remove the shared direction. μ is the mean of the OTHER samples'
    # write keys (leave-one-sample-out), so the measured sample never sets μ.
    triples = {n: [(s["w1"][n], s["w2"][n], s["q"][n]) for s in per_sample] for n in KEYS}
    if not args.no_center:
        for n in KEYS:
            w1_all = [s["w1"][n] for s in per_sample]
            centered = []
            for i in range(len(w1_all)):
                others = torch.cat([w1_all[j] for j in range(len(w1_all)) if j != i], dim=0)
                mu = others.mean(dim=0)
                centered.append(
                    tuple(
                        F.normalize(per_sample[i][slot][n] - mu, dim=-1)
                        for slot in ("w1", "w2", "q")
                    )
                )
            triples[n + "_c"] = centered

    spaces = [s for s in SPACES if s in triples]
    report = {}
    passed = []
    for name in spaces:
        retell = query = n = 0
        intra: list = []
        cross: list = []
        for w1, w2, qk in triples[name]:
            sim = w1 @ w2.T  # [facts, facts]; diagonal = same fact, re-phrased
            idx = torch.arange(w1.shape[0])
            retell += int((sim.argmax(dim=1) == idx).sum())
            query += int(((qk @ w1.T).argmax(dim=1) == idx).sum())
            n += int(w1.shape[0])
            intra.extend(sim.diagonal().tolist())
            cross.extend(sim[~torch.eye(w1.shape[0], dtype=torch.bool)].tolist())
        mean_intra = sum(intra) / max(1, len(intra))
        mean_cross = sum(cross) / max(1, len(cross))
        gap = mean_intra - mean_cross
        tau = round((mean_intra + mean_cross) / 2, 3) if gap > 0.05 else None
        ok = retell / n >= 0.90 and mean_cross <= 0.50 and query / n >= 0.75
        report[name] = {
            "retell_top1": f"{retell}/{n}",
            "query_top1": f"{query}/{n}",
            "mean_intra_cos": round(mean_intra, 4),
            "mean_cross_cos": round(mean_cross, 4),
            "gap": round(gap, 4),
            "tau_candidate": tau,
            "passes_pre_registered_gates": ok,
        }
        if ok:
            passed.append(name)

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "adapter": args.adapter,
        "seed": args.seed,
        "samples": args.samples,
        "facts_per_session": args.facts,
        "chance_top1": round(1 / args.facts, 4),
        "keys": report,
        "usable_key_functions": passed,
        "stage1_pass": bool(passed),
        "centering": (
            None
            if args.no_center
            else "leave-one-sample-out mean of write keys subtracted, then renormalised"
        ),
        "pre_registered": "docs/06-project-management/CONTENT_ADDRESS_PREREG_2026-12-01.md §2.2, §2.4",
        "honest_note": (
            "S1-a is re-phrasing stability (different relation wording, same fact), "
            "not cos(k,k)=1 self-identification. No training was performed. "
            "The *_c spaces were added AFTER the raw failure and kept the same gates."
        ),
        "samples_shown": shown,
        "seconds": round(time.time() - began, 1),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(text)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
