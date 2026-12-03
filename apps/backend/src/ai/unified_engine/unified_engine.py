"""
Unified Engine — the single AI engine replacing three_axis + ED3N + GARDEN
for text/dialogue inference.

Routing (first matching stage wins):
  0. reflex / presets      — canned greetings (single source, not learned)
  1. deterministic math     — MathVerifier (Python ast); labelled "not AI"
  2. deterministic logic    — evaluate_logic truth tables; labelled "not AI"
  3. statistical core       — FixedSizeCore generalisation + generation
     (REAL learned model: fixed memory, generalises to unseen inputs)

The statistical core is the only "learned" component. Stages 0-2 are honest
deterministic/canned capabilities, kept separate and labelled, because they
are real but not learned.
"""

# =============================================================================
# ANGELA-MATRIX: [L3] [βγ] [B] [L2]
# =============================================================================

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from ai.arithmetic.deterministic_router import try_logic as _det_try_logic
from ai.arithmetic.deterministic_router import try_math as _det_try_math
from ai.core.unicode_utils import normalize_text
from ai.data_eng.presets import REFLEX_PRESETS, resolve_reflex
from ai.reasoning.question_shape import has_causal_evidence, is_why_question
from ai.unified_engine.core_model import FixedSizeCore
from ai.unified_engine.semantic_qa import SemanticQA
from core.system.config.magic_numbers import (
    _probe_ram_total_gb,
    effective_capacity_bytes,
    threshold_value,
)

logger = logging.getLogger(__name__)


def _np_as_float32(arr) -> "np.ndarray":
    return np.asarray(arr, dtype=np.float32)


# How much may surround a reflex preset and still be that greeting
# ("你好呀" → "你好" + 1 char, "講個笑話" → "笑話" + a 2-char prefix).
# Beyond that the message is a sentence, not a greeting.
_REFLEX_MAX_PREFIX = 2
_REFLEX_MAX_SUFFIX = 1


class UnifiedEngine:
    """Single engine: deterministic routing first, then the fixed-size
    statistical core. model_bytes is constant across training."""

    @staticmethod
    def _resolve_slots(explicit: Optional[int]) -> int:
        """Resolve slot count from explicit arg or compute.unified config."""
        if explicit is not None:
            return explicit
        try:
            from core.system.config.magic_numbers import compute_int

            return compute_int("unified", "slots", 65536)
        except Exception:
            return 65536

    @staticmethod
    def _resolve_use_feat(explicit: Optional[bool]) -> bool:
        """Resolve use_feat from explicit arg or compute.unified config."""
        if explicit is not None:
            return explicit
        try:
            from core.system.config.magic_numbers import _get

            v = _get("unified.use_feat", None)
            return bool(v) if v is not None else True
        except Exception:
            return True

    @staticmethod
    def _resolve_use_delta(explicit: Optional[bool]) -> bool:
        """Resolve use_delta from explicit arg or compute.unified config."""
        if explicit is not None:
            return explicit
        try:
            from core.system.config.magic_numbers import _get as _g2

            v2 = _g2("unified.use_delta", None)
            return bool(v2) if v2 is not None else True
        except Exception:
            logger.debug("unified.use_delta config read failed; defaulting True", exc_info=True)
            return True

    @staticmethod
    def _clamp_slots_by_ram(slots: int) -> int:
        """Clamp slots by RAM on extended (128k) to avoid OOM on 8GB boxes."""
        if slots <= 65536:
            return slots
        try:
            from core.system.config.magic_numbers import (
                _probe_ram_total_gb,
                effective_capacity_bytes,
            )

            ram = _probe_ram_total_gb()
            if ram and ram > 0:
                # unified tables: 4 gram tables + delta + feat ≈ 5*slots*256*4
                # ~= slots*5120 bytes. Clamp so unified alone fits in cap.
                cap = effective_capacity_bytes(
                    "memory", total_gb=max(0, ram - 2.0), numeric_mb=8192
                )
                max_slots = int(cap / 5120)
                # round down to power of two
                max_pow2 = 1 << (max_slots.bit_length() - 1) if max_slots > 0 else 65536
                if slots > max_pow2:
                    logger.info("Unified slots %d clamped to %d by RAM cap", slots, max_pow2)
                    return max(32768, max_pow2)
        except Exception:
            logger.warning(
                "RAM probe failed; OOM slot clamp skipped (unclamped "
                "slots=%d may OOM on small-memory hosts)",
                slots,
                exc_info=True,
            )
        return slots

    def __init__(
        self,
        memory_cap_mb: Optional[float] = None,
        max_seq: int = 512,
        slots: Optional[int] = None,
        use_feat: Optional[bool] = None,
        use_delta: Optional[bool] = None,
    ) -> None:
        # slots/use_feat/use_delta: config-driven via compute.unified, explicit
        # args win over config. Keeps 65k default (259MB) unless hardware
        # profile or ANGELA_EXTENDED_MODEL opts into 128k.
        slots = self._clamp_slots_by_ram(self._resolve_slots(slots))
        use_feat = self._resolve_use_feat(use_feat)
        use_delta = self._resolve_use_delta(use_delta)
        self.core = FixedSizeCore(
            max_seq=max_seq, slots=slots, use_feat=use_feat, use_delta=use_delta
        )
        self._cap_bytes = self._resolve_cap(memory_cap_mb)
        self._last_confidence = 0.0
        self._last_route = ""
        self._frozen = False
        self._process_lock = threading.Lock()
        self.semantic_qa: Optional[SemanticQA] = None
        # Multi-turn context: last few user questions + our answers, for
        # pronoun resolution ("it", "他") and topic continuation.
        self._turns: List[Tuple[str, str]] = []
        self._load_default_qa_knowledge()

    def _load_default_qa_knowledge(self) -> None:
        """Auto-load the shipped QA knowledge file when present, else tiny built-in."""
        try:
            from core.data_config import get_checkpoints_dir

            path = os.path.join(str(get_checkpoints_dir()), "unified", "qa_knowledge.json")
            if os.path.exists(path):
                import json as _json

                with open(path, encoding="utf-8") as fh:
                    d = _json.load(fh)
                self.semantic_qa = SemanticQA()
                if not self.semantic_qa.load_dict(d):
                    self.semantic_qa = None
                    logger.info("semantic QA knowledge file invalid, skipped")
                else:
                    logger.info("semantic QA loaded %d facts", len(self.semantic_qa._questions))
                    return
        except Exception as exc:  # optional boot feature
            logger.debug("semantic QA auto-load skipped: %s", exc)
        # Fallback: tiny facts from data file so offline factual queries work
        # even without a shipped checkpoint. Data-driven, not code hard-code.
        try:
            import json as _json2
            from pathlib import Path as _Path2

            # Data-driven fallback: try repo configs/qa_fallback.json first
            # (tracked, not code hard-code), then legacy data path.
            candidates = [
                _Path2(__file__).resolve().parents[5] / "configs" / "qa_fallback.json",
                _Path2(__file__).resolve().parents[4] / "configs" / "qa_fallback.json",
                _Path2(__file__).resolve().parents[2] / "data" / "qa_fallback.json",
            ]
            fallback_path = next((p for p in candidates if p.is_file()), None)
            if fallback_path is not None:
                with open(fallback_path, encoding="utf-8") as fh:
                    raw = _json2.load(fh)
                fallback_pairs = [(str(a), str(b)) for a, b in raw]
            else:
                # Last resort minimal pair if data file missing
                fallback_pairs = [("sky is what color", "blue")]
                fallback_path = _Path2("configs/qa_fallback.json")
            self.semantic_qa = SemanticQA()
            self.semantic_qa.learn(fallback_pairs, epochs=10)
            logger.info(
                "semantic QA fallback loaded %d facts from %s", len(fallback_pairs), fallback_path
            )
        except Exception as exc:
            logger.debug("semantic QA fallback failed: %s", exc)
            self.semantic_qa = None

    def learn_semantic_qa(self, qa_pairs, epochs: int = 60) -> Dict[str, float]:
        """Teach the semantic QA layer (SLS gradient-trained retrieval)."""
        if self.semantic_qa is None:
            self.semantic_qa = SemanticQA()
        return self.semantic_qa.learn(qa_pairs, epochs=epochs)

    @staticmethod
    def _resolve_cap(memory_cap_mb: Optional[float]) -> int:
        if memory_cap_mb is not None:
            return int(memory_cap_mb * 1024 * 1024)
        try:
            ram = _probe_ram_total_gb()
            return int(effective_capacity_bytes("memory", total_gb=ram, numeric_mb=2048))
        except Exception:
            return 2048 * 1024 * 1024

    @property
    def model_bytes(self) -> int:
        return self.core.model_bytes

    @property
    def corpus_bytes(self) -> int:
        return self.core._bytes_seen

    @property
    def memory_cap_bytes(self) -> int:
        return self._cap_bytes

    def memory_usage_ratio(self) -> float:
        return self.core.estimate_memory_bytes() / max(1, self._cap_bytes)

    def compression_ratio(self) -> float:
        """corpus_bytes / model_bytes. >1 means the model is smaller than the
        data it learned from (the AI claim)."""
        mb = max(1, self.model_bytes)
        return self.core._bytes_seen / mb

    # ------------------------------------------------------------------
    # Training
    # ------------------------------------------------------------------
    def learn_batch(self, samples: List[str]) -> Dict[str, Any]:
        stats: Dict[str, Any] = dict(self.core.learn_batch(samples))
        stats["compression_ratio"] = round(self.compression_ratio(), 4)
        stats["memory_ratio"] = round(self.memory_usage_ratio(), 4)
        return stats

    # ------------------------------------------------------------------
    # Reflex / presets (greetings, canned replies) — single source
    # ------------------------------------------------------------------
    def _try_reflex(self, text: str) -> Optional[str]:
        """Fast exact-pattern greeting/reflex lookup from the single presets.

        Uses word-boundary matching so "help" does not fire inside "helpful".
        """
        normalized = normalize_text(text).lower().strip().rstrip("?!=.。！？")
        normalized = normalized.strip()
        if not normalized:
            return None
        # Direct hit
        if normalized in REFLEX_PRESETS:
            return resolve_reflex(REFLEX_PRESETS[normalized])
        # Word-boundary scan for multi-word presets like "good morning"
        for pattern, response in REFLEX_PRESETS.items():
            if len(pattern) < 2:
                continue
            # The message must *be* the greeting (plus a short particle):
            # "講個笑話" hits "笑話", "你好呀" hits "你好" — but "我今天很累"
            # must NOT hit "今天". A keyword inside a sentence is not a
            # greeting: that substring match was the QA-machine shape (a
            # canned line that ignores what the user actually said).
            idx = normalized.find(pattern)
            if idx < 0:
                continue
            if idx > _REFLEX_MAX_PREFIX:
                continue
            if len(normalized) - idx - len(pattern) > _REFLEX_MAX_SUFFIX:
                continue
            # Word-boundary check — CJK chars don't use spaces, so
            # only enforce boundary for ASCII/Latin patterns.
            if self._reflex_boundary_hit(normalized, pattern):
                return resolve_reflex(response)
        return None

    @staticmethod
    def _reflex_boundary_hit(normalized: str, pattern: str) -> bool:
        """Word-boundary hit for a reflex pattern (CJK needs no boundary)."""
        import re as _re_boundary

        _cjk_re = _re_boundary.compile(r"[\u4e00-\u9fff]")
        is_cjk = bool(_cjk_re.search(pattern))
        start = 0
        while True:
            idx = normalized.find(pattern, start)
            if idx == -1:
                return False
            before = idx == 0 or not normalized[idx - 1].isalnum()
            after = (
                idx + len(pattern) >= len(normalized)
                or not normalized[idx + len(pattern)].isalnum()
            )
            if is_cjk or (before and after):
                return True
            start = idx + 1

    # ------------------------------------------------------------------
    # Deterministic layers (real, but not learned)
    # ------------------------------------------------------------------
    def _try_math(self, text: str) -> Optional[str]:
        """Deterministic math via the single deterministic router."""
        return _det_try_math(text)

    def _try_logic(self, text: str) -> Optional[str]:
        """Deterministic boolean logic via the single deterministic router."""
        return _det_try_logic(text)

    # ------------------------------------------------------------------
    # Statistical inference (the learned model)
    # ------------------------------------------------------------------
    @staticmethod
    def _is_plausible_vote_answer(answer: str, question: str) -> bool:
        """Is a byte-atomic answer vote credible?

        answer_votes is byte-atomic (``chr(peak)``), so every vote is a
        single byte. On out-of-domain questions the peak is distribution
        noise (measured on the 32k-checkpoint: peak 'e', share=1.0, giving
        "<question>=e" for every knowledge/persona prompt). A non-digit byte
        can never be a real open answer (true/false go through the boolean
        layer above); a digit byte is only credible when the question itself
        carries arithmetic signal — otherwise the answer is dropped so the
        fallback chain can answer honestly instead of emitting garbage.
        """
        if len(answer) != 1:
            return True
        if not answer.isdigit():
            return False
        import re as _re

        return bool(_re.search(r"[0-9+\-*/×÷]|加|減|减|乘|除", question))

    def _infer_from_core(self, text: str) -> Optional[Tuple[str, float, str]]:
        """Answer a query using the statistical core's generalisation.

        Two learned paths, both discriminative statistical inference:
          - boolean layer: log-odds over hashed n-grams for True/False
            questions (handles 'nor' -> False style correlations that naive
            voting dilutes)
          - answer-vote layer: atomic answer-string voting for open answers
        Unseen problems are answered because their n-grams overlap the
        training distribution.
        """
        q = text.rstrip("? ").rstrip("=").rstrip(" ")
        if not q:
            return None
        # Boolean layer ONLY for proposition-shaped queries: must contain a
        # boolean connective or truth-value token. Open questions ("why is
        # the sky blue?") previously got fabricated "=true/false" answers.
        # Single words like "true"/"false" are NOT propositions — reject them
        # to prevent fabricated "true=true" responses.
        import re as _re

        proposition_re = _re.compile(
            r"\b(true|false|and|or|not|nor|nand|xor|xnor)\b"
            r"|真|假|且|或|並非|是否成立|是否"
            r"|既不是|也不是|互斥|都不成立|不都成立|不能同時成立|不能同时成立",
            _re.IGNORECASE,
        )
        if self.core.use_feat and proposition_re.search(q):
            # Reject single-word or very short queries — they are not
            # real propositions ("true" alone is not a boolean question).
            words = q.split()
            if len(words) <= 2:
                score = None
            else:
                score = self.core.boolean_score(q)
        else:
            score = None
        if score is not None:
            bool_ans = "true" if score >= 0.0 else "false"
            conf = min(0.9, max(0.5, 0.5 + 0.2 * min(1.0, abs(score) / 2.0)))
            result = f"{q}={bool_ans}"
            return result, conf, "statistical-core"
        # Answer voting only for genuine questions. Statements ("please
        # explain X") previously got fabricated "=e" answers.
        is_question = text.rstrip().endswith(("?", "？")) or q.startswith(
            (
                "what ",
                "who ",
                "when ",
                "where ",
                "why ",
                "how ",
                "what'",
                "什麼",
                "什么",
                "誰",
                "谁",
                "為何",
                "为何",
                "如何",
            )
        )
        if not is_question:
            return None
        best = self.core.best_answer(q)
        if best is None:
            return None
        answer, share = best
        if not answer or len(answer) > 32:
            return None
        # OOD guard: answer_votes is byte-atomic (chr(peak)), so every vote is
        # a single byte. On out-of-domain questions the peak is distribution
        # noise (measured on the 32k-checkpoint: peak 'e', share=1.0, giving
        # "<question>=e" for every knowledge/persona prompt).
        if not self._is_plausible_vote_answer(answer, q):
            return None
        conf = min(0.90, max(0.3, 0.3 + share))
        result = f"{q}={answer}"
        return result, conf, "statistical-core"

    # ------------------------------------------------------------------
    # Multi-turn helpers
    # ------------------------------------------------------------------
    def _resolve_coreference(self, text: str) -> str:
        """Minimal pronoun/topic resolution: replace 'it/他/她/它/這個' with
        the topic entity from the previous turn when the raw question would
        otherwise retrieve nothing."""
        low = text.lower().strip()
        has_pronoun = any(
            w in low for w in (" it ", " it?", "it ", "他", "她", "它", "這個", "那个")
        )
        if not has_pronoun or not self._turns:
            return text
        prev_q = self._turns[-1][0]
        # extract content words from previous question as the topic
        import re as _re

        words = [
            w
            for w in _re.findall(r"[A-Za-z\u4e00-\u9fff]+", prev_q)
            if len(w) > 2
            and w.lower()
            not in ("what", "which", "who", "where", "when", "the", "is", "of", "capital", "city")
        ]
        if not words:
            return text
        topic = words[-1]
        replaced = _re.sub(r"\b(it|this)\b", topic, low)
        for zh in ("他", "她", "它", "這個", "那个"):
            replaced = replaced.replace(zh, topic)
        return replaced

    def _wrap_answer(self, question: str, answer: str) -> str:
        """Wrap a (possibly bare) answer into a natural sentence."""
        """Natural sentence wrapping: if the stored answer is already a full
        sentence, keep it; if bare (e.g. 'Paris'), embed a light frame."""
        a = answer.strip()
        if (
            len(a) > 0
            and (a[0].isupper() or "\u4e00" <= a[0] <= "\u9fff")
            and (a.endswith((".", "!", "?", "。", "！")))
        ):
            return a
        # Do not repeat the question back: a reply that begins with the user's
        # own sentence is a surface echo, and the input may not appear in the
        # answer at all (MEASUREMENT_MAP: the surface may not pose as content).
        if any("一" <= ch <= "鿿" for ch in a):
            return a if a.endswith(("。", "！", "？")) else f"{a}。"
        return a if a.endswith((".", "!", "?")) else f"{a}."

    def _remember_turn(self, question: str, answer: str) -> None:
        self._turns.append((question, answer))
        if len(self._turns) > 6:
            self._turns.pop(0)

    # ------------------------------------------------------------------
    # Public process
    # ------------------------------------------------------------------
    def process(self, text: str, context: Optional[Dict[str, Any]] = None) -> str:
        # Serialize concurrent calls: _last_route/_last_confidence are instance
        # state read immediately after this call by the provider. Without the
        # lock, concurrent requests would race and read each other's metadata.
        with self._process_lock:
            return self._process_inner(text, context)

    @staticmethod
    def _semantic_overlap_pass(resolved: str, ans: str, sim: float) -> bool:
        """高相似度（sim≥guard）放行；否則要求查詢內容詞與答案重疊。

        查詢內容詞（非停用詞英文 ≥3 字母或 ≥2 字中文）至少一個出現在
        答案中才放行；無內容詞視為放行（原 `qws and not any(...)` 等價）。
        """
        import re as _re

        guard_thr = threshold_value("semantic_qa.overlap_guard", 0.85)
        if sim >= guard_thr:
            return True
        stop = {
            "what",
            "is",
            "the",
            "of",
            "are",
            "there",
            "a",
            "an",
            "to",
            "in",
            "on",
            "how",
            "does",
            "do",
            "many",
            "much",
        }
        qws = [w.lower() for w in _re.findall(r"[A-Za-z]{3,}", resolved) if w.lower() not in stop]
        qws += [c for c in _re.findall(r"[\u4e00-\u9fff]{2,}", resolved)]
        if not qws:
            return True
        return any(
            w in ans.lower() or any(c in ans for c in w if "\u4e00" <= c <= "\u9fff") for w in qws
        )

    def _try_semantic_qa(self, text: str) -> Optional[str]:
        """語義 QA 路線：適用且命中 → wrapped 答案；否則 None。

        跳過命題式查詢（含 "=" 或以 "?=" 結尾）與 <3 字元短查詢；
        低相似度命中須通過內容詞重疊防護。
        """
        if self.semantic_qa is None or "=" in text or text.rstrip().endswith("?="):
            return None
        if len(text.strip()) < 3:
            return None
        resolved = self._resolve_coreference(text)
        hit = self.semantic_qa.answer(resolved)
        if hit is None:
            return None
        ans, sim = hit
        # A why-question needs an explanation. Retrieval returns the nearest
        # stored pair, which for "why is the sky blue" is the colour fact
        # ("blue") — a confident non-answer. Accept only an answer that
        # states a cause; otherwise decline so the fallback chain can
        # abstain honestly.
        if is_why_question(resolved) and not has_causal_evidence(ans):
            logger.debug("semantic QA: causal question, retrieved answer has no causal evidence")
            return None
        if not self._semantic_overlap_pass(resolved, ans, sim):
            return None
        self._last_route = "semantic-qa"
        self._last_confidence = min(0.95, max(0.5, sim))
        wrapped = self._wrap_answer(resolved, ans)
        self._remember_turn(text, wrapped)
        return wrapped

    def _process_inner(self, text: str, context: Optional[Dict[str, Any]] = None) -> str:
        # 0. Reflex / presets (greetings, canned replies) — single source.
        r = self._try_reflex(text)
        if r is not None:
            self._last_route = "reflex"
            self._last_confidence = 1.0
            return r
        # 1. Deterministic (real, not learned).
        r = self._try_math(text)
        if r is not None:
            self._last_route = "deterministic-math"
            self._last_confidence = 1.0
            return r
        r = self._try_logic(text)
        if r is not None:
            self._last_route = "deterministic-logic"
            self._last_confidence = 1.0
            return r
        # 2. Learned semantic QA (SLS gradient layer) — factual open questions.
        r = self._try_semantic_qa(text)
        if r is not None:
            return r
        # 3. Learned statistical core.
        core_hit = self._infer_from_core(text)  # r 已被 reflex/math/logic 佔用（str | None）
        if core_hit is not None:
            result, conf, route = core_hit
            # r: tuple[str, float, str]（_infer_from_core 契約）
            self._last_route = route
            self._last_confidence = conf
            return result
        self._last_route = "none"
        self._last_confidence = 0.0
        return text

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def save(self, path: str) -> None:
        """Persist engine state.

        Format ``unified/2`` = npz: the four (65536, 256) float32 gram tables
        are stored as raw ndarrays instead of JSON lists. Measured on a
        2-example engine: JSON was 325 MB, 64 s to write and ~2.3 GB of
        Python objects to parse back (list-of-lists ≈ 36 B/float vs 4 B in
        binary) — enough to OOM-kill the process on load. npz keeps the
        matrices at their native 256 MB total with zero parse inflation.
        Legacy ``unified/1`` JSON files remain readable via load().
        """
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        meta = {
            "format": "unified/2",
            "cap_bytes": self._cap_bytes,
            "frozen": self._frozen,
            "semantic_qa": self.semantic_qa.to_dict() if self.semantic_qa else None,
        }
        core_arrays = {
            "core_pos": self.core._pos,
            "core_trans": self.core._trans,
            "core_gram": self.core._gram,
            "core_gram3": self.core._gram3,
            "core_gram5": self.core._gram5,
            "core_uni": self.core._uni,
            "core_feat": self.core._feat,
            "core_feat_bool": self.core._feat_bool,
        }
        scalars = np.array(
            [
                self.core.max_seq,
                self.core._true_total,
                self.core._false_total,
                self.core._samples_seen,
                self.core._bytes_seen,
            ],
            dtype=np.float64,
        )
        try:
            with open(path, "wb") as fh:
                np.savez(
                    fh,
                    # <U… string array (NOT object dtype) so load() can use
                    # allow_pickle=False.
                    meta=np.array(json.dumps(meta)),
                    scalars=scalars,
                    **core_arrays,  # type: ignore[arg-type]  # numpy stubs 缺 **kwds 參數
                )
        except Exception as e:
            logger.error("unified: npz save failed (%s); falling back to json", e)
            state = {
                "format": "unified/1",
                "core": self.core.to_dict(),
                "cap_bytes": self._cap_bytes,
                "frozen": self._frozen,
                "semantic_qa": self.semantic_qa.to_dict() if self.semantic_qa else None,
            }
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(state, fh)

    def load(self, path: str) -> bool:
        if not os.path.exists(path):
            return False
        # unified/2 (npz) — sniff the zip magic before json parsing.
        with open(path, "rb") as fh:
            magic = fh.read(2)
        if magic == b"PK":
            return self._load_npz(path)
        return self._load_json(path)

    def _load_npz(self, path: str) -> bool:
        try:
            with np.load(path, allow_pickle=False) as data:
                meta = json.loads(str(data["meta"]))
                if meta.get("format") != "unified/2":
                    logger.warning("unified: incompatible format %r", meta.get("format"))
                    return False
                sc = data["scalars"]
                self.core._true_total = float(sc[1])
                self.core._false_total = float(sc[2])
                self.core._samples_seen = int(sc[3])
                self.core._bytes_seen = int(sc[4])
                self.core._pos = _np_as_float32(data["core_pos"])
                self.core._trans = _np_as_float32(data["core_trans"])
                self.core._gram = _np_as_float32(data["core_gram"])
                self.core._gram3 = _np_as_float32(data["core_gram3"])
                self.core._gram5 = _np_as_float32(data["core_gram5"])
                self.core._uni = _np_as_float32(data["core_uni"])
                self.core._feat = _np_as_float32(data["core_feat"])
                self.core._feat_bool = _np_as_float32(data["core_feat_bool"])
            self._cap_bytes = meta.get("cap_bytes", self._cap_bytes)
            self._frozen = meta.get("frozen", False)
            sq = meta.get("semantic_qa")
            if sq:
                if self.semantic_qa is None:
                    self.semantic_qa = SemanticQA()
                self.semantic_qa.load_dict(sq)
            logger.info("unified: loaded npz state from %s", path)
            return True
        except Exception as e:
            logger.warning("unified: npz load failed: %s", e, exc_info=True)
            return False

    def _load_json(self, path: str) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                state = json.load(fh)
            if state.get("format") != "unified/1":
                logger.warning("unified: incompatible format %r", state.get("format"))
                return False
            self.core = FixedSizeCore.from_dict(state["core"])
            self._cap_bytes = state.get("cap_bytes", self._cap_bytes)
            self._frozen = state.get("frozen", False)
            sq = state.get("semantic_qa")
            if sq:
                if self.semantic_qa is None:
                    self.semantic_qa = SemanticQA()
                self.semantic_qa.load_dict(sq)
            return True
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("unified: failed to load %s: %s", path, exc)
            return False

    def freeze(self) -> None:
        self._frozen = True

    def unfreeze(self) -> None:
        self._frozen = False
