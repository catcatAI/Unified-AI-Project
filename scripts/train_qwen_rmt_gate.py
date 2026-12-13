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
import hashlib
import json
import random
import re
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


def make_fact_key(text: str, hidden_size: int) -> torch.Tensor | None:
    """Return one deterministic identity key for paired teach/ask paraphrases."""
    patterns = (
        (r"(?:記住：)?(.+?)的(最喜歡的顏色|最喜歡的水果|出生的城市|工作)(?:是什麼？|是|？)", None),
        (r"有人說(.+?)偏愛|(.+?)偏愛什麼顏色", "最喜歡的顏色"),
        (r"順便一提，(.+?)來自|(.+?)來自哪裡", "出生的城市"),
        (r"(.+?)愛吃|(.+?)愛吃什麼", "最喜歡的水果"),
        (r"別忘了，(.+?)當|(.+?)當什麼", "工作"),
        (r"(.+?)最喜歡的顏色|(.+?)最喜歡什麼顏色", "最喜歡的顏色"),
        (r"(.+?)出生在|(.+?)出生在哪裡", "出生的城市"),
        (r"(.+?)最喜歡吃|(.+?)最喜歡吃什麼水果", "最喜歡的水果"),
        (r"(.+?)的工作是|(.+?)做什麼工作", "工作"),
    )
    for pattern, canonical_relation in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        subject = next((group for group in match.groups() if group), None)
        if not subject:
            continue
        relation = canonical_relation
        if relation is None:
            relation_match = re.search(
                r"的(最喜歡的顏色|最喜歡的水果|出生的城市|工作)", text
            )
            relation = relation_match.group(1) if relation_match else None
        if relation:
            fid = "{}|{}".format(subject.strip(), relation)
            seed = int.from_bytes(hashlib.sha256(fid.encode()).digest()[:8], "big") % (2**63)
            gen = torch.Generator().manual_seed(seed)
            return torch.randn(hidden_size, generator=gen)
    return None


class GatedQwenRMT(QwenRMT):
    def __init__(
        self,
        base,
        memory: int = 32,
        slots: int = 8,
        key_mode: str = "proj",
        read_address: bool = False,
        empty_init: str = "zeros",
        hard_read: bool = False,
        aux_recon: bool = False,
        aux_target: str = "bank",
        slot_rule: str = "content",
        recency_read: bool = False,
        recency_order: bool = False,
        version_read: bool = False,
        version_top1: bool = False,
        slot_dropout: float = 0.0,
        two_tier: bool = False,
        hot_slots: int = 2,
        two_tier_dedup: bool = False,
        two_tier_dedup_hot: bool = False,
        label_dims: int = 0,
        write_rule: str = "overwrite",
        key_channel: bool = False,
        readout_head: bool = False,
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
        # hard_read: one-hot the learned slot weights (only the top-1 slot is
        # read). Diagnostic for "wrong value" vs "contamination from other slots".
        self.hard_read = bool(hard_read)
        # aux_recon: train the state to reconstruct the write block it was
        # written from. The LM loss alone does not force the value to stay
        # decodable; this is the auxiliary pressure. Off at inference.
        if aux_target not in ("bank", "write"):
            raise ValueError(f"aux_target must be bank|write, got {aux_target!r}")
        if slot_rule not in ("content", "round_robin", "round_robin_hit", "fifo"):
            raise ValueError(
                "slot_rule must be content|round_robin|round_robin_hit|fifo, " f"got {slot_rule!r}"
            )
        # round_robin = the pre-2026-12-01 write rule (one slot per write, in
        # order, never decaying). Re-added so the historical adapter can be
        # re-measured under today's code instead of compared across versions.
        self.slot_rule = slot_rule
        # recency_read: add a learned per-age vector to each slot's read, so the
        # model can prefer the newer value after a correction without the
        # hit-overwrite collapse (RMT_CORR_HIT_PREREG_2026-12-12 measured that).
        # Zero init = baseline at step 0, and the gradient still flows.
        # recency_order: present the READ slots newest-first (the write and the
        # saved state keep their original order). Tests whether CORR's
        # old-value win is just a first-slot positional bias.
        self.recency_order = bool(recency_order)
        self.last_read_order = None
        # version_top1: read ONLY the newest slot (the "hot" memory), the
        # inference-side model of externalising older memories to a store.
        # If the newest value alone is decodable, a two-tier design can work.
        self.version_top1 = bool(version_top1)
        self.last_read_mask = None
        # slot_dropout: during TRAINING, randomly hide read slots (keeping the
        # total scale). Without it, reading a subset is out of distribution and
        # version_top1 fails for the wrong reason. 0 = off (historical).
        if not (0.0 <= slot_dropout < 1.0):
            raise ValueError(f"slot_dropout must be in [0, 1), got {slot_dropout!r}")
        self.slot_dropout = float(slot_dropout)
        # two_tier: the first hot_slots slots are the working set; when one is
        # overwritten its content moves to an external list (with the write
        # token ids and a timestamp). At read time the remaining slots are
        # filled from that list by lexical overlap with the question. This is
        # the surviving form of "old memories outside, hot inside": old
        # memories come BACK into the read instead of competing silently.
        self.two_tier = bool(two_tier)
        self.hot_slots = int(hot_slots) if self.two_tier else int(slots)
        if self.two_tier and not (1 <= self.hot_slots <= int(slots)):
            raise ValueError(f"hot_slots must be in [1, slots], got {hot_slots!r}")
        self.external: list = []
        self.last_retrieved = 0
        self._hot_ids: list = [set() for _ in range(self.hot_slots)]
        # two_tier_dedup: version-aware retrieval -- among entries that look
        # like the same fact (Jaccard >= 0.8), keep only the newest.
        self.two_tier_dedup = bool(two_tier_dedup)
        # Separate flag (not folded into the above) so the 2026-12-13 recorded
        # run keeps its exact behaviour: this one also skips a retrieved entry
        # that looks like a version still HOT in the working set.
        self.two_tier_dedup_hot = bool(two_tier_dedup_hot)
        # label_dims: the last dims of every memory vector are a LABEL AREA
        # inside the container itself (no external buffer): dim -1 holds the
        # write time t/(t+1), so FIFO eviction and recency are properties of
        # the state, not of a module-level LRU list. 0 = off (historical).
        self.label_dims = int(label_dims)
        if not (0 <= self.label_dims <= min(4, base.config.hidden_size - 1)):
            raise ValueError(f"label_dims out of range: {label_dims!r}")
        # write_rule: "overwrite" = historical; "delta" = error-correcting write
        # S <- S(I - b k k^T) + b v k^T (DeltaNet / fast-weight form). It ERASES
        # the old association for the key instead of adding a second version.
        if write_rule not in ("overwrite", "delta"):
            raise ValueError(f"write_rule must be overwrite|delta, got {write_rule!r}")
        self.write_rule = write_rule
        if write_rule == "delta":
            self.beta_logit = nn.Parameter(torch.zeros(1))  # sigmoid -> 0.5
        # key_channel: the runtime's fact identity is carried INSIDE the state
        # (memory vector 0 of the slot) and added to the question's first token,
        # so attention can match them. Unlike the untrained delta key, this
        # channel is trained end to end by the LM loss.
        self.key_channel = bool(key_channel)
        # readout_head: a second, memory-conditioned readout. It attends from
        # the answer positions to the memory tokens and reuses the (frozen) LM
        # head for the vocabulary, so no huge new matrix is added. The gate
        # starts near zero, so step 0 equals the historical logits.
        self.readout_head = bool(readout_head)
        if self.readout_head:
            self.readout_q = nn.Linear(base.config.hidden_size, base.config.hidden_size, bias=False)
            self.readout_k = nn.Linear(base.config.hidden_size, base.config.hidden_size, bias=False)
            self.readout_gate = nn.Parameter(torch.tensor(-6.0))
        # version_read: the per-slot age is part of the ADDRESS KEY only (it
        # shifts the read weights), never of the memory content. Zero init:
        # at step 0 the weights are uniform and the read equals the
        # reproducible round-robin baseline bit for bit.
        self.version_read = bool(version_read)
        if self.version_read:
            self.version_embed = nn.Embedding(int(slots), base.config.hidden_size)
            nn.init.zeros_(self.version_embed.weight)
        self.recency_read = bool(recency_read)
        if self.recency_read:
            self.age_embed = nn.Embedding(int(slots), base.config.hidden_size)
            nn.init.zeros_(self.age_embed.weight)
        self.aux_recon = bool(aux_recon)
        # bank  = reconstruct from the mean of ALL slots (dilutes multi-fact)
        # write = reconstruct from the block just written (differentiable, so
        #         it trains mem_write directly and leaves other slots alone)
        self.aux_target = aux_target
        if self.aux_recon:
            self.aux_head = nn.Linear(base.config.hidden_size, base.config.hidden_size)
        self.last_aux_loss = None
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
        fact_key: torch.Tensor | None = None,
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
        if self.key_channel and fact_key is not None:
            emb = emb.clone()
            emb[:, 0] = emb[:, 0] + fact_key.reshape(-1).to(emb.device, emb.dtype)
        b, n = ids.shape
        m = self.memory
        d = emb.shape[-1]
        read_len = self.slots * m
        if state is None:
            # A new session starts with a fresh address book. Without this the
            # slot keys / LRU of the PREVIOUS session decide where the first
            # write goes (measured: the empty-slot check silently fails after
            # the first sample). _write_count is deliberately NOT reset:
            # the round-robin baseline was measured with it monotonic.
            if self.slots > 1:
                self.slot_keys.zero_()
                self.slot_lru.zero_()
            if self.two_tier:
                self.external = []
                self._slot_used = [False] * self.slots
                self._hot_ids = [set() for _ in range(self.hot_slots)]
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
            if self.label_dims:
                # A fresh session starts with an empty label area.
                bank[..., -self.label_dims :] = 0
        else:
            bank = state.reshape(b, self.slots, m, -1)
        # read_bank is what the model READS; bank stays untouched for the write
        # and for the returned state. (Adding the age vector to bank itself, as
        # the first version did, also wrote it into the saved state.)
        read_bank = bank
        if self.two_tier and self.external and self.slots > self.hot_slots:
            # Bring old memories BACK into the read (retrieval slots), by
            # lexical overlap with the question; ties go to the newer one.
            read_bank = read_bank.clone()
            free = self.slots - self.hot_slots
            for i in range(b):
                q_ids = set(int(t) for t in ids[i].tolist())
                scored = sorted(
                    ((len(q_ids & e["ids"]), e["t"], e) for e in self.external),
                    key=lambda x: (x[0], x[1]),
                    reverse=True,
                )
                chosen = []
                hot_sets = [h for h in self._hot_ids if h]
                for _overlap, _t, e in scored:
                    if len(chosen) >= free:
                        break
                    if self.two_tier_dedup and any(
                        len(e["ids"] & c["ids"]) / max(1, len(e["ids"] | c["ids"])) >= 0.8
                        for c in chosen
                    ):
                        continue  # superseded by a newer entry already chosen
                    if self.two_tier_dedup_hot and any(
                        len(e["ids"] & h) / max(1, len(e["ids"] | h)) >= 0.8 for h in hot_sets
                    ):
                        continue  # superseded by a version that is still hot
                    chosen.append(e)
                for j, e in enumerate(chosen):
                    read_bank[i, self.hot_slots + j] = e["mem"].to(
                        read_bank.device, read_bank.dtype
                    )
                self.last_retrieved = len(chosen)
        if self.training and self.slot_dropout > 0:
            keep = (torch.rand(b, self.slots, device=emb.device) >= self.slot_dropout).to(
                read_bank.dtype
            )
            keep[:, 0] = 1.0  # never hide everything
            keep = keep / keep.mean(dim=1, keepdim=True)  # keep the total scale
            read_bank = read_bank * keep[:, :, None, None]
        if self.version_top1:
            newest = int(self.slot_lru.argmin())  # 0 = newest
            mask = bank.new_zeros(b, self.slots)
            mask[:, newest] = 1.0
            self.last_read_mask = mask[0].detach().clone()
            read_bank = read_bank * (mask * self.slots)[:, :, None, None]
        if self.recency_read:
            ages = self.slot_lru.argsort().argsort()  # rank: 0 = newest
            read_bank = read_bank + self.age_embed(ages).unsqueeze(0).unsqueeze(2)
        if self.recency_order:
            order = self.slot_lru.argsort()  # 0 = newest
            self.last_read_order = order.detach().clone()
            read_bank = read_bank[:, order]
        if self.read_address:
            slot_repr = read_bank.mean(dim=2)  # [b, slots, d] -- the content itself
            if self.version_read:
                ages = self.slot_lru.argsort().argsort()  # 0 = newest
                slot_repr = slot_repr + self.version_embed(ages)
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
            # Diagnostics only (no effect on the computation): a probe can read
            # which slot the query actually selected.
            self.last_read_weights = weights.detach()
            # * slots keeps the uniform-weight read at the historical scale
            # (plain concatenation); only the RELATIVE weights are new.
            eff = weights * self.slots
            if self.hard_read:
                onehot = torch.nn.functional.one_hot(weights.argmax(dim=-1), self.slots).to(
                    weights.dtype
                )
                eff = onehot * self.slots
            read_mem = (read_bank * eff[:, :, None, None]).reshape(b, read_len, -1)
        else:
            read_mem = read_bank.reshape(b, read_len, -1)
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
            self.last_write_mean = write_block.mean(dim=1).detach()
            write_key = (
                written.mean(dim=1)
                if self.key_mode == "content"
                else self.slot_key_proj(write_block.mean(dim=1))
            )  # [b, d]

            bank = bank.clone()  # [b, slots, m, d]
            with torch.no_grad():
                if self.slot_rule == "fifo":
                    # Temporal slots: the oldest slot (by the timestamp in the
                    # label area) is the one that falls out. No LRU buffer, no
                    # external store, no similarity threshold -- one mechanism
                    # replaces several.
                    bank = bank.clone()
                    ts = (
                        bank[:, :, -1].mean(-1) if self.label_dims else self.slot_lru.to(bank.dtype)
                    )
                    for i in range(b):
                        index = int(ts[i].argmin())
                        bank[i, index] = written[i]
                        if self.label_dims:
                            t = float(self._write_count + 1)
                            bank[i, index, :, -1] = t / (t + 1.0)
                        self._write_count += 1
                        self.slot_lru[:] += 1
                        self.slot_lru[index] = 0
                        self.last_written_slot = index
                    new_state = bank.reshape(b, read_len, -1)
                elif self.slot_rule == "round_robin":
                    # The pre-2026-12-01 rule, restored for reproduction: one
                    # slot per write, in order, no decay, no addressing.
                    # last_write_mean is a diagnostic for key-geometry probes.
                    self.last_write_mean = hs[:, read_len + n :, :].mean(dim=1).detach()
                    for i in range(b):
                        span = self.hot_slots if self.two_tier else self.slots
                        index = self._write_count % span
                        if self.two_tier and self._slot_used[index]:
                            # Evict to the external store: content, its token
                            # ids (the retrieval key) and a timestamp.
                            self.external.append(
                                {
                                    "ids": set(int(t) for t in ids[i].tolist()),
                                    "mem": bank[i, index].clone(),
                                    "t": self._write_count,
                                }
                            )
                        self._write_count += 1
                        if self.write_rule == "delta":
                            beta = torch.sigmoid(self.beta_logit)
                            # A runtime-supplied fact key (the contract's
                            # identity) replaces the hidden-mean guess.
                            raw_k = (
                                fact_key.reshape(-1).to(written.device, written.dtype)
                                if fact_key is not None
                                else written[i].mean(dim=0)
                            )
                            k = torch.nn.functional.normalize(raw_k, dim=-1)
                            # erase the key's old association everywhere...
                            bank[i] = bank[i] - beta * (bank[i] @ k).unsqueeze(-1) * k
                            # ...then add the new value
                            bank[i, index] = bank[i, index] + beta * written[i]
                        else:
                            bank[i, index] = written[i]
                        if self.key_channel and fact_key is not None:
                            # identity lives in the state, trained end to end
                            bank[i, index, 0] = fact_key.reshape(-1).to(bank.device, bank.dtype)
                        if self.two_tier:
                            self._slot_used[index] = True
                            self._hot_ids[index] = set(int(t) for t in ids[i].tolist())
                        self.slot_lru[:] += 1
                        self.slot_lru[index] = 0
                        self.last_written_slot = index
                else:
                    wk = torch.nn.functional.normalize(write_key, dim=-1)  # [b, d]
                    sk = torch.nn.functional.normalize(self.slot_keys, dim=-1)  # [slots, d]
                    cos = torch.matmul(wk, sk.t())  # [b, slots]
                    slot_norms = self.slot_keys.norm(dim=-1)  # [slots]

                    for i in range(b):
                        c = cos[i]
                        best_idx = int(c.argmax())
                        best_cos = float(c[best_idx])
                        hit = best_cos >= self.content_addr_tau

                        if self.slot_rule == "round_robin_hit":
                            # Round-robin baseline PLUS hit-overwrite: a
                            # correction that matches an existing slot replaces
                            # it instead of writing a second copy.
                            if hit:
                                index = best_idx
                            else:
                                index = self._write_count % self.slots
                                self._write_count += 1
                        elif hit:
                            index = best_idx  # hit: overwrite matching slot
                        elif (slot_norms == 0).any():
                            index = int((slot_norms == 0).nonzero()[0])  # empty slot
                        else:
                            index = int(self.slot_lru.argmin())  # full: LRU evict

                        bank[i, index] = written[i]
                        self.slot_keys[index] = write_key[i].detach()
                        self.slot_lru[:] += 1
                        self.slot_lru[index] = 0
                        # Diagnostics only: which slot this write landed in.
                        self.last_written_slot = index

            new_state = bank.reshape(b, read_len, -1)
        if self.aux_recon:
            # A state that cannot reconstruct the block it was written from
            # has lost the value. Target is detached: this shapes the state,
            # it does not change the language path.
            source = (
                written
                if self.aux_target == "write"
                else new_state.view(b, self.slots, m, d).mean(dim=1)
            )
            recon = self.aux_head(source)
            self.last_aux_loss = torch.nn.functional.mse_loss(
                recon, hs[:, read_len + n :, :].detach()
            )
        logits = self.base.lm_head(hs[:, read_len : read_len + n, :])
        if self.readout_head:
            mem_hs = hs[:, :read_len, :]
            ans_hs = hs[:, read_len : read_len + n, :]
            q = self.readout_q(ans_hs)
            k = self.readout_k(mem_hs)
            attn = torch.softmax(q @ k.transpose(1, 2) / (ans_hs.shape[-1] ** 0.5), dim=-1)
            ctx = attn @ mem_hs
            logits = logits + torch.sigmoid(self.readout_gate) * self.base.lm_head(ctx)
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
    p.add_argument(
        "--aux-recon",
        action="store_true",
        help="add a state->write-block reconstruction loss (shapes the memory value)",
    )
    p.add_argument("--aux-weight", type=float, default=0.1)
    p.add_argument(
        "--aux-target",
        choices=("bank", "write"),
        default="bank",
        help="reconstruct from all slots averaged (bank) or from the written block (write)",
    )
    p.add_argument("--save-every", type=int, default=500)
    p.add_argument("--log-every", type=int, default=200)
    p.add_argument(
        "--slot-dropout",
        type=float,
        default=0.0,
        help="training-only read-slot dropout (0 = off); makes partial reads in-distribution",
    )
    p.add_argument(
        "--slot-rule",
        choices=("content", "round_robin", "round_robin_hit"),
        default="content",
    )
    p.add_argument("--write-rule", choices=("overwrite", "delta"), default="overwrite")
    p.add_argument(
        "--readout-head",
        action="store_true",
        help="memory-conditioned second readout mixed into the logits (K2)",
    )
    p.add_argument(
        "--key-channel",
        action="store_true",
        help="carry a runtime fact key in the state and on the question token (trained)",
    )
    p.add_argument(
        "--synthetic-plain",
        action="store_true",
        help="use the canonical teach/ask templates so (subject, relation) can be parsed",
    )
    p.add_argument(
        "--recency-read",
        action="store_true",
        help="add a learned per-age vector to each slot's read (fixes CORR without hit-overwrite)",
    )
    p.add_argument(
        "--version-read",
        action="store_true",
        help="use the learned per-age vector in the read ADDRESS KEY only (needs --read-address)",
    )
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
        aux_recon=args.aux_recon,
        aux_target=args.aux_target,
        slot_rule=args.slot_rule,
        recency_read=args.recency_read,
        version_read=args.version_read,
        slot_dropout=args.slot_dropout,
        write_rule=args.write_rule,
        key_channel=args.key_channel,
        readout_head=args.readout_head,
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
                session, _ = fresh_fact(rng, diverse=not args.synthetic_plain)
            else:
                session = sessions[rng.randrange(len(sessions))]
            state = None
            for turn_idx, (user, assistant) in enumerate(session[:4]):
                ids = [start_id] + enc(user)[: args.max_len // 2] + [eos_id]
                answer = enc(assistant)[: args.max_len // 2] + [eos_id]
                full = (ids + answer)[: args.max_len]
                x = torch.tensor([full[:-1]], dtype=torch.long, device=model.device)
                y = torch.tensor([full], dtype=torch.long, device=model.device)
                logits, state = model(
                    x,
                    state,
                    fact_key=(
                        make_fact_key(user, base.config.hidden_size) if args.key_channel else None
                    ),
                )
                begin = len(ids) - 1
                n = min(logits.shape[1] - begin, y.shape[1] - len(ids))
                total = total + nn.functional.cross_entropy(
                    logits[0, begin : begin + n].reshape(-1, logits.shape[-1]),
                    y[0, len(ids) : len(ids) + n].reshape(-1),
                )
                if args.aux_recon and model.last_aux_loss is not None:
                    total = total + args.aux_weight * model.last_aux_loss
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
                teach_key = (
                    make_fact_key(teach[0], base.config.hidden_size) if args.key_channel else None
                )
                # The same fact identity must be present on write and read.
                _, state = model(t[:, :-1], None, fact_key=teach_key)
                q = torch.tensor([[start_id] + enc(ask[0]) + [eos_id]], device=model.device)
                ask_key = (
                    make_fact_key(ask[0], base.config.hidden_size) if args.key_channel else None
                )
                gen = list(q[0])
                for _ in range(48):
                    logits, _ = model(
                        torch.tensor([gen], device=model.device), state, fact_key=ask_key
                    )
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
