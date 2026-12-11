#!/usr/bin/env python3
# =============================================================================
# ANGELA-MATRIX: [L4] [βδ] [B] [L3-L5]
# =============================================================================
"""Minimal RMT fix A: learned READ GATE so memory does not break general Q&A.

Root cause (see CORE_SCORE_DECISION §6): the trained `mem` anchor injected into
EVERY question forces first-token EOS on frozen items (15/15), while removing
it yields word salad. RMT paper: the model must LEARN to control memory ops.
We add a scalar gate g(x) in [0,1] from the first real token's embedding:
    inputs = [g * read_mem, emb, write_mem]
General questions should learn g->0 (language path intact); taught-fact
questions g->1 (recall intact). Pre-registered two-sided gate, written BEFORE
the run:
  * fact integrated recall (held-out relation wording) >= 24/30  (v2 = 28/30)
  * frozen knowledge non-empty rate > 0/15                       (v2 = 0/15)
  * frozen knowledge accuracy > 0/15   (BOTH must hold: empty->word salad is
    not a fix)
If either side regresses, the gate is NOT a fix; report honestly.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import List, Tuple

import torch
from peft import LoraConfig, get_peft_model
from torch import nn
from transformers import AutoModelForCausalLM, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_qwen_rmt import QwenRMT  # noqa: E402
from train_qwen_rmt_fact import RELATIONS, entity, fresh_fact  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "data" / "models" / "qwen3-0.6b"
CORPUS = REPO / "data" / "core_corpus"


class GatedQwenRMT(QwenRMT):
    def __init__(
        self,
        base,
        memory: int = 32,
        slots: int = 8,
        key_mode: str = "proj",
        read_address: bool = False,
        empty_init: str = "zeros",
    ):
        super().__init__(base, memory)
        if int(slots) < 1:
            raise ValueError(f"slots must be >= 1, got {slots!r}")
        if key_mode not in ("proj", "content"):
            raise ValueError(f"key_mode must be proj|content, got {key_mode!r}")
        # read_address: weight each slot by query-key attention at READ time.
        # The keys are the slot contents themselves (differentiable), so the
        # query projection is trained by the LM loss instead of staying random.
        if empty_init not in ("zeros", "mem"):
            raise ValueError(f"empty_init must be zeros|mem, got {empty_init!r}")
        # zeros = historical. mem = fill empty slots with the model's own memory
        # prior. Exact zeros in the read block give NaN gradients in the base
        # backward (diagnosed 2026-12-10: read-only zeros -> NaN, small non-zero
        # -> finite; the 500-step training went NaN by step 200).
        self.empty_init = empty_init
        self.read_address = bool(read_address)
        if self.read_address:
            self.read_query_proj = nn.Linear(
                base.config.hidden_size, base.config.hidden_size, bias=False
            )
            # Zero init = uniform slot weights at step 0. A random projection
            # saturates the temperature-0.1 softmax and the 500-step run went
            # NaN by step 200 (2026-12-10); this starts from the average read.
            nn.init.zeros_(self.read_query_proj.weight)
        # proj    = historical: slot_key_proj (a parameter with NO gradient path
        #           in the write rule -- it is never trained).
        # content = use the written content itself as the address key, so the
        #           address is the fact rather than an untrained projection.
        self.key_mode = key_mode
        # slots > 1 = per-slot write with content addressing + hit overwrite.
        # Write-rule result (STATE_LAB_RESULTS_2026-12-01): a rule that decays
        # every key loses capacity (0 at k=8), a per-slot overwrite keeps it
        # (8 at k=8). slots = 1 reproduces the historical adapter bit-for-bit.
        self.slots = int(slots)
        d = base.config.hidden_size
        self.mem_gate = nn.Linear(d, 1, bias=True)  # sigmoid scalar per sample
        # Content-addressing key projection: maps the write block's hidden
        # states to a per-slot key used for hit detection.
        self.slot_key_proj = nn.Linear(d, d, bias=False)
        # Per-slot keys and LRU counters, stored as buffers (no-grad updates).
        self.register_buffer("slot_keys", torch.zeros(slots, d))
        self.register_buffer("slot_lru", torch.zeros(slots, dtype=torch.long))
        # Cosine threshold for content-address hit. 0.85 balances false rebind
        # (distinct facts mapping to same slot) vs missed rebind (same fact
        # written to different slots). state_lab: slots_hard k=8 → 0.963 recall.
        self.content_addr_tau = 0.85
        self._write_count = 0

    def forward(
        self,
        ids: torch.Tensor,
        state: torch.Tensor | None = None,
        gate_on: bool = True,
        state_off: bool = False,
        return_hs: bool = False,
        write: bool = True,
    ):
        """state_off=True zeroes ONLY the read memory: identical LoRA/base/
        write-memory path otherwise. Fair control for 'what does state add?'
        (GPT 2026-11-30: A must differ from B only in state read/write).

        return_hs=True also returns the last hidden states, so a probe can read
        the WRITE block (positions ``read_len .. read_len+n-1``) and measure
        whether the model's own hidden states carry a usable address key. It
        changes no numbers; the default path returns the same two values.

        write=False is a READ-ONLY turn: the input state is returned unchanged,
        so asking a question cannot consume or evict a fact slot. Default True
        keeps every historical number bit-for-bit."""
        emb = self.base.get_input_embeddings()(ids)
        b, n = ids.shape
        m = self.memory
        d = emb.shape[-1]
        read_len = self.slots * m
        if state is None:
            # Empty slots start as zeros, NOT self.mem.  Initialising every slot
            # to the same self.mem makes content addressing useless: all slots
            # have identical keys, so every write collides into slot 0 and older
            # facts are silently overwritten.
            if self.empty_init == "mem":
                bank = (
                    self.mem.unsqueeze(0)
                    .unsqueeze(0)
                    .expand(b, self.slots, m, d)
                    .to(device=emb.device, dtype=emb.dtype)
                    .clone()
                )
            else:
                bank = torch.zeros(b, self.slots, m, d, device=emb.device, dtype=emb.dtype)
        else:
            bank = state.reshape(b, self.slots, m, -1)
        if self.read_address:
            slot_repr = bank.mean(dim=2)  # [b, slots, d] -- the content itself
            q_key = self.read_query_proj(emb.mean(dim=1))  # [b, d]

            # eps INSIDE the sqrt, not F.normalize: at the first turn both q_key
            # and the empty bank are zero, and sqrt's derivative at 0 is NaN
            # (0/0); clamp alone does not help because NaN * 0 = NaN. The
            # 2026-12-10 smokes went NaN by step 1-5 because of this.
            def _unit(x: torch.Tensor) -> torch.Tensor:
                return x / (x.pow(2).sum(dim=-1, keepdim=True) + 1e-6).sqrt()

            q_norm = _unit(q_key).unsqueeze(1)
            s_norm = _unit(slot_repr).transpose(1, 2)
            weights = torch.softmax((q_norm @ s_norm).squeeze(1) / 0.1, dim=-1)  # [b, slots]
            # * slots keeps the uniform-weight read at the historical scale
            # (plain concatenation); only the RELATIVE weights are new.
            read_mem = (bank * (weights * self.slots)[:, :, None, None]).reshape(b, read_len, -1)
        else:
            read_mem = bank.reshape(b, read_len, -1)
        write_mem = self.mem.unsqueeze(0).expand(b, -1, -1)
        if gate_on:
            g = torch.sigmoid(self.mem_gate(emb[:, 0, :])).unsqueeze(-1)  # [b,1,1]
            read_mem = g * read_mem
        if state_off:
            read_mem = torch.zeros_like(read_mem)
        inputs = torch.cat([read_mem, emb, write_mem], dim=1)
        out = self.base(inputs_embeds=inputs, output_hidden_states=True, use_cache=False)
        hs = out.hidden_states[-1]
        written = self.mem_write(hs[:, read_len + n :, :])
        if not write:
            new_state = bank.reshape(b, read_len, -1)
        elif self.slots == 1:
            new_state = written
        else:
            # Content addressing + hit overwrite + LRU eviction:
            # compute a key for this write, find the matching slot (cos >= tau),
            # else first empty slot, else LRU slot. Overwrite that slot in place.
            write_block = hs[:, read_len + n :, :]  # [b, m, d]
            write_key = (
                written.mean(dim=1)
                if self.key_mode == "content"
                else self.slot_key_proj(write_block.mean(dim=1))
            )  # [b, d]

            bank = bank.clone()  # [b, slots, m, d]
            with torch.no_grad():
                wk = torch.nn.functional.normalize(write_key, dim=-1)  # [b, d]
                sk = torch.nn.functional.normalize(self.slot_keys, dim=-1)  # [slots, d]
                cos = torch.matmul(wk, sk.t())  # [b, slots]
                slot_norms = self.slot_keys.norm(dim=-1)  # [slots]

                for i in range(b):
                    c = cos[i]
                    best_idx = int(c.argmax())
                    best_cos = float(c[best_idx])

                    if best_cos >= self.content_addr_tau:
                        index = best_idx  # hit: overwrite matching slot
                    elif (slot_norms == 0).any():
                        index = int((slot_norms == 0).nonzero()[0])  # empty slot
                    else:
                        index = int(self.slot_lru.argmin())  # full: LRU evict

                    bank[i, index] = written[i]
                    self.slot_keys[index] = write_key[i].detach()
                    self.slot_lru[:] += 1
                    self.slot_lru[index] = 0

            new_state = bank.reshape(b, read_len, -1)
        logits = self.base.lm_head(hs[:, read_len : read_len + n, :])
        if return_hs:
            return logits, new_state, hs
        return logits, new_state


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessions", type=int, default=477000)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--memory", type=int, default=32)
    p.add_argument("--max-len", type=int, default=256)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--synthetic-ratio", type=float, default=0.3)
    p.add_argument("--device", choices=("cpu", "xpu", "cuda"), default="xpu")
    p.add_argument("--slots", type=int, default=1, help="number of memory slots (1=historical)")
    p.add_argument(
        "--key-mode",
        choices=("proj", "content"),
        default="proj",
        help="slot address key: proj (historical, untrained projection) or content (the written fact)",
    )
    p.add_argument(
        "--read-address",
        action="store_true",
        help="weight slots by query-key attention at read time (trains read_query_proj)",
    )
    p.add_argument(
        "--empty-init",
        choices=("zeros", "mem"),
        default="zeros",
        help="empty-slot read init: zeros (historical) or mem (avoids NaN backward)",
    )
    p.add_argument("--save-every", type=int, default=500)
    p.add_argument("--log-every", type=int, default=200)
    p.add_argument(
        "--eval-samples", type=int, default=30, help="held-out fact recalls after training (0=skip)"
    )
    p.add_argument(
        "--frozen-limit",
        type=int,
        default=15,
        help="frozen knowledge items after training (0=skip)",
    )
    p.add_argument(
        "--init-adapter",
        default=str(
            REPO / "data" / "artifacts" / "angela_qwen_rmt_fact_para_adapter" / "adapter.pt"
        ),
    )
    p.add_argument("--save-dir", default=str(REPO / "data" / "models" / "angela_qwen_rmt_gate"))
    p.add_argument(
        "--out",
        default=str(REPO / "data" / "intelligence_reports" / "qwen_rmt_gate.json"),
    )
    args = p.parse_args()

    tok = AutoTokenizer.from_pretrained(str(BASE), trust_remote_code=True)
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    start_id, eos_id = (
        tok.convert_tokens_to_ids("<|im_start|>"),
        tok.convert_tokens_to_ids("<|im_end|>"),
    )
    sessions: List[List[Tuple[str, str]]] = []
    with (CORPUS / "sessions.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            turns = json.loads(line).get("turns") or []
            if turns:
                sessions.append([(str(u), str(a)) for u, a in turns])
            if len(sessions) >= args.sessions:
                break

    base = AutoModelForCausalLM.from_pretrained(
        str(BASE), torch_dtype=torch.float32, trust_remote_code=True
    )
    base = get_peft_model(
        base,
        LoraConfig(r=8, lora_alpha=16, target_modules=("q_proj", "v_proj"), task_type="CAUSAL_LM"),
    )
    for param in base.parameters():
        param.requires_grad = False
    model = GatedQwenRMT(
        base,
        args.memory,
        slots=args.slots,
        key_mode=args.key_mode,
        read_address=args.read_address,
        empty_init=args.empty_init,
    )
    if args.init_adapter and Path(args.init_adapter).is_file():
        payload = torch.load(args.init_adapter, map_location="cpu", weights_only=False)
        loaded = model.load_state_dict(payload["state_dict"], strict=False)
        print(f"init from {args.init_adapter}; unexpected={loaded.unexpected_keys[:2]}", flush=True)
    model = model.to(torch.device(args.device))
    model.train()
    opt = torch.optim.AdamW([x for x in model.parameters() if x.requires_grad], lr=args.lr)

    rng = random.Random(20261129)
    began = time.time()
    for step in range(args.steps):
        opt.zero_grad()
        total = 0.0
        for _ in range(args.batch):
            if rng.random() < args.synthetic_ratio:
                session, _ = fresh_fact(rng, diverse=True)
            else:
                session = sessions[rng.randrange(len(sessions))]
            state = None
            for turn_idx, (user, assistant) in enumerate(session[:4]):
                ids = [start_id] + enc(user)[: args.max_len // 2] + [eos_id]
                answer = enc(assistant)[: args.max_len // 2] + [eos_id]
                full = (ids + answer)[: args.max_len]
                x = torch.tensor([full[:-1]], dtype=torch.long, device=model.device)
                y = torch.tensor([full], dtype=torch.long, device=model.device)
                logits, state = model(x, state)
                begin = len(ids) - 1
                n = min(logits.shape[1] - begin, y.shape[1] - len(ids))
                total = total + nn.functional.cross_entropy(
                    logits[0, begin : begin + n].reshape(-1, logits.shape[-1]),
                    y[0, len(ids) : len(ids) + n].reshape(-1),
                )
        (total / args.batch).backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if args.log_every and step % args.log_every == 0:
            print(f"step {step} loss={(total / args.batch).item():.4f}", flush=True)
        if args.save_every and step and step % args.save_every == 0:
            save = Path(args.save_dir)
            save.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "memory": args.memory}, save / "model.pt")
            tok.save_pretrained(str(save))
            print(f"checkpoint saved at step {step}", flush=True)

    # Two-sided evaluation, both with gate ON.
    def fact_recall(samples: int) -> int:
        hits = 0
        for _ in range(samples):
            session, value = fresh_fact(rng, diverse=True, heldout=True)
            model.eval()
            with torch.no_grad():
                teach, ask = session[0], session[1]
                t = torch.tensor(
                    [[start_id] + enc(teach[0]) + [eos_id] + enc(teach[1]) + [eos_id]],
                    device=model.device,
                )
                _, state = model(t[:, :-1], None)
                q = torch.tensor([[start_id] + enc(ask[0]) + [eos_id]], device=model.device)
                gen = list(q[0])
                for _ in range(48):
                    logits, _ = model(torch.tensor([gen], device=model.device), state)
                    nxt = int(logits[0, -1].argmax())
                    gen.append(nxt)
                    if nxt == eos_id:
                        break
            got = tok.decode(gen[len(q[0]) :], skip_special_tokens=True).strip()
            hits += int(value in got)
        model.train()
        return hits

    def frozen(suite: str, limit: int = 15):
        from run_benchmarks import load_dataset, score_item  # noqa: WPS433

        items = [it for it in load_dataset() if it.suite == suite][:limit]
        non_empty = correct = 0
        for it in items:
            ids = [start_id] + enc(it.q) + [eos_id]
            gen = list(ids)
            model.eval()
            with torch.no_grad():
                for _ in range(32):
                    logits, _ = model(torch.tensor([gen], device=model.device), None)
                    nxt = int(logits[0, -1].argmax())
                    gen.append(nxt)
                    if nxt == eos_id:
                        break
            answer = tok.decode(gen[len(ids) :], skip_special_tokens=True).strip()
            non_empty += int(bool(answer))
            correct += int(score_item(it, answer)[0])
        model.train()
        return non_empty, correct, len(items)

    facts = fact_recall(args.eval_samples) if args.eval_samples else 0
    ne, corr, n = frozen("knowledge", args.frozen_limit) if args.frozen_limit else (0, 0, 0)
    gate_pass = facts >= 24 and ne > 0 and corr > 0
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "steps": args.steps,
        "fact_heldout_recall": f"{facts}/30",
        "frozen_knowledge_non_empty": f"{ne}/{n}",
        "frozen_knowledge_correct": f"{corr}/{n}",
        "two_sided_gate": "fact>=24/30 AND non_empty>0 AND correct>0",
        "gate_pass": gate_pass,
        "seconds": round(time.time() - began, 1),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # Always save the final model for downstream evaluation.
    save = Path(args.save_dir)
    save.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"state_dict": model.state_dict(), "memory": args.memory, "slots": args.slots},
        save / "adapter.pt",
    )
    tok.save_pretrained(str(save))
    print(f"saved to {save}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
