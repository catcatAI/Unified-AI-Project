#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""freebuff's cheapest mirror: BM25 / direct-prompt vs internal state.

Current arms only compare state vs NO memory (A plain history, A2 state off,
B state). Missing: memory that is EXTERNAL but retrieved (what Mem0/Zep/Letta
do). Without that mirror, we can't say where state actually wins.

Three arms on the SAME multi-event fact-recall questions (held-out relations):
  A_plain     : plain LM with full history in context (already in duty_day)
  B_bm25      : plain LM with a BM25-retrieved subset of event lines prepended
                 (same token budget as the state's effective context, ~64 tok)
  C_state     : RMT carried state (existing B_state arm of duty_day)

BM25 is stdlib (~20 lines), NO training, NO model change. Pre-registered:
  report all three; if C_state <= B_bm25, state's value is NOT retrieval
  accuracy -- it must come from cross-session / model-swap / context-cleared
  scenarios (experiment B), which external systems also lack.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402

from probe_duty_day import make_day  # noqa: E402
from train_qwen_rmt_gate import GatedQwenRMT  # noqa: E402


def tokenize(text: str) -> list:
    return re.findall(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+", text.lower())


def bm25_score(query: str, docs: list, k1: float = 1.5, b: float = 0.75) -> list:
    q = tokenize(query)
    dl = [len(tokenize(d)) for d in docs]
    avgdl = sum(dl) / max(len(dl), 1)
    tf = [Counter(tokenize(d)) for d in docs]
    df = Counter()
    for t in tf:
        for word in set(t):
            df[word] += 1
    n = max(len(docs), 1)
    out = []
    for i, d in enumerate(docs):
        s = 0.0
        for word in q:
            if word not in tf[i]:
                continue
            idf = math.log(1 + (n - df[word] + 0.5) / (df[word] + 0.5))
            denom = tf[i][word] + k1 * (1 - b + b * dl[i] / max(avgdl, 1))
            s += idf * tf[i][word] * (k1 + 1) / denom
        out.append(s)
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--adapter", default=str(REPO / "data" / "artifacts" / "sweep" / "f3_packed" / "adapter.pt")
    )
    p.add_argument("--base", default=str(REPO / "data" / "models" / "qwen3-0.6b"))
    p.add_argument("--samples", type=int, default=12)
    p.add_argument(
        "--retrieve-lines", type=int, default=2, help="BM25 top-k event lines (token-budget proxy)"
    )
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="cpu")
    p.add_argument("--max-gen", type=int, default=32, help="max generated tokens per arm")
    p.add_argument(
        "--out", default=str(REPO / "data" / "intelligence_reports" / "bm25_mirror.json")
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
    rmt = rmt.to(torch.device(args.device)).eval()
    tok = AutoTokenizer.from_pretrained(args.base, trust_remote_code=True)
    enc = lambda t: tok.encode(t, add_special_tokens=False)
    sid, eid = (tok.convert_tokens_to_ids("<|im_start|>"), tok.convert_tokens_to_ids("<|im_end|>"))
    rng = random.Random(20261205)  # same as duty_day

    def gen_plain(ids):
        g = list(ids)
        with torch.no_grad(), peft.disable_adapter():
            for _ in range(args.max_gen):
                logits = peft(input_ids=torch.tensor([g], device=rmt.device)).logits
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    def gen_state(ids, state):
        g = list(ids)
        with torch.no_grad():
            for _ in range(args.max_gen):
                logits, _ = rmt(torch.tensor([g], device=rmt.device), state)
                nxt = int(logits[0, -1].argmax())
                g.append(nxt)
                if nxt == eid:
                    break
        return tok.decode(g[len(ids) :], skip_special_tokens=True).strip()

    hits = {"A_plain": 0, "B_bm25": 0, "C_state": 0}
    for _ in range(args.samples):
        events, quiz = make_day(rng)
        q, gold = quiz[0]
        docs = [f"{u} {a}" for u, a in events if u]
        # A: plain full history
        hist = []
        for d in docs:
            hist += [sid] + enc(d) + [eid]
        hits["A_plain"] += int(gold in gen_plain(hist + [sid] + enc(q) + [eid]))
        # B: BM25 top-k lines as external memory
        scores = bm25_score(q, docs)
        top = sorted(range(len(docs)), key=lambda i: -scores[i])[: args.retrieve_lines]
        mem = []
        for i in top:
            mem += [sid] + enc(docs[i]) + [eid]
        hits["B_bm25"] += int(gold in gen_plain(mem + [sid] + enc(q) + [eid]))
        # C: carried state
        state = None
        for u, a in events:
            if not u:
                continue
            t = [sid] + enc(u) + [eid] + enc(a) + [eid]
            with torch.no_grad():
                _, state = rmt(torch.tensor([t[:-1]], device=rmt.device), state)
        hits["C_state"] += int(gold in gen_state([sid] + enc(q) + [eid], state))

    n = args.samples
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "samples": n,
        "correct": {k: f"{v}/{n}" for k, v in hits.items()},
        "state_beats_bm25": hits["C_state"] > hits["B_bm25"],
        "pre_registered": "report all; if C<=B, state's value is not retrieval accuracy",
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
