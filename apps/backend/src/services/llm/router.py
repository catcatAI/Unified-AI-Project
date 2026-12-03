"""

Angela LLM Service - Angela 的智能對話引擎
============================================
這是 Angela 的核心大腦服務，負責：
1. 調用本地或遠端 LLM 模型
2. 整合 Angela 的認知系統
3. 生成符合 Angela 個性的回應

這個服務不是讓模型直接與用戶對話，
而是讓 Angela 作為中介，調用模型來產生回應。
"""

# LAYER: surface

import asyncio
import hashlib
import json
import logging
import os
import random
import re
import time
from collections import OrderedDict, deque
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Coroutine,
    Dict,
    List,
    NamedTuple,
    Optional,
    Tuple,
    cast,
)

from core.interfaces.protocols import ChatMessage, ChatResponse, LLMResponse
from core.interfaces.service_registry import get_registry
from core.prompt_manager import detect_response_language
from core.system.config.magic_numbers import lifecycle_value, llm_param, timeout_value
from core.system.config.network_defaults import (
    ANTHROPIC_API_BASE,
    DEEPSEEK_API_BASE,
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_GOOGLE_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OPENAI_MODEL,
    LLAMACPP_HOST,
    LLM_REQUEST_TIMEOUT,
    OPENAI_API_BASE,
    get_ollama_base_url,
)
from core.utils import any_keyword, safe_error

AutoDecision: Any
AutoBackendChoice: Any
try:
    from ai.response.neuro_auto_selector import AutoBackendChoice, AutoDecision
except ImportError:
    AutoDecision = None
    AutoBackendChoice = None

if TYPE_CHECKING:
    from ai.lifecycle.unified_memory_coordinator import UnifiedMemoryCoordinator
    from ai.response.composer import ResponseComposer
    from ai.response.deviation_tracker import DeviationTracker
    from ai.response.neuro_auto_selector import NeuroAutoSelector
    from ai.response.template_matcher import TemplateMatcher

# Model Bus pipeline
from ai.core.model_bus import ModelBus
from ai.core.query_classifier import QueryClassifier, QueryType
from ai.core.unicode_utils import to_simplified
from ai.meta.priority_negotiator import (
    PriorityNegotiator,
    abstain_voter,
    angela_emotion_voter,
    causal_voter,
    dli_state_voter,
    emotional_voter,
    heartbeat_voter,
    intent_voter,
    lifecycle_voter,
    meta_calibration_voter,
)
from ai.reasoning.question_shape import WHY_QUESTION_RE
from core.system.state_store.global_store import state_store
from services.llm.capability_catalog import (
    build_capability_snapshot,
    render_capability_response,
)

# Prompt builder utilities
from services.llm.prompt_builder import (
    _enforce_prompt_budget,
    construct_angela_prompt,
    get_biological_state,
    get_formula_summaries,
)
from services.llm.providers.anthropic import AnthropicAPIBackend

# LLM provider backends
from services.llm.providers.base import BaseLLMBackend
from services.llm.providers.google import GoogleAPIBackend
from services.llm.providers.llamacpp import LlamaCppBackend
from services.llm.providers.ollama import OllamaBackend
from services.llm.providers.openai import OpenAIAPIBackend
from services.llm.providers.registry import LLMBackend
from services.llm.providers.unified import UnifiedBackend


def clock_query_kind(text: str) -> Optional[str]:
    """Classify a time/date question: "time", "date", "both", or None.

    Module-level so the API pipeline (agent routing runs BEFORE the router
    engine) can skip agent handling for clock queries and let the
    deterministic clock step answer. Tight patterns only: bare 時間 must
    not match (時間管理 etc.).
    """
    t = (text or "").strip()
    # A *recall* question is not a clock question: "我剛才說我幾點開會？" asks
    # for something the user said earlier, not for the time now. The clock
    # answering "現在19點27分" is the "chicken-and-duck" shape.
    if re.search(r"(剛才|剛剛|之前|先前|說過|提過|講過|我說過|what did i say)", t, re.IGNORECASE):
        return None
    wants_time = bool(re.search(r"(幾點|几点|几点了|幾點了)", t))
    wants_date = bool(re.search(r"(今天.*(幾號|几号|星期|日期|幾月|几月)|今天是)", t))
    if wants_time and wants_date:
        return "both"
    if wants_time:
        return "time"
    if wants_date:
        return "date"
    return None


def is_clock_query(text: str) -> bool:
    """True when clock_query_kind() is not None (compat alias)."""
    return clock_query_kind(text) is not None


# PriorityNegotiator singleton — registered once at import time.
# Voter weights are config-overridable (lifecycle_value) with identical
# defaults, so behavior is unchanged unless an operator tunes them.
_negotiator = PriorityNegotiator()
_negotiator.register_voter(
    "lifecycle",
    lifecycle_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.lifecycle", 0.8),
)
_negotiator.register_voter(
    "emotional",
    emotional_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.emotional", 0.7),
)
_negotiator.register_voter(
    "intent", intent_voter, weight_fn=lambda ctx: lifecycle_value("voter_weight.intent", 0.6)
)
_negotiator.register_voter(
    "angela_emotion",
    angela_emotion_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.angela_emotion", 0.9),
)
_negotiator.register_voter(
    "causal", causal_voter, weight_fn=lambda ctx: lifecycle_value("voter_weight.causal", 0.5)
)
_negotiator.register_voter(
    "meta_calibration",
    meta_calibration_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.meta_calibration", 0.4),
)
_negotiator.register_voter(
    "heartbeat",
    heartbeat_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.heartbeat", 0.3),
)
_negotiator.register_voter(
    "dli_state",
    dli_state_voter,
    weight_fn=lambda ctx: lifecycle_value("voter_weight.dli_state", 0.4),
)
_negotiator.register_voter(
    "abstain", abstain_voter, weight_fn=lambda ctx: lifecycle_value("voter_weight.abstain", 0.5)
)

# 簡單日誌設置
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("angela_llm")

# Known fallback/error strings from engines — never return these as direct hits
_KNOWN_FALLBACK_RESPONSES = frozenset(
    {
        "抱歉，我没理解你的意思。",
        "抱歉，我沒理解你的意思。",
        "抱歉，我暂时无法理解你的意思。",
        "抱歉，我無法理解你的意思。",
        "抱歉，我无法理解这些步骤。",
        "Sorry, I didn't understand what you meant.",
        "Sorry, I couldn't understand what you meant.",
        # Ignorance templates (templates_data.json [17]/[18]): serving "I
        # don't know" from a template blocks the LLM/fallback chain that
        # could actually answer (live 2026-10-10: Unity code request).
        "不好意思，这个我不太确定...",
        "不好意思，這個我不太確定...",
        "抱歉，这个我帮不了你...不过我可以陪你一起想！",
        "抱歉，這個我幫不了你...不過我可以陪你一起想！",
    }
)

# 正規化字元：尾隨標點/空白剥除後再比對 known-fallback 集（模板 replace、
# 引擎重排常帶 尾點/省略號 變體，exact strip 比對會漏）。
_FALLBACK_STRIP_CHARS = "。．.!！?？…~～;；:：\"'，,、 \t"


def _normalize_fallback_text(text: Optional[str]) -> str:
    t = (text or "").strip().lower()
    while t and t[-1] in _FALLBACK_STRIP_CHARS:
        t = t[:-1].rstrip()
    return t


_KNOWN_FALLBACK_NORM = frozenset(_normalize_fallback_text(s) for s in _KNOWN_FALLBACK_RESPONSES)


def _is_known_fallback(text: Optional[str]) -> bool:
    """已知棄權/錯誤字串（含尾隨標點變體）→ True，不得作為答案。"""
    return _normalize_fallback_text(text) in _KNOWN_FALLBACK_NORM


# Honest-abstain 文案（Tier 1.5/1.6 與離線兜底）。語言鍵控：英文查詢離線時
# 不得收到中文回答（語言層寫死＝2026-10-19 同族缺陷）。其中文/英文字串的
# 特徵子串同步鏡入 _template_nonanswer_reject 與
# ham_manager._UNSERVABLE_CONTENT_MARKERS——棄權永遠不可被化石化/GARDEN 學習。
_HONEST_NO_ANSWER = {
    "zh": "{name}，這個問題我目前還沒有足夠的知識能正確回答。你可以問我數學、邏輯，或我學過的事實。",
    "en": (
        "{name}, I don't have enough knowledge to answer this correctly yet. "
        "You can ask me math, logic, or facts I've learned."
    ),
}
_HONEST_CANNOT_DO = {
    "zh": "{name}，這個任務我目前做不到{why}。",
    "en": "{name}, I can't complete this task right now{why}.",
}
_HONEST_CANNOT_DO_WHY = {
    "zh_no_llm": "（沒有可用的語言模型）",
    "zh_llm": "（目前的能力無法完成）",
    "en_no_llm": " (no language model is available)",
    "en_llm": " (beyond my current ability)",
}
# Abstain 通道信封（v1）：結構化「不知道/做不到」欄位，掛在
# LLMResponse.metadata["abstain"]。Additive 契約——無棄權的正常回答沒有此鍵；
# 客戶端必須忽略未知 keys/reasons；只有破壞性重塑才 bump "v"（升級換代空間）。
ABSTAIN_ENVELOPE_VERSION = 1
_OFFLINE_TEMPLATE_TEXT = {
    "zh": "（核心 LLM 目前離線中，但我依然能感受到你。能稍微等我一下嗎？）",
    "en": "(Core LLM is offline right now, but I can still feel your presence. Can you wait a moment?)",
}
_OFFLINE_ERROR_TEXT = {
    "zh": "（系統核心對話模組載入失敗，請檢查後端日誌。）",
    "en": "(Core dialogue module failed to load; check the backend logs.)",
}


def _usable_templates(templates) -> list:
    """Templates that may actually be served to a user.

    A template whose text is one of the known "I don't understand" fallbacks
    must never win: serving it from the template layer blocks the LLM that
    could really answer (live 2026-10-10 Unity code request).
    """
    return [t for t in (templates or []) if not _is_known_fallback(getattr(t, "content", ""))]


# "Is this asking for information?" — question marks, English interrogatives,
# Chinese interrogatives, and explain/introduce request verbs. Used to decide
# whether a query may be answered by a feeling template. Deliberately excludes
# bare time words: the classifier's TRAINED dictionary tags 今天/明天 as
# `knowledge`, so "我今天很開心" was treated as a query and lost its reply.
_INFORMATION_REQUEST_RE = re.compile(
    r"[?？]\s*$"
    r"|^\s*(what|who|when|where|why|how|which|tell me|explain|please explain)\b"
    r"|(?:什么|什麼|哪些|如何|為何|为何|为什么|為什麼|哪里|哪裏|哪裡|是不是|能否|是否|"
    r"多少|誰|谁|怎麼|怎么|幾|几)"
    r"|(?:解釋|解释|介紹|介绍|說說|说说|講講|讲讲|聊聊|談談|谈谈)",
    re.IGNORECASE,
)


# A keyword the surrounding sentence negates must not count as a match: with
# substring matching, `难过` inside `我不难过` and `开心` inside `我不太开心`
# both used to win and answer the opposite of what was said.
_NEGATORS = ("不", "沒", "没", "無", "无", "非", "別", "别", "未", "勿", "甭")
# Intensifiers/adverbs that may sit between the negator and the keyword
# (`不太开心`, `不怎么开心`, `不是很高兴`).
_NEGATION_BRIDGES = frozenset("太很是否怎幺么咋多好够会會算也")
_NEGATION_BRIDGE_LIMIT = 2
# Trailing antonym modifiers that reverse a positive keyword: the message
# says 心情好 but 差 immediately follows, so 心情好 must NOT match the joy
# template (measured 2026-10-19: "我今天心情好差…" served comfort_joy
# "看到你開心…" — the opposite mood).
_ANTONYM_SUFFIXES = frozenset("差糟烂爛坏壞烦煩闷悶乱亂苦不")

# Translation-shaped requests (imperative or question form). These are model
# work — canned templates must never answer them (measured 2026-10-19:
# "翻譯：我愛你成英文" matched intimacy kw 爱你 → served "我也愛你！").
_TRANSLATION_REQUEST_RE = re.compile(
    r"翻譯|翻译|翻成|翻為|翻为"
    r"|\btranslate\b|\btranslation\b"
    r"|(?:英文|日文|中文|法文|韓文|韩文|德文).{0,6}(?:怎麼說|怎么说|怎麼寫|怎么写)"
    r"|(?:怎麼說|怎么说|怎麼講|怎么讲).{0,6}(?:英文|日文|中文|法文)",
    re.IGNORECASE,
)

# The "what did I just say" shape — a memory question, owned by the recall
# layer (services/llm/memory_integration.py). Only the meta prefix is listed:
# 記得 is left out on purpose ("記得帶傘" is a reminder, not a memory query).
_RECALL_META_QUESTION = re.compile(
    r"剛才|刚刚|剛剛|之前說|之前说|先前說|先前说|我說過|我说过|說過|说过|"
    r"\bwhat did i say\b|\bsaid earlier\b",
    re.IGNORECASE,
)

# A causal question asks *why*, so a stored attribute ("blue") is a
# confident non-answer rather than an explanation. With a generator
# registered the knowledge layer defers these (see `_try_knowledge`). The
# pattern lives in ai/reasoning/question_shape so the native knowledge path,
# the semantic-QA layer and this deferral cannot disagree about the shape.
_CAUSAL_QUESTION_RE = WHY_QUESTION_RE


def _is_negated(folded: str, keyword: str, index: int) -> bool:
    """True when a negator immediately governs the keyword at *index*, or a
    trailing antonym modifier reverses it (``心情好`` inside ``心情好差``).

    Keywords that themselves start with a negator (``不开心``) are negated
    phrases in their own right, so they stay valid.
    """
    if keyword.startswith(_NEGATORS):
        return False
    end = index + len(keyword)
    if end < len(folded) and folded[end] in _ANTONYM_SUFFIXES:
        return True
    pos = index - 1
    bridges = 0
    while pos >= 0 and folded[pos] in _NEGATION_BRIDGES and bridges < _NEGATION_BRIDGE_LIMIT:
        pos -= 1
        bridges += 1
    return pos >= 0 and folded[pos] in _NEGATORS


def _pick_relevant_template(templates, message: str):
    """Return the template whose keyword best matches *message*, or ``None``.

    Longest keyword wins, so a specific phrase beats a generic fragment
    (``不开心`` → comfort_sad rather than ``开心`` → joy).

    Keywords are Simplified and the user may write Traditional, so the message
    is folded to the library's script before comparing (matching only — the
    user's own text is never rewritten).
    """
    folded = to_simplified(message or "").lower()
    best = None
    best_len = 0
    for template in templates or []:
        for keyword in getattr(template, "keywords", []) or []:
            # The keywords live in Simplified; the user may write Traditional
            # (「我感到孤單」 vs the keyword 「孤独」), so both sides are folded.
            keyword_lower = to_simplified(str(keyword)).lower().strip()
            if len(keyword_lower) < 2 or len(keyword_lower) <= best_len:
                continue
            index = folded.find(keyword_lower)
            if index < 0 or _is_negated(folded, keyword_lower, index):
                continue
            best_len = len(keyword_lower)
            best = template
    return best


_BACKEND_FACTORIES: Dict[str, str] = {
    "llama_cpp": "_init_llamacpp",
    "llama_cpp_qwen": "_init_llamacpp_qwen",
    "llama_cpp_gemma": "_init_llamacpp_gemma",
    "ollama": "_init_ollama",
    "openai": "_init_openai",
    "deepseek": "_init_deepseek",
    "anthropic": "_init_anthropic",
    "google": "_init_google",
    "unified": "_init_unified",
}


class GenerationParams(NamedTuple):
    """Immutable per-request generation parameters — avoids self._gen_* race condition."""

    timeout: float = 30.0
    temperature: float = 0.7
    max_tokens: int = 512


# Retry configuration for LLM API calls
LLM_MAX_RETRIES: int = 2  # up to 3 total attempts
LLM_RETRY_BASE_DELAY: float = 1.0  # seconds
LLM_RETRY_MAX_DELAY: float = 8.0
LLM_RETRY_JITTER: float = 0.5
_NON_RETRYABLE_ERROR_MARKERS = (
    "maximum context length",
    "context_length_exceeded",
    "context length exceeded",
    "prompt is too long",
    "too many tokens",
)


def _is_non_retryable_llm_error(error: str) -> bool:
    normalized = str(error or "").lower()
    return any(marker in normalized for marker in _NON_RETRYABLE_ERROR_MARKERS)


async def _call_with_retry(
    coro_factory: Callable[[], Coroutine[Any, Any, Optional[LLMResponse]]],
    max_retries: int = LLM_MAX_RETRIES,
    base_delay: float = LLM_RETRY_BASE_DELAY,
    label: str = "llm",
) -> LLMResponse:
    """Call an LLM backend with exponential backoff + jitter retry."""
    last_error: Optional[str] = None
    for attempt in range(max_retries + 1):
        try:
            response = await coro_factory()
            if response is not None and not response.error:
                if attempt > 0:
                    logger.info(f"[retry] {label} succeeded on attempt {attempt + 1}")
                return response
            last_error = response.error if response else "empty response"
            if response is None:
                raise asyncio.TimeoutError("empty response")
            if _is_non_retryable_llm_error(last_error):
                logger.warning(f"[{label}] non-retryable backend error: {last_error}")
                return response
        except (asyncio.TimeoutError, Exception) as e:
            last_error = safe_error(e)
            if _is_non_retryable_llm_error(last_error):
                raise
            if attempt < max_retries:
                delay = min(
                    base_delay * (2**attempt) + random.random() * LLM_RETRY_JITTER,
                    LLM_RETRY_MAX_DELAY,
                )
                logger.warning(
                    f"[retry] {label} attempt {attempt + 1} failed: {e}, retrying in {delay:.1f}s"
                )
                await asyncio.sleep(delay)
                continue
            raise
    # All retries exhausted
    raise asyncio.TimeoutError(f"{label} failed after {max_retries + 1} attempts: {last_error}")


# Lazy import for memory enhancement system - deferred until first use
_memory_modules_loaded = False
_MEMORY_ENHANCED: Optional[bool] = None
# 延遲綁定先預聲明（R35；_load_memory_modules 成功時賦真類，失敗保持 None）：
HAMMemoryManager: Any = None
AngelaState: Any = None
UserImpression: Any = None
MemoryTemplate: Any = None
PrecomputeService: Any = None
PrecomputeTask: Any = None
get_template_library: Any = None
TaskGenerator: Any = None

# New subsystem imports (extracted from this module)
from services.llm.emotion_analyzer import EmotionAnalyzer

# MemoryIntegration imported lazily inside __init__ to avoid circular import:
# router.py -> memory_integration.py -> (TYPE_CHECKING) -> router.py


def _load_memory_modules() -> bool:
    """Lazy load memory enhancement modules on first access"""
    global _memory_modules_loaded, _MEMORY_ENHANCED
    global HAMMemoryManager, AngelaState, UserImpression, MemoryTemplate
    global PrecomputeService, PrecomputeTask, get_template_library, TaskGenerator

    if _memory_modules_loaded:
        return bool(_MEMORY_ENHANCED)

    _memory_modules_loaded = True

    try:
        from ai.memory.ham_memory.ham_manager import HAMMemoryManager as _HAM
        from ai.memory.memory_template import AngelaState as _AS
        from ai.memory.memory_template import MemoryTemplate as _MT
        from ai.memory.memory_template import UserImpression as _UI
        from ai.memory.precompute_service import PrecomputeService as _PS
        from ai.memory.precompute_service import PrecomputeTask as _PT
        from ai.memory.task_generator import TaskGenerator as _TG
        from ai.memory.template_library import get_template_library as _GTL

        HAMMemoryManager = _HAM
        AngelaState = _AS
        UserImpression = _UI
        MemoryTemplate = _MT
        PrecomputeService = _PS
        PrecomputeTask = _PT
        get_template_library = _GTL
        TaskGenerator = _TG

        _MEMORY_ENHANCED = True
        logger.info("Memory enhancement modules loaded successfully")
    except ImportError as e:
        logger.warning(f"Memory enhancement modules not available: {e}", exc_info=True)
        logger.info("Running without memory enhancement (LLM will be called directly)")
        _MEMORY_ENHANCED = False

    return bool(_MEMORY_ENHANCED)


def is_memory_enhanced() -> bool:
    """Lazy check if memory enhancement is available"""
    if _MEMORY_ENHANCED is None:
        _load_memory_modules()
    return bool(_MEMORY_ENHANCED)


# For backward compatibility — callable, NOT a bool. Use is_memory_enhanced() for bool checks.
def MEMORY_ENHANCED():
    """Check if memory enhancement modules are available. Must be called: MEMORY_ENHANCED(), not if MEMORY_ENHANCED."""
    return is_memory_enhanced()


# The similarity a neural retrieval must reach before it answers (the
# trained facts and the taught pairs are both here).
# The taught questions score ≈1.0; an unrelated question sits around
# 0.7–0.8. The gate is set high on purpose: a wrong answer from the
# neural layer is worse than a canned line.
_NEURAL_RETRIEVAL_MIN_SIM = 0.95


class AngelaLLMService:
    """
    Angela 的 LLM 服務 - 核心大腦
    ================================
    這個服務不是讓模型直接與用戶對話，
    而是讓 Angela 作為中介，調用模型來產生回應。

    設計原則：
    1. Angela 是對話的中介者
    2. 模型回應必須經過 Angela 的個性化處理
    3. 整合 Angela 的認知和情感系統
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """初始化 LLM 服務"""
        if getattr(self, "_initialized", False):
            return

        self.config = config or self._get_default_config()
        self.backends: Dict[LLMBackend, BaseLLMBackend] = {}
        self.active_backend: Optional[BaseLLMBackend] = None
        # Initialize alongside active_backend: _maybe_cloud_fusion and other
        # paths read this before any backend selection has assigned it
        # (AttributeError on first request otherwise).
        self.active_backend_type: Optional[LLMBackend] = None

        self.enable_memory_enhancement = (self.config.get("settings") or {}).get(
            "enable_memory_enhancement", True
        )
        self.is_available = False

        # Honest-abstain 遙測（Tier 1.5/1.6 拒答/拒做次數）；get_abstain_stats() 讀取。
        self._abstain_counts: Dict[str, int] = {"honest-no-answer": 0, "honest-cannot-do": 0}
        # Abstain 閉環（v1）：每回合棄權結果的有界窗口（True=棄權）；
        # get_abstain_routing() 聚合給 abstain_voter（PriorityNegotiator）。
        self._abstain_recent: deque = deque(maxlen=20)

        # Backends pruned by the startup health check (enabled in config but
        # unhealthy at boot, e.g. llama.cpp server started after Angela).
        # _maybe_revive_backends() re-probes them on the request path so a
        # late-starting LLM is picked up without a server restart.
        self._pruned_backends: Dict[Any, Any] = {}
        self._last_revive_check: float = 0.0
        # Dual-model executor health cache (Phase 3 slice).
        self._qwen_last_check: float = 0.0
        self._qwen_healthy: bool = False

        # Last known health per backend, recorded by every place that already
        # probes check_health() (boot selection, demote, revive). /llm/status
        # reads this instead of issuing its own network probes, so it reports
        # truth without blocking the endpoint or burning cloud quota.
        self._health_cache: Dict[Any, str] = {}

        # LLM modes: TWO distinct concepts, one resolver (D1 convergence).
        #
        #   deployment.mode  — the CATEGORY GATE: which backend categories may
        #                      be registered (local | local+llm | llm | auto).
        #   settings.llm_mode — the SELECTION STRATEGY: standard (fixed
        #                      priority order) or auto (the engine picks the
        #                      best backend per request).
        #
        # They used to share one variable, and `deployment.mode` won: with the
        # shipped config (deployment.mode=local) the strategy was pinned to
        # "local", so `settings.llm_mode: auto` — the documented way to turn
        # auto-selection on — never took effect and the auto-selector never
        # ran. Two variables, one resolver, no shadowing.
        self._deployment_mode, self._llm_mode = self._resolve_modes()

        self.auto_selector: Optional["NeuroAutoSelector"] = None

        self._initialized = True

        # Model Bus capability-based routing
        self.model_bus: Optional[ModelBus] = None
        self.query_classifier: Optional[QueryClassifier] = None

        # MetaController for confidence calibration
        self.meta_controller: Optional[Any] = None

        # 初始化各後端
        self._init_backends()

        # ========== 基础统计信息（无条件初始化）==========
        # 修复：无论 MEMORY_ENHANCED 如何，都必须初始化 stats
        # 否则在 generate_response 中访问 self.stats 会导致 AttributeError
        self.stats = {
            "total_requests": 0,
            "memory_hits": 0,
            "llm_calls": 0,
            "memory_hit_rate": 0.0,
            "average_response_time": 0.0,
            "total_response_time": 0.0,
            "composed_responses": 0,
            "hybrid_responses": 0,
            "token_savings_rate": 0.0,
            "cache_hits": 0,
        }

        # ========== P0-2: Response Composition & Matching System ==========
        self._init_response_system()

        # ========== 情感识别系统（委派到 EmotionAnalyzer）==========
        self.emotion_analyzer = EmotionAnalyzer()

        # ========== 记忆集成系统（委派到 MemoryIntegration）==========
        # Lazy import to break circular: router -> memory_integration -> (TYPE_CHECKING) -> router
        from services.llm.memory_integration import MemoryIntegration

        self.memory_integration = MemoryIntegration(self)

        routing = self.config.get("routing") or {}
        self._angela_fallback_chain = routing.get("fallback_chain", [])
        self._angela_intent_routing = routing.get("intent_routing", {})

        # ========== LLM response cache (expensive-generation only) ==========
        # Caches ONLY responses that required a real LLM generation call.
        # Deterministic retrieval paths (templates / memory / knowledge /
        # honest-fallback) are NEVER cached: their sources grow continuously,
        # so caching them would freeze intelligence and break the learning
        # loop. See _is_cacheable_response().
        self._response_cache: "OrderedDict[str, Tuple[float, LLMResponse]]" = OrderedDict()

        # ========== 路由清單（manifest）＋引擎 ==========
        # 把決策瀑布整理成聲明式清單；引擎為唯一執行者。
        # ANGELA_ROUTING_ENGINE=0 可切回 legacy 瀑布（逃生門）。
        from services.llm.routing import RouteManifest, RoutingEngine

        self._routing_engine = RoutingEngine()
        self._routing_manifest = RouteManifest()
        self._use_routing_engine = os.environ.get("ANGELA_ROUTING_ENGINE", "1") != "0"
        self._register_route_connectors()

    # ------------------------------------------------------------------
    # Response cache helpers
    # ------------------------------------------------------------------

    def invalidate_response_cache(self) -> int:
        """Drop all cached responses (call after learning/KB/template updates).

        Returns the number of entries evicted.
        """
        n = len(self._response_cache)
        self._response_cache.clear()
        return n

    @staticmethod
    def _normalize_for_cache(message: str) -> str:
        """Canonical form of a user message for cache identity."""
        return " ".join((message or "").lower().split())

    @staticmethod
    def _is_cacheable_response(response: LLMResponse) -> bool:
        """Only generative LLM responses are cacheable.

        Deterministic retrievals are excluded because their underlying
        sources keep growing (templates learned per-turn, HAM memories,
        knowledge base) — a cached copy would go stale the moment the
        system learns something new. Fallbacks are cheap + state-dependent,
        so they are excluded too.
        """
        if response is None or not (response.text or "").strip():
            return False
        meta = getattr(response, "metadata", None) or {}
        if meta.get("knowledge") or meta.get("fallback") or meta.get("cached"):
            return False
        # "neural" here means a *taught pair* found by encoder similarity (the
        # unified engine's memory), not a generated answer: the store grows as
        # the user teaches, so a cached replay would survive a correction.
        if getattr(response, "hit_source", None) in ("template", "memory", "neural"):
            return False
        non_generative_models = {"template-based", "honest-no-answer", "ensemble"}
        return (response.model or "") not in non_generative_models

    def _response_cache_enabled(self) -> bool:
        """Config-gated (routing.response_cache.enabled, default on).

        Deliberately NOT compute_bool(): the cache saves CPU on low-power
        hardware too, so a battery-saver profile must not disable it.
        """
        from core.system.config.magic_numbers import _get as _cfg

        return bool(_cfg("routing.response_cache.enabled", True))

    def _response_cache_key(self, user_message: str, context: Dict[str, Any]) -> Optional[str]:
        """Cache identity: normalized message + routing-relevant context keys.

        Contextual conversations (explicit history) are NEVER cached — their
        responses depend on state outside the key.
        """
        if not self._response_cache_enabled():
            return None
        for history_key in ("messages", "history", "conversation"):
            if context.get(history_key):
                return None
        relevant = {
            k: context.get(k)
            for k in ("routing_mode", "fusion_strategy", "language", "use_ensemble")
            if context.get(k) is not None
        }
        try:
            ctx_hash = hashlib.md5(
                json.dumps(relevant, sort_keys=True, default=str).encode("utf-8"),
                usedforsecurity=False,
            ).hexdigest()[:8]
        except Exception:
            ctx_hash = "noc"
        return f"{self._normalize_for_cache(user_message)}|{ctx_hash}"

    def _response_cache_get(self, key: str) -> Optional[LLMResponse]:
        """TTL-aware lookup; returns None on miss/expiry."""
        if not key:
            return None
        entry = self._response_cache.get(key)
        if entry is None:
            return None
        expires_at, response = entry
        if time.time() > expires_at:
            del self._response_cache[key]
            return None
        self._response_cache.move_to_end(key)
        return response

    def _response_cache_put(self, key: str, response: LLMResponse) -> None:
        """Store a *cacheable* response with short TTL + size cap.

        Short-by-design TTL keeps staleness bounded even without explicit
        invalidation; learning endpoints call invalidate_response_cache().
        """
        if not key or not self._is_cacheable_response(response):
            return
        from core.system.config.magic_numbers import (
            cache_value,
            timing_value,
        )

        ttl = timing_value("ai.router.response_cache_ttl", 90.0)
        max_size = cache_value("ai.router.response_cache_size", 64)
        meta = dict(getattr(response, "metadata", None) or {})
        meta["cached"] = True
        try:
            response.metadata = meta
        except Exception as e:
            logger.debug(f"Response metadata cache flag not set (frozen object?): {e}")
        self._response_cache[key] = (time.time() + ttl, response)
        self._response_cache.move_to_end(key)
        while len(self._response_cache) > max_size:
            self._response_cache.popitem(last=False)

    def _get_preprocessing_plan(self, user_message: str, context: Dict[str, Any]) -> Any:
        from services.llm.context_scheduler import QueryPreprocessingPlan, get_context_scheduler

        existing = context.get("_preprocessing_plan")
        if isinstance(existing, dict):
            return QueryPreprocessingPlan(**existing)
        return get_context_scheduler().plan_query(user_message, context)

    async def _submit_waiting(
        self,
        coro: Coroutine[Any, Any, Any],
        timeout: float,
        label: str,
        raise_on_timeout: bool = False,
    ) -> Any:
        from core.waiting_scheduler import get_waiting_scheduler

        try:
            result = await get_waiting_scheduler().submit(coro, timeout=timeout, label=label)
        except (ImportError, AttributeError):
            result = await asyncio.wait_for(coro, timeout=timeout)
        if result is None and raise_on_timeout:
            raise asyncio.TimeoutError(f"WaitingScheduler returned no result for {label}")
        return result

    async def _submit_backend_call(
        self,
        backend: Any,
        *,
        prompt: str,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        timeout: float,
        label: str,
        **kwargs: Any,
    ) -> Optional[LLMResponse]:
        return cast(
            Optional[LLMResponse],
            await self._submit_waiting(
                backend.generate(
                    prompt=prompt,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs,
                ),
                timeout=timeout,
                label=label,
                raise_on_timeout=True,
            ),
        )

    async def generate_response(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> LLMResponse:
        """Cached entry point — delegates to generate_response_full.

        Cache hits are marked via metadata["cached"]=True so callers/tests
        can detect them.
        """
        from ai.core.query_classifier import ROUTE_CAPABILITY_CATALOG

        context = context or {}
        preprocessing_plan = self._get_preprocessing_plan(user_message, context)
        if preprocessing_plan.route_hint == ROUTE_CAPABILITY_CATALOG:
            return await self.generate_response_full(user_message, context)
        cache_key = self._response_cache_key(user_message, context)
        # None 鍵＝不可緩存（與舊傳 None→miss 同結果，顯式短路）。
        if cache_key is None:
            response = await self.generate_response_full(user_message, context)
            return response
        cached = self._response_cache_get(cache_key)
        if cached is not None:
            self.stats["cache_hits"] += 1
            logger.debug("[Router] Response cache hit for: %.60s", user_message)
            return cached
        response = await self.generate_response_full(user_message, context)
        self._response_cache_put(cache_key, response)
        return response

    def _capability_response(self, user_message: str) -> LLMResponse:
        snapshot = build_capability_snapshot(self)
        text = render_capability_response(snapshot)
        return LLMResponse(
            text=text,
            backend="capability-catalog",
            model="runtime-registry",
            confidence=0.99,
            metadata={
                "route": "capability-catalog",
                "source": "runtime_registry",
                "query": user_message,
                "agent_count": len(snapshot.get("agents", [])),
                "backend_count": len(snapshot.get("backends", [])),
                "handler_count": len(snapshot.get("handlers", [])),
            },
        )

    def _init_response_system(self) -> None:
        """初始化 P0-2 响应组合与匹配系统"""
        try:
            from ai.response.composer import ResponseComposer
            from ai.response.deviation_tracker import DeviationTracker, ResponseRoute
            from ai.response.template_matcher import TemplateMatcher

            self.template_matcher: Optional[TemplateMatcher] = TemplateMatcher()
            self.response_composer: Optional[ResponseComposer] = ResponseComposer()
            self.deviation_tracker: Optional[DeviationTracker] = DeviationTracker()
            self.ResponseRoute = ResponseRoute

            logger.info("P0-2 Response Composition & Matching System initialized")
        except ImportError as e:
            logger.warning(f"Failed to initialize P0-2 response system: {e}", exc_info=True)
            self.template_matcher = None
            self.response_composer = None
            self.deviation_tracker = None

    def _load_templates_to_matcher(self) -> None:
        """加载模板库到匹配器"""
        if not hasattr(self, "template_matcher"):
            return
        matcher = self.template_matcher
        if matcher is None:
            return

        try:
            if hasattr(self, "template_library"):
                templates = self.template_library.get_all_templates()
                for template in templates:
                    matcher.add_template(
                        template_id=template.id,
                        content=template.content,
                        patterns=[template.id],
                        keywords=template.keywords,
                        metadata=template.metadata,
                    )
                logger.info(f"Loaded {len(templates)} templates to matcher")
        except Exception as e:
            logger.warning(f"Failed to load templates to matcher: {e}", exc_info=True)

    def _init_memory_coordinator(self) -> None:
        """Init UnifiedMemoryCoordinator (optional LogicUnit + CDM deps)."""
        try:
            from ai.lifecycle.unified_memory_coordinator import UnifiedMemoryCoordinator

            logic_unit = None
            cdm_model = None
            try:
                from ai.memory.lu_logic.logic_unit import LogicUnit

                logic_unit = LogicUnit(max_rules=500)
            except Exception as e:
                logger.warning("Failed to import LogicUnit: %s", e, exc_info=True)
            try:
                # Shared ledger (three-core plan Phase 1 item 3): the
                # coordinator books into the one CDM instance the AL cycle
                # and the prompt read, instead of a private fourth copy.
                from core.cdm_dividend_model import get_cdm_model

                cdm_model = get_cdm_model()
            except Exception as e:
                logger.warning("Failed to import CDMCognitiveDividendModel: %s", e, exc_info=True)
            self.memory_coordinator: Optional[UnifiedMemoryCoordinator] = UnifiedMemoryCoordinator(
                memory_manager=self.memory_manager,
                logic_unit=logic_unit,
                cdm_model=cdm_model,
            )
            logger.info("[C1] UnifiedMemoryCoordinator initialized")
        except Exception as e:
            logger.warning(f"[C1] UnifiedMemoryCoordinator unavailable: {e}", exc_info=True)
            self.memory_coordinator = None

    def _init_memory_enhancement(self) -> None:
        """初始化记忆增强系统（HAM + LU + CDM + 预计算 + 模板库）"""
        if not is_memory_enhanced():
            self.enable_memory_enhancement = False
            return

        try:
            try:
                from core.backbone import get_backbone

                self.memory_manager = get_backbone().memory("ham")
            except Exception as e:
                logger.warning("Backbone memory unified lookup failed: %s", e, exc_info=True)
                self.memory_manager = HAMMemoryManager()
            self.enable_memory_enhancement = True

            self._init_memory_coordinator()

            _mem_cfg = _get_llm_config("memory", {})
            self.precompute_service = PrecomputeService(config=_mem_cfg)

            self.template_library = get_template_library()
            self._load_templates_to_matcher()

            self.task_generator = TaskGenerator(config={"max_tasks": 10})

            logger.info("Memory enhancement system initialized")
        except Exception as e:
            logger.warning(f"Failed to initialize memory enhancement: {e}", exc_info=True)
            self.enable_memory_enhancement = False

    def _get_default_config(self) -> Dict[str, Any]:
        """從分層配置系統讀取 LLM 配置 [Phase 7]"""
        from core.system.config.tiered_loader import get_config

        config = get_config("system/llm")
        if config:
            logger.info(f"LLM 配置已從 TieredConfig 載入 ({len(config)} items)")
            return config

        # Fallback to absolute bare-minimum if even TieredConfig fails
        return {
            "ollama": {
                "provider": "ollama",
                "base_url": get_ollama_base_url(),
                "model_name": DEFAULT_OLLAMA_MODEL,
                "enabled": True,
            },
            "_fallback_chain": ["ollama"],
        }

    def reload_config(self, new_config: Optional[Dict[str, Any]] = None) -> None:
        """
        [Phase 6] 熱加載配置。
        允許在不重啟進程的情況下演化 LLM 後端。
        """
        logger.info("🔄 [LLMService] Reloading configuration...")
        if new_config:
            self.config = new_config
        else:
            self.config = self._get_default_config()

        # 清空舊後端並重新初始化
        self.backends = {}
        self._init_backends()

        # 更新狀態廣播
        from core.system.state_store import state_store

        state_store.update_state(
            "hardware", {"active_llm": getattr(self.active_backend, "model", "unknown")}
        )
        logger.info("✅ [LLMService] Configuration hot-reloaded.")

    def _resolve_backend_provider(self, backend_id: str, config: dict) -> Optional[str]:
        provider = config.get("provider", "").lower()
        if provider in ("llama_cpp", "llamacpp") or backend_id == "llamacpp-local":
            return "llama_cpp"
        if provider == "ollama" or backend_id.startswith("ollama"):
            return "ollama"
        return provider if provider in _BACKEND_FACTORIES else None

    # Backend category -> whether it performs network calls to external vendors.
    # `type: cloud` backends are gated by deployment.mode; `type: local` are not.
    _CLOUD_PROVIDERS = frozenset({"openai", "anthropic", "google", "deepseek"})

    # Which backend categories each deployment mode allows.
    _MODE_ALLOWED_TYPES: Dict[str, frozenset] = {
        "local": frozenset({"local"}),
        "local+llm": frozenset({"local", "cloud"}),
        "llm": frozenset({"cloud"}),
        "auto": frozenset({"local", "cloud"}),
    }

    def _resolve_modes(self) -> Tuple[str, str]:
        """Resolve (deployment_mode, llm_mode) from the config — one place.

        ``deployment.mode`` gates the backend *categories*; ``settings.llm_mode``
        selects the *strategy* (standard vs auto). ``deployment.mode: auto``
        implies the auto strategy as well ("all categories open, engine
        decides"), which is what its documentation says.
        """
        deployment = self._config_section("deployment")
        settings = self._config_section("settings")
        deployment_mode = str(deployment.get("mode") or "local").lower()
        strategy = str(settings.get("llm_mode") or "standard").lower()
        if deployment_mode == "auto":
            strategy = "auto"
        return deployment_mode, strategy

    def _config_section(self, name: str) -> Dict[str, Any]:
        """A config section, tolerating a service built without __init__."""
        config = getattr(self, "config", None) or {}
        section = config.get(name) or {}
        return section if isinstance(section, dict) else {}

    @property
    def deployment_mode(self) -> str:
        """The category gate (``deployment.mode``)."""
        mode = getattr(self, "_deployment_mode", None)
        if mode:
            return str(mode)
        deployment_mode, _strategy = self._resolve_modes()
        return deployment_mode

    @property
    def llm_mode(self) -> str:
        """The selection strategy (``settings.llm_mode``)."""
        mode = getattr(self, "_llm_mode", None)
        if mode:
            return str(mode)
        _deployment_mode, strategy = self._resolve_modes()
        return strategy

    @llm_mode.setter
    def llm_mode(self, value: str) -> None:
        """Allow the REPL / operators to switch the strategy at runtime."""
        self._llm_mode = str(value)

    def _allowed_types(self) -> frozenset:
        """Backends categories permitted by the configured deployment mode."""
        mode = self.deployment_mode
        return self._MODE_ALLOWED_TYPES.get(mode, frozenset({"local"}))

    # Category (local/cloud) of a registered backend type — the same rule the
    # cloud-fusion gate uses, shared so /llm/status cannot drift from it.
    @classmethod
    def backend_category(cls, btype: Any) -> str:
        """Return 'local' or 'cloud' for a backend type."""
        value = str(getattr(btype, "value", btype)).lower()
        return "cloud" if value in cls._CLOUD_PROVIDERS else "local"

    def record_backend_health(self, btype: Any, healthy: bool) -> None:
        """Cache the outcome of a check_health() probe (see _health_cache)."""
        try:
            self._health_cache[btype] = "healthy" if healthy else "unhealthy"
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("Health cache update failed: %s", exc)

    def backend_health(self, btype: Any) -> str:
        """Last known health: healthy/unhealthy, or 'unknown' before any probe."""
        return self._health_cache.get(btype, "unknown")

    def _init_backends(self) -> None:
        """初始化可用的後端（依 deployment.mode 閘控類別）"""
        mode = self.deployment_mode
        allowed = self._allowed_types()
        if mode == "local":
            logger.info(
                "Deployment mode=local: cloud backends will NOT be registered "
                "even if API keys are present — local models only."
            )

        # `per-vendor` selection registers every enabled backend and lets the
        # runtime fall back on failure; `available` only keeps health-passing
        # backends (default). Both honour the deployment.mode category gate.
        for backend_id, backend_config in (self.config.get("backends") or {}).items():
            if not isinstance(backend_config, dict):
                continue
            if not backend_config.get("enabled", False):
                continue

            provider = self._resolve_backend_provider(backend_id, backend_config)
            if provider is None:
                continue

            btype = (
                backend_config.get("type")
                or ("cloud" if provider in self._CLOUD_PROVIDERS else "local")
            ).lower()
            if btype not in allowed:
                logger.info(
                    f"Skipping {btype} backend {backend_id} ({provider}) — "
                    f"deployment.mode={mode} does not allow it"
                )
                continue

            base_url = backend_config.get("base_url", "")
            model_name = backend_config.get("model_name") or backend_config.get("model", "")
            api_key = backend_config.get("api_key", "") or os.environ.get(
                backend_config.get("api_key_env", ""), ""
            )
            factory_name = _BACKEND_FACTORIES[provider]
            getattr(self, factory_name)(backend_id, base_url, model_name, api_key, backend_config)

    def _is_local_model_feasible(self, need_gb: float = 1.0) -> bool:
        """Hardware-driven check for local small models (L2-5, chassis-agnostic).

        Uses actual RAM/VRAM spec, not laptop/desktop label. Same hardware
        (e.g., Arc B570 10GB + 15.5GB) gets same result on desktop or BR1100FKA.
        """
        try:
            from core.backbone.hardware import HardwareProfile

            hw = HardwareProfile.detect()
            adaptive = HardwareProfile.get_adaptive_compute(hw)
            usable = adaptive["usable_ram_gb"]
            # Qwen2-0.5B Q4 ~0.8GB, Phi-3-mini 2.2GB, need +2GB OS reserve already in usable
            feasible = bool(usable >= need_gb)
            if not feasible:
                logger.info(
                    f"本地模型需 {need_gb}GB 可用 RAM，當前 {usable}GB 不足 → 跳過註冊（硬件自適應，{hw['gpu']} tier={HardwareProfile.get_tier(hw)}）"
                )
            return feasible
        except Exception as e:
            logger.debug(f"硬件自適應檢查失敗，允許註冊（fallback）: {e}")
            return True

    def _init_llamacpp(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        self._init_llamacpp_slot(
            LLMBackend.LLAMA_CPP, backend_id, base_url, model_name, api_key, config
        )

    def _init_llamacpp_qwen(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        """Second local model slot (executor: fast small model for chitchat)."""
        self._init_llamacpp_slot(
            LLMBackend.LLAMA_CPP_QWEN, backend_id, base_url, model_name, api_key, config
        )

    def _init_llamacpp_slot(
        self,
        slot: Any,
        backend_id: str,
        base_url: str,
        model_name: str,
        api_key: str,
        config: dict,
    ) -> None:
        # L2-5: Qwen2-0.5B Q4 ~0.8GB, Phi-3-mini 3.8B Q4 ~2.2GB；硬件自適應門檻
        # 模型名含 0.5b/7b 時分別檢查 0.8/4.5 GB，默認 1.0GB
        need = 0.8 if "0.5" in model_name else (4.5 if "7b" in model_name.lower() else 1.0)
        # Allow explicit ANGELA_FORCE_LOCAL=1 to bypass hardware check
        if os.environ.get("ANGELA_FORCE_LOCAL") != "1" and not self._is_local_model_feasible(need):
            logger.info(f"跳過 llama.cpp {model_name}（硬件不足，需 {need}GB）")
            return
        self.backends[slot] = LlamaCppBackend(
            base_url=base_url or LLAMACPP_HOST,
            model=model_name,
            timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
            context_window=config.get(
                "context_window", config.get("context_length", config.get("n_ctx", 4096))
            ),
        )
        logger.info(f"已注冊 llama.cpp 後端: {model_name} (硬件自適應 need={need}GB)")

    def _init_ollama(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        if LLMBackend.OLLAMA not in self.backends:
            # Ollama 本地模型同樣硬件自適應（L2-5）
            need = 0.8 if "0.5" in (model_name or "") else 1.0
            if os.environ.get("ANGELA_FORCE_LOCAL") != "1" and not self._is_local_model_feasible(
                need
            ):
                logger.info(f"跳過 Ollama {model_name}（硬件不足，需 {need}GB）")
                return
            self.backends[LLMBackend.OLLAMA] = OllamaBackend(
                base_url=base_url or get_ollama_base_url(),
                model=model_name or DEFAULT_OLLAMA_MODEL,
                api_key=api_key,
                timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
            )
            logger.info(f"已注冊 Ollama 後端: {model_name} (硬件自適應 need={need}GB)")

    def _init_llamacpp_gemma(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        """Third local slot: role_b's model (Gemma)."""
        self._init_llamacpp_slot(
            LLMBackend.LLAMA_CPP_GEMMA, backend_id, base_url, model_name, api_key, config
        )

    def _init_openai(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        if not api_key:
            return
        self.backends[LLMBackend.OPENAI] = OpenAIAPIBackend(
            api_key=api_key,
            base_url=base_url or OPENAI_API_BASE,
            model=model_name or DEFAULT_OPENAI_MODEL,
            timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
        )
        logger.info(f"已注冊 OpenAI 後端: {model_name}")

    def _init_deepseek(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        """DeepSeek cloud slot — OpenAI-compatible, so it reuses that backend class.

        Without a key the slot is simply absent: the role that names it falls
        back to normal selection (a missing cloud key must not break chat).
        """
        if not api_key:
            logger.info("DeepSeek backend skipped: no DEEPSEEK_API_KEY")
            return
        self.backends[LLMBackend.DEEPSEEK] = OpenAIAPIBackend(
            api_key=api_key,
            base_url=base_url or DEEPSEEK_API_BASE,
            model=model_name or "deepseek-chat",
            timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
        )
        logger.info(f"已注冊 DeepSeek 後端: {model_name or 'deepseek-chat'}")

    def _init_anthropic(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        if not api_key:
            return
        self.backends[LLMBackend.ANTHROPIC] = AnthropicAPIBackend(
            api_key=api_key,
            base_url=base_url or ANTHROPIC_API_BASE,
            model=model_name or DEFAULT_ANTHROPIC_MODEL,
            timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
        )
        logger.info(f"已注冊 Anthropic 後端: {model_name}")

    def _init_google(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        if not api_key:
            return
        self.backends[LLMBackend.GOOGLE] = GoogleAPIBackend(
            api_key=api_key,
            model=model_name or DEFAULT_GOOGLE_MODEL,
            timeout=config.get("timeout", LLM_REQUEST_TIMEOUT),
        )
        logger.info(f"已注冊 Google Gemini 後端: {model_name}")

    def _init_unified(
        self, backend_id: str, base_url: str, model_name: str, api_key: str, config: dict
    ) -> None:
        self.backends[LLMBackend.UNIFIED] = UnifiedBackend(
            model=model_name or "unified-1g",
            checkpoint=config.get("checkpoint", ""),
            timeout=config.get("timeout", 30.0),
        )
        logger.info(f"已注冊 UNIFIED 後端: {model_name or 'unified-1g'}")

    async def initialize(self) -> bool:
        self._init_memory_enhancement()
        self._init_meta_controller()
        if self.llm_mode == "auto" and await self._try_auto_mode():
            return True
        return await self._initialize_standard_mode()

    async def _try_auto_mode(self) -> bool:
        try:
            from ai.response.neuro_auto_selector import NeuroAutoSelector

            # NeuroAutoSelector expects a flat config with `time_budget_table`
            # at the top and sub-keys under `auto_mode`. Adapt from the nested
            # unified settings.auto_mode section.
            am = (self.config.get("settings") or {}).get("auto_mode", {})
            auto_cfg = dict(am)
            auto_cfg["time_budget_table"] = am.get("time_budget_table", {})
            self.auto_selector = NeuroAutoSelector(
                config=auto_cfg, meta_controller=self.meta_controller
            )
            selector = self.auto_selector
            if selector is None:
                return
            result = await selector.decide(context={})

            if result.backend.value != "neuroblender":
                backend_map = {
                    "ollama": LLMBackend.OLLAMA,
                    "llamacpp": LLMBackend.LLAMA_CPP,
                    "openai": LLMBackend.OPENAI,
                    "anthropic": LLMBackend.ANTHROPIC,
                    "google": LLMBackend.GOOGLE,
                }
                mapped = backend_map.get(result.backend.value)
                if mapped and mapped in self.backends:
                    self.active_backend = self.backends[mapped]
                    self.active_backend_type = mapped
                    self.is_available = True
                    logger.info(
                        f"[auto] 初始化完成，使用 {result.backend.value}/{result.model} "
                        f"(hw={result.hw_score:.0f}, budget={result.time_budget_ms}ms)"
                    )
                    return True

            logger.warning("[auto] NeuroAutoSelector 未能選擇可用後端，使用標準初始化")
        except Exception as e:
            logger.warning(
                f"[auto] NeuroAutoSelector 初始化失敗: {e}，使用標準初始化", exc_info=True
            )
        return False

    async def _initialize_standard_mode(self) -> bool:
        available = []
        # deployment.selection: `available` (default) only keeps health-passing
        # backends so the runtime fallback chain never tries an unhealthy one;
        # `per-vendor` keeps every enabled backend and falls back at runtime.
        deployment = self.config.get("deployment") or {}
        selection = (deployment.get("selection") or "available").lower()
        for backend_type, backend in self.backends.items():
            healthy = await self._submit_waiting(
                backend.check_health(),
                timeout=timeout_value("llm.health_check", 5.0),
                label=f"health:{backend_type.value}",
            )
            self.record_backend_health(backend_type, healthy)
            if healthy:
                available.append(backend_type)
                logger.info(f"✓ {backend_type.value} 後端可用")
            elif selection == "available":
                logger.info(f"✗ {backend_type.value} 後端健康檢查失敗，從可用清單移除")
                await backend.close()
                # Keep the instance for late revival (sessions re-open lazily).
                self._pruned_backends[backend_type] = backend
        if selection == "available":
            self.backends = {bt: b for bt, b in self.backends.items() if bt in available}

        if not available:
            logger.warning("沒有可用的 LLM 後端，將使用備份回應機制")
            self.enable_memory_enhancement = (self.config.get("settings") or {}).get(
                "enable_memory_enhancement", True
            )
            self.is_available = False
            return False

        self._pick_best_backend(available)
        await self._init_model_bus()

        self.is_available = True
        backend_name = self.active_backend_type.value if self.active_backend_type else "none"
        logger.info(f"Angela LLM 服務初始化完成，使用 {backend_name} 後端")
        logger.info(f"可用後端: {[b.value for b in available]}")
        return True

    # Min seconds between late-revival probes (bounds request-path cost).
    _REVIVE_INTERVAL_S = 60.0

    async def _maybe_revive_backends(self) -> bool:
        """Re-probe startup-pruned backends; re-add any that became healthy.

        Called at the top of the LLM generation path so an LLM server started
        after Angela (e.g. llama.cpp / ollama) is picked up without restart.
        Throttled to one probe round per _REVIVE_INTERVAL_S; concurrent
        health checks so the added latency stays near a single timeout.
        Returns True if at least one backend was revived.
        """
        if not self._pruned_backends:
            return False
        now = time.time()
        if now - self._last_revive_check < self._REVIVE_INTERVAL_S:
            return False
        self._last_revive_check = now

        async def _probe(item) -> Optional[Any]:
            btype, backend = item
            try:
                healthy = await self._submit_waiting(
                    backend.check_health(),
                    timeout=timeout_value("llm.health_check", 5.0),
                    label=f"revive:{btype.value if hasattr(btype, 'value') else btype}",
                )
            except Exception as exc:
                logger.debug("Backend revive probe failed: %s", exc)
                self.record_backend_health(btype, False)
                return None
            self.record_backend_health(btype, healthy)
            return btype if healthy else None

        results = await asyncio.gather(
            *(_probe(item) for item in list(self._pruned_backends.items()))
        )
        revived = [btype for btype in results if btype is not None]
        for btype in revived:
            self.backends[btype] = self._pruned_backends.pop(btype)
            logger.info(f"✓ {btype.value} 後端晚啟動復活，已加回可用清單")
        if revived:
            self._pick_best_backend(list(self.backends.keys()))
            self.is_available = True
            try:
                await self._init_model_bus()
            except Exception as exc:
                logger.debug("Model bus re-init after revive skipped: %s", exc)
            return True
        return False

    async def _demote_unhealthy_active(self, context: Dict[str, Any]) -> bool:
        """Health-probe the just-failed backend; demote it if down.

        Returns True when a demotion happened (active backend switched or
        cleared). The demoted instance is kept in _pruned_backends so the
        throttled revive path re-adds it without a restart.
        """
        used_type = context.get("_used_backend_type") or getattr(self, "active_backend_type", None)
        if used_type is None:
            return False
        backend = (getattr(self, "backends", None) or {}).get(used_type)
        if backend is None:
            return False
        try:
            healthy = await self._submit_waiting(
                backend.check_health(),
                timeout=timeout_value("llm.health_check", 5.0),
                label=f"demote:{getattr(used_type, 'value', used_type)}",
            )
        except Exception:
            healthy = False
        self.record_backend_health(used_type, healthy)
        if healthy:
            return False
        self._pruned_backends[used_type] = self.backends.pop(used_type, None) or backend
        try:
            if getattr(used_type, "value", "") == "llamacpp-qwen":
                self._qwen_healthy = False
                self._qwen_last_check = time.time()
        except Exception as e:
            logger.debug(f"qwen health flag update failed for {used_type}: {e}")
        remaining = list(self.backends.keys())
        if remaining:
            self._pick_best_backend(remaining)
        else:
            self.active_backend = None
            self.active_backend_type = None
            self.is_available = False
        logger.warning(
            "Backend %s unhealthy after failure; demoted (%d remain)",
            getattr(used_type, "value", used_type),
            len(remaining),
        )
        return True

    @staticmethod
    def _backend_provider_map():
        """provider string for each LLMBackend enum member."""
        return {
            getattr(LLMBackend, k.upper()): v.split("_", 1)[1]
            for k, v in _BACKEND_FACTORIES.items()
            if v.startswith("_init_")
        }

    def _learned_priority_penalty(self, provider: str, angela_cfg) -> int:
        """Learned route stats: <60% success -> +20 penalty; >80% -> -5 boost."""
        if angela_cfg is None or not provider:
            return 0
        perf = angela_cfg.get_route_performance(provider)
        total = perf.get("success_count", 0) + perf.get("fail_count", 0)
        if total < 5:
            return 0
        rate = perf.get("success_rate", 0.5)
        if rate < 0.6:
            logger.info(
                f"[learned] {provider} success_rate={rate:.0%} ({total} samples) -> penalty +20"
            )
            return 20
        if rate > 0.8:
            logger.info(
                f"[learned] {provider} success_rate={rate:.0%} ({total} samples) -> boost -5"
            )
            return -5
        return 0

    def _rank_backend(self, btype: "LLMBackend", provider_for, angela_cfg) -> float:
        from core.system.config.network_defaults import BACKEND_PRIORITY

        provider = provider_for.get(btype)
        if provider is None:
            return 99.0
        # Base priority from config
        base = 99
        for bid, bcfg in (self.config.get("backends") or {}).items():
            if isinstance(bcfg, dict) and (bcfg.get("provider") or "") == provider:
                base = int(bcfg.get("priority", BACKEND_PRIORITY.get(provider, 99)))
                break
        if base == 99:
            base = BACKEND_PRIORITY.get(provider, 99)
        # Learn penalty: providers with <60% success rate over >=5 attempts
        # get +20 priority (pushed back). Providers with >80% get -5 (boost).
        penalty = self._learned_priority_penalty(provider, angela_cfg)
        if penalty > 0:
            base += penalty
        elif penalty < 0:
            base = max(0, base + penalty)
        return base

    def _apply_preferred_backend(self, ranked):
        """User-persisted preference (Desktop Settings → llm.user.yaml
        settings.preferred_backend) wins when it names an available backend.
        """
        preferred = (
            str((self.config.get("settings") or {}).get("preferred_backend", "")).strip().lower()
        )
        if not preferred:
            return ranked
        matched = next(
            (
                bt
                for bt in ranked
                if preferred in str(getattr(bt, "value", bt)).lower()
                or preferred in str(getattr(bt, "name", "")).lower()
            ),
            None,
        )
        if matched is not None:
            logger.info(f"[preferred] honoring settings.preferred_backend={preferred!r}")
            return [matched] + [bt for bt in ranked if bt is not matched]
        logger.warning(
            f"[preferred] settings.preferred_backend={preferred!r} not in available "
            f"{[getattr(bt, 'value', bt) for bt in ranked]}; falling back to ranking"
        )
        return ranked

    def _pick_best_backend(self, available):
        # Priority is driven by each backend's `priority` in config
        # (backends.*.priority), falling back to network_defaults.BACKEND_PRIORITY
        # keyed by provider name. Lower number = higher priority.
        # Additionally, learned route stats penalise providers with low success
        # rates — the broken feedback loop is now closed.
        provider_for = self._backend_provider_map()

        # Read learned route performance to penalise unreliable providers.
        try:
            from core.config_loader import get_angela_config

            _angela_cfg = get_angela_config()
        except Exception:
            _angela_cfg = None

        ranked = sorted(available, key=lambda bt: self._rank_backend(bt, provider_for, _angela_cfg))
        ranked = self._apply_preferred_backend(ranked)
        if ranked:
            self.active_backend = self.backends[ranked[0]]
            self.active_backend_type = ranked[0]

    def _resolve_query_type_for_bus(self, query: str) -> str:
        """Resolve a query type through the shared ContextScheduler owner.

        ModelBus must never build its own QueryClassifier; the scheduler plan is
        the single ingest-time classification used across the whole chat path.
        """
        return str(self._get_preprocessing_plan(query, {}).query_type)

    async def _init_model_bus(self):
        try:
            self.model_bus = ModelBus(
                meta_controller=self.meta_controller,
                query_type_resolver=self._resolve_query_type_for_bus,
            )
            self.query_classifier = QueryClassifier()

            # Legacy ED3N/GARDEN bus registration removed — those backends
            # are no longer registered (see PROJECT_CLEANUP_PLAN §B). Only
            # register what actually exists.

            if (
                self.active_backend
                and getattr(self.active_backend_type, "value", None) in self._CLOUD_PROVIDERS
            ):
                self.model_bus.register_cloud(self.active_backend)

            self._register_model_bus_handlers()
            logger.info("Model Bus initialized with %d models", len(self.model_bus._registry))
        except Exception as e:
            logger.warning(f"Model Bus initialization skipped: {e}")

    def _register_model_bus_handlers(self):
        try:
            from services.handlers.civil_model_handler import CivilModelHandler
            from services.handlers.code_execution_handler import CodeExecutionHandler
            from services.handlers.file_operation_handler import FileOperationHandler
            from services.handlers.image_generation_handler import ImageGenerationHandler
            from services.handlers.learning_handler import LearningHandler
            from services.handlers.system_command_handler import SystemCommandHandler
            from services.handlers.task_manager_handler import TaskManagerHandler
            from services.handlers.vision_handler import VisionHandler
            from services.handlers.web_search_handler import WebSearchHandler
            from services.handlers.workspace_mount_handler import WorkspaceMountHandler
        except Exception as e:
            logger.warning(f"Model Bus handler imports failed: {e}")
            return

        bus = self.model_bus
        if bus is None:
            return

        civil_intents = [
            "beam",
            "bridge",
            "column",
            "slab",
            "concrete",
            "CAD",
            "STEP",
            "STL",
            "DXF",
            "box",
            "tbeam",
            "steel",
            "truss",
            "prestress",
            "梁",
            "柱",
            "板",
            "橋",
            "箱",
            "鋼",
            "桁架",
            "預力",
            "预力",
            "護欄",
            "支座",
            "混凝土",
            "建模",
            "出圖",
            "計算",
        ]
        registrations = [
            ("file_ops", FileOperationHandler, ["file"]),
            ("web_search", WebSearchHandler, ["search"]),
            ("code_exec", CodeExecutionHandler, ["code", "execute"]),
            ("system_cmd", SystemCommandHandler, ["system"]),
            ("task_mgr", TaskManagerHandler, ["task"]),
            ("vision", VisionHandler, ["vision"]),
            ("image_generate", ImageGenerationHandler, ["image_generation"]),
            ("learning", LearningHandler, ["learn", "remember"]),
            ("workspace", WorkspaceMountHandler, ["mount", "workspace"]),
            ("civil", CivilModelHandler, civil_intents),
        ]
        # Per-handler isolation: one failing constructor/registration must not
        # prevent the remaining handlers from registering (previously a single
        # try wrapped all 10 — a mid-list failure silently unregistered the rest).
        registered = []
        for name, handler_cls, intents in registrations:
            try:
                bus.register_handler(name, handler_cls(), intents)
                registered.append(name)
            except Exception as e:
                logger.warning(f"Model Bus handler '{name}' registration failed: {e}")
        logger.info("Model Bus handlers registered: %s", ", ".join(registered))

    def _init_meta_controller(self):
        try:
            # Prefer the shared singleton from meta_routes (if available) so the
            # REST API /meta/confidence/summary and the router share the same
            # calibration history.  Fall back to creating a fresh instance.
            try:
                from api.routes.meta_routes import _get_controller

                shared = _get_controller()
                if shared is not None:
                    self.meta_controller = shared
                    return
            except Exception:
                # Split-brain risk: REST /meta/confidence/summary reads the
                # shared singleton, so a silently-created local controller
                # would diverge from it with no observable signal.
                logger.warning(
                    "Shared MetaController unavailable; router uses its own instance",
                    exc_info=True,
                )
            from ai.meta.meta_controller import MetaController

            self.meta_controller = MetaController()
        except Exception as e:
            logger.warning(f"MetaController not available: {e}")
            self.meta_controller = None

    async def shutdown(self) -> None:
        """Close all backend HTTP sessions during app shutdown."""
        for backend_type, backend in self.backends.items():
            try:
                if hasattr(backend, "close"):
                    await backend.close()
            except Exception as e:
                logger.debug(f"Backend {backend_type.value} close error: {e}")
        self.backends.clear()

    def _get_biological_state(self) -> str:
        """Wrapper — delegates to standalone function for A3 split compatibility"""
        return get_biological_state()

    def _get_formula_summaries(self) -> str:
        """Wrapper — delegates to standalone function for A3 split compatibility"""
        return get_formula_summaries()

    def _construct_angela_prompt(
        self, user_message: str, context: Dict[str, Any]
    ) -> List[Dict[str, str]]:
        """Wrapper — delegates to standalone function for A3 split compatibility.

        把當前模型的 context_window 注入 context（鍵 _model_context_window），
        供提示總量守門按模型動態計算預算——2048 窗的小模型自動收緊。
        """
        nv = None
        if self.__class__._neuro_vocab_instance is not None:
            nv = self.__class__._neuro_vocab_instance[0]
        if "_model_context_window" not in context:
            backend = self.active_backend
            backend_window = getattr(backend, "context_window", None)
            if not (
                isinstance(backend_window, (int, float))
                and not isinstance(backend_window, bool)
                and backend_window > 0
            ):
                model_name = str(getattr(backend, "model_name", "") or "")
                if not model_name:
                    model_name = str(
                        (self.config.get("active_model") or self.config.get("model") or "")
                    )
                from services.llm.prompt_builder import resolve_model_window

                backend_window = resolve_model_window(model_name)
            context["_model_context_window"] = int(backend_window)
        return construct_angela_prompt(user_message, context, neuro_vocabulary=nv)

    async def _legacy_decision_waterfall(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """===== Legacy 決策瀑布（ANGELA_ROUTING_ENGINE=0 時使用）=====.

        Returns the first non-None route result, else None (caller falls
        through to the main LLM step).
        """
        template_result = await self._try_template_match(user_message, context, start_time)
        if template_result is not None:
            return template_result

        # Deterministic math: prefer Pipeline's pre-verified result;
        # fall back to MathVerifier when Pipeline context is unavailable
        # (e.g. direct Router calls without Pipeline).
        pipeline_math_result = await self._pipeline_math_response(user_message, context, start_time)
        if pipeline_math_result is not None:
            return pipeline_math_result

        math_backup_result = await self._math_backup_response(user_message, context, start_time)
        if math_backup_result is not None:
            return math_backup_result

        clock_result = await self._clock_response(user_message, context, start_time)
        if clock_result is not None:
            return clock_result

        rule_result = await self._solution_rules_response(user_message, context, start_time)
        if rule_result is not None:
            return rule_result

        ensemble_result = await self._try_ensemble(user_message, context)
        if ensemble_result is not None:
            return ensemble_result

        memory_result = await self._try_memory_retrieval(user_message, context, start_time)
        if memory_result is not None:
            return memory_result

        knowledge_result = await self._try_knowledge(user_message, context, start_time)
        if knowledge_result is not None:
            return knowledge_result

        # NeuralBridge: when the switch is ON, bypass the LLM text-based
        # transfer and route through the direct neural connection (StateMatrix
        # → GARDEN SNN → StateMatrix). Falls back to the normal LLM path if the
        # neural route produces no usable response.
        neural_result = await self._try_neural_bridge(user_message, context)
        if neural_result is not None:
            return neural_result

        return None

    async def generate_response_full(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> LLMResponse:
        context = context or {}
        start_time = time.time()

        self.stats["total_requests"] += 1

        # Empty/whitespace-only input: return honest response, not NeuroBlender garbage
        if not user_message or not user_message.strip():
            return LLMResponse(
                text="嗯？你好像沒有說話呢，有什麼想跟我聊的嗎？",
                backend="local-fallback",
                model="empty-input",
                confidence=0.5,
                metadata={"fallback": True, "tier": "empty-input"},
            )

        from ai.core.query_classifier import (
            ROUTE_CAPABILITY_CATALOG,
            ROUTE_LLM_FIRST,
        )

        preprocessing_plan = self._get_preprocessing_plan(user_message, context)
        if preprocessing_plan.route_hint == ROUTE_CAPABILITY_CATALOG:
            return self._capability_response(user_message)
        if preprocessing_plan.route_hint == ROUTE_LLM_FIRST:
            # Identity questions must be answered in Angela's own voice, so the
            # dictionary/template/knowledge layers are skipped. The ModelBus
            # pre-match is NOT skipped: it owns the personality/reflex drafts,
            # the high-confidence direct hit, and the medium-confidence
            # draft_response that feeds the LLM refinement pipeline
            # (see _try_model_bus_match). Skipping it silently disabled
            # refinement for every "你是誰"-class input.
            if getattr(self, "model_bus", None):
                bus_result = await self._try_model_bus_match(user_message, context)
                if bus_result is not None:
                    return bus_result
            return await self._route_step_main_llm(user_message, context, start_time)

        if context.get("force_llm") is True:
            return await self._route_step_main_llm(user_message, context, start_time)

        if self._use_routing_engine:
            # 路由清單驅動：連接器依 manifest 順序接通資訊流
            context["_route_start_time"] = start_time
            order = self._routing_engine.plan_for(user_message, context)
            if order:
                self._routing_manifest.reorder(order)
            return await self._routing_engine.run(
                self._routing_manifest.plan, user_message, context
            )

        waterfall = await self._legacy_decision_waterfall(user_message, context, start_time)
        if waterfall is not None:
            return waterfall

        return await self._route_step_main_llm(user_message, context, start_time)

    def _classify_question_like(self, user_message: str) -> bool:
        """Honest gate: use QueryClassifier generically (covers CJK/多語言),
        not a hard-coded English regex. Falls back to regex only if classifier
        unavailable. This avoids the "hard-code short board" where new
        languages or phrasings route incorrectly.
        """
        is_question_like = False
        try:
            from ai.core.query_classifier import QueryClassifier, QueryType

            _qc = QueryClassifier()
            _qr = _qc.classify(user_message)
            # Knowledge/creative/opinion/search are question-like; greeting/reflex are not
            is_question_like = (
                _qr.primary_type not in (QueryType.UNKNOWN, QueryType.GREETING, QueryType.REFLEX)
                and _qr.confidence > 0.35
            )
        except Exception as exc:
            logger.debug("QueryClassifier failed, falling back to regex: %s", exc)
        if not is_question_like:
            try:
                import re as _re_q

                # Chinese question words can appear at the START or END of a
                # sentence (e.g. "天氣如何" / "如何是好" / "你是誰"), so they
                # must match ANYWHERE — anchoring them to ^ breaks detection.
                # Include BOTH Simplified and Traditional forms.
                is_question_like = bool(
                    _re_q.search(
                        r"[?？]\s*$"
                        r"|^\s*(what|who|when|where|why|how|which|tell me|explain|please explain)\b"
                        r"|(?:什么|什麼|哪些|如何|為何|为何|为什么|為什麼|哪里|哪裏|哪裡|是不是|能否|是否|多少|誰|谁|怎麼|怎么|幾|几)",
                        user_message.strip(),
                        _re_q.IGNORECASE,
                    )
                )
            except Exception:
                is_question_like = False
        return is_question_like

    async def _honest_fusion_attempt(
        self, bt, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """One healthy-backend fusion attempt (Angela prompt carried)."""
        _, fparams = await self._prepare_generation_context(user_message, context)
        msgs = self._construct_angela_prompt(user_message, context)
        resp = await self._submit_backend_call(
            self.backends[bt],
            prompt=msgs[-1]["content"],
            messages=msgs,
            temperature=fparams.temperature,
            max_tokens=fparams.max_tokens,
            timeout=fparams.timeout,
            label=f"fusion:{bt.value}",
            context=context,
        )
        if resp and resp.text and resp.text.strip():
            resp.metadata = resp.metadata or {}
            resp.metadata["fusion"] = "unified+llm"
            logger.info(f"[fusion] open-domain → {bt.value}")
            return resp
        return None

    async def _honest_gate_fusion(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """unified+LLM fusion: cloud available → let it answer open-domain.
        Deterministic shapes (math/logic) NEVER fuse — unified owns them.
        """
        import re as _re2

        if self.active_backend_type != LLMBackend.UNIFIED:
            return None
        if _re2.search(r"\d\s*[+\-*/^%]", user_message):
            return None
        mode = self.deployment_mode
        others = [bt for bt in self.backends if bt != LLMBackend.UNIFIED]
        if mode not in ("local+llm", "llm", "auto") or not others:
            return None

        def _key(x):
            return int(
                (self.config.get("backends") or {})
                .get(
                    next(
                        (
                            bid
                            for bid, c in (self.config.get("backends") or {}).items()
                            if str(c.get("provider")) == x.value
                        ),
                        {},
                    ),
                    {},
                )
                .get("priority", 99)
            )

        for bt in sorted(others, key=_key):
            try:
                healthy = await self._submit_waiting(
                    self.backends[bt].check_health(),
                    timeout=timeout_value("llm.health_check", 5.0),
                    label=f"health:{bt.value}",
                )
            except Exception as exc:
                # 抛错（崩溃/超时）≠ 不健康：静默会把后端真故障伪装成
                # 正常判否，故障排查全靠猜
                logger.warning("check_health crashed for %s: %s", bt.value, exc, exc_info=True)
                healthy = False
            if healthy:
                resp = await self._honest_fusion_attempt(bt, user_message, context)
                if resp is not None:
                    return resp
            break  # only try the best-ranked one
        return None

    async def _finalize_llm_response(
        self, response: LLMResponse, user_message: str, context: Dict[str, Any], start_time: float
    ) -> LLMResponse:
        """Stats + deviation tracking + template store + learning + events."""
        response_time = (time.time() - start_time) * 1000
        self._update_stats(response_time)

        if hasattr(self, "deviation_tracker"):
            tracker = getattr(self, "deviation_tracker", None)
            if tracker is not None:
                tracker.record(
                    user_input=user_message,
                    match_score=0.0,
                    route=self.ResponseRoute.LLM_FULL,
                    response_text=response.text,
                    tokens_used=response.tokens_used or 600,
                    response_time_ms=response_time,
                    composition_time_ms=0.0,
                    match_time_ms=0.0,
                )

        self._maybe_distill_solution_rule(user_message, response)

        if self.enable_memory_enhancement and not response.error:
            await self._store_response_as_template(user_message, response, context)
            self._schedule_precompute_tasks(user_message, context)

        logger.info(f"Angela 回應生成完成 (LLM_FULL) ({response_time:.0f}ms)")
        self._record_route_learning(context, "success", response_time)
        if self.meta_controller is not None:
            self.meta_controller.record_confidence(
                "llm:full", response.confidence if hasattr(response, "confidence") else 0.0
            )
        state_store.emit_event(
            "routing.response_generated",
            {
                "method": "llm_full",
                "response_time_ms": response_time,
                "confidence": response.confidence if hasattr(response, "confidence") else 0.0,
                "response_text_length": len(response.text) if hasattr(response, "text") else 0,
            },
        )
        return response

    async def _bus_or_fallback(self, user_message: str, context: Dict[str, Any]) -> LLMResponse:
        """ModelBus pre-match when available, else the canned fallback."""
        bus_result = await self._try_model_bus(user_message, context)
        if bus_result is not None:
            return bus_result
        return await self._fallback_response(user_message, context)

    async def _route_step_main_llm(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> LLMResponse:
        """主 LLM 生成路徑（Honest gate → fusion → LLM → fallback）。

        從 generate_response_full 抽出；legacy 瀑布與路由引擎連接器共用。
        永不回傳 None：內部失敗時自行落 fallback／ModelBus。
        """
        # Honest gate: QueryClassifier generically, regex fallback
        _is_question_like = self._classify_question_like(user_message)
        if _is_question_like:
            # unified+LLM fusion: cloud available → let it answer open-domain.
            # Deterministic shapes (math/logic) NEVER fuse — unified owns them.
            fusion = await self._honest_gate_fusion(user_message, context)
            if fusion is not None:
                # Fusion is the live open-domain path (bypasses finalize);
                # same verifier-backed admission as the LLM_FULL path.
                self._maybe_distill_solution_rule(user_message, fusion)
                return fusion
            # Semantic QA can answer factual open-domain even without LLM;
            # don't honest-fallback if it has a hit (e.g. capital of Japan -> Tokyo).
            # When semantic QA has no answer, fall through to the LLM/
            # fallback path instead of returning early — this allows the
            # ModelBus draft (if any) to be refined by the LLM backend.

        if not self.is_available or self.active_backend is None:
            return await self._bus_or_fallback(user_message, context)

        try:
            response = await self._generate_with_llm(user_message, context)
            return await self._finalize_llm_response(response, user_message, context, start_time)
        except Exception as e:
            logger.error(f"生成回應時出錯: {e}", exc_info=True)
            return await self._bus_or_fallback(user_message, context)

    # ------------------------------------------------------------------
    # 路由清單：連接器（manifest 每一列對應一個連接器）
    # ------------------------------------------------------------------

    def _register_route_connectors(self) -> None:
        """把決策步驟註冊為路由引擎連接器；新增路徑＝註冊＋manifest 加一列。"""
        register = self._routing_engine.register
        register("pipeline_math", self._connector_pipeline_math)
        register("math_backup", self._connector_math_backup)
        register("clock", self._connector_clock)
        register("solution_rules", self._connector_solution_rules)
        register("template_match", self._connector_template_match)
        register("ensemble", self._connector_ensemble)
        register("memory_retrieval", self._connector_memory_retrieval)
        register("knowledge", self._connector_knowledge)
        register("neural_bridge", self._connector_neural_bridge)
        register("main_llm", self._connector_main_llm)
        register("fallback", self._connector_fallback)

    @staticmethod
    def _route_start(context: Dict[str, Any]) -> float:
        try:
            return float(context.get("_route_start_time", time.time()))
        except (TypeError, ValueError):
            return time.time()

    async def _connector_pipeline_math(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._pipeline_math_response(user_message, context, self._route_start(context))

    async def _connector_math_backup(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._math_backup_response(user_message, context, self._route_start(context))

    async def _connector_clock(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._clock_response(user_message, context, self._route_start(context))

    async def _connector_template_match(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._try_template_match(user_message, context, self._route_start(context))

    async def _connector_ensemble(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._try_ensemble(user_message, context)

    async def _connector_memory_retrieval(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._try_memory_retrieval(user_message, context, self._route_start(context))

    async def _connector_knowledge(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._try_knowledge(user_message, context, self._route_start(context))

    async def _connector_neural_bridge(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._try_neural_bridge(user_message, context)

    async def _connector_main_llm(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._route_step_main_llm(user_message, context, self._route_start(context))

    async def _connector_fallback(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._fallback_response(user_message, context)

    async def _pipeline_math_response(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """Pipeline 預驗證的確定性數學結果（context["_math_result"]）。"""
        math_result = context.get("_math_result")
        if math_result and isinstance(math_result, dict) and math_result.get("response_text"):
            response_time = (time.time() - start_time) * 1000
            self._update_stats(response_time)
            self.stats["memory_hits"] += 1
            logger.info(f"Pipeline math result used: {response_time:.0f}ms")
            return LLMResponse(
                text=math_result["response_text"],
                backend="deterministic-math",
                model="pipeline-math",
                tokens_used=0,
                response_time_ms=response_time,
                confidence=0.95,
                metadata={"math": True, "source": "pipeline"},
            )
        return None

    async def _math_backup_response(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """無 Pipeline 上下文時，直接以 MathVerifier 驗證的確定性數學備援。"""
        import re as _re_math

        if _re_math.search(
            r"\d\s*[+\-*/^%()\s]+\d"
            r"|\d+\s*(?:乘以|乘上|除以|加上|減去|减去|加|減|减|乘|除)\s*\d+",
            user_message,
        ):
            try:
                from services.math_verifier import MathVerifier

                mv = MathVerifier()
                vr = mv.verify(user_message)
                if vr.is_correct:
                    response_time = (time.time() - start_time) * 1000
                    self._update_stats(response_time)
                    self.stats["memory_hits"] += 1
                    return LLMResponse(
                        text=vr.explanation,
                        backend="deterministic-math",
                        model="math-verifier",
                        tokens_used=0,
                        response_time_ms=response_time,
                        confidence=0.95,
                        metadata={"math": True, "source": "backup"},
                    )
            except Exception as exc:
                logger.warning(f"MathVerifier backup failed: {exc}", exc_info=True)
        return None

    async def _clock_response(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """確定性時鐘備援：時間問題直接報時，不經模糊 composer（後者曾吐英文碎片）。"""
        from datetime import datetime

        text = user_message.strip()
        kind = clock_query_kind(text)
        if kind is None:
            return None
        wants_time = kind in ("time", "both")
        wants_date = kind in ("date", "both")
        try:
            now = datetime.now()
            weekday = "一二三四五六日"[now.weekday()]
            parts = []
            if wants_date:
                parts.append(f"今天是{now.month}月{now.day}日星期{weekday}")
            if wants_time:
                parts.append(f"現在{now.hour}點{now.minute:02d}分")
            response_time = (time.time() - start_time) * 1000
            self._update_stats(response_time)
            return LLMResponse(
                text="，".join(parts),
                backend="deterministic-clock",
                model="system-clock",
                tokens_used=0,
                response_time_ms=response_time,
                confidence=0.99,
                metadata={"clock": True},
            )
        except Exception as exc:
            logger.debug(f"Clock response failed: {exc}")
            return None

    async def _try_knowledge(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """Answer factual questions from the curated deterministic knowledge store.

        Architecture rule: factual knowledge lives in the deterministic knowledge
        layer (knowledge_base.route_knowledge), NOT in the neural SNN backends
        (ED3N/GARDEN are associations/reflex only). Routing factual queries to the
        SNN/LLM generation path wastes seconds and returns low-quality output, so we
        resolve them here first and short-circuit before any expensive generation.

        NOTE: chat_service.py queries the full KnowledgePipeline (10 sources)
        BEFORE calling this LLM service. This method only handles the case where
        the LLM router is called directly (e.g. via desktop API). The bare
        route_knowledge() is the lightweight fallback for that path.
        """
        try:
            from ai.knowledge_base import format_knowledge_answer, route_knowledge

            # A claim question ("X 這句話對嗎？") is not a fact lookup: the
            # knowledge store would answer "答案是 100" and hide the
            # condition and the exception — a *false* answer. The claim
            # route (ai/reasoning/claims.py) answers it properly, or the
            # honest refusal does.
            try:
                from ai.reasoning.claims import is_claim_question

                if is_claim_question(user_message):
                    return None
            except Exception:
                logger.debug("ignored Exception (best-effort path)", exc_info=True)

            # A causal question is not an attribute lookup. The curated store
            # can only return the attribute ("為什麼天空是藍的？" → "blue"), a
            # confident non-answer that *looks* like an explanation. With a
            # generator registered, let it explain; the native path keeps the
            # curated value because it has nothing better offline (the
            # offline-speak contract pins that behaviour).
            if self._llm_backend_available() and _CAUSAL_QUESTION_RE.search(user_message):
                logger.debug("Causal question: deferring the attribute answer to the generator")
                return None

            answer = route_knowledge(user_message)
            if answer:
                response_time = (time.time() - start_time) * 1000
                self._update_stats(response_time)
                self.stats["memory_hits"] += 1
                logger.info(f"Knowledge hit: {response_time:.0f}ms")

                return LLMResponse(
                    text=format_knowledge_answer(str(answer), user_message),
                    backend="knowledge",
                    model="knowledge_base",
                    tokens_used=0,
                    response_time_ms=response_time,
                    confidence=0.95,
                    metadata={"knowledge": True, "route": "knowledge"},
                )
        except Exception as e:
            logger.warning(f"Knowledge lookup failed: {e}", exc_info=True)
        return None

    async def _try_ensemble(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        if not (context and context.get("use_ensemble")):
            return None
        try:
            from ai.ensemble import ModelEnsemble, get_default_weights

            ensemble = ModelEnsemble(self)
            weights = context.get("ensemble_weights", get_default_weights())
            ensemble.configure_ensemble(weights)
            result = await ensemble.ensemble_generate(
                user_message,
                fusion_strategy=context.get("fusion_strategy", "best_single"),
            )

            if self.meta_controller is not None:
                self.meta_controller.record_confidence("llm:ensemble", result.confidence)
            return LLMResponse(
                text=result.content,
                model="ensemble",
                response_time_ms=result.latency * 1000,
                tokens_used=result.token_usage.get("total_tokens", 0),
                metadata={"ensemble_votes": result.model_votes, "confidence": result.confidence},
            )
        except Exception as e:
            logger.warning(f"Ensemble generation failed, falling back to single model: {e}")
            return None

    def _resolve_semantic_qa(self):
        """Locate an existing semantic_qa (never construct UnifiedEngine —
        torch initialization hangs or OOMs.  If the existing engine's
        semantic_qa is unavailable, skip the gate).
        """
        _qa = getattr(self, "semantic_qa", None)
        if _qa is not None:
            return _qa
        try:
            ub = self.backends.get(LLMBackend.UNIFIED)
            if ub is not None and hasattr(ub, "_engine") and ub._engine is not None:
                return getattr(ub._engine, "semantic_qa", None)
            return None
        except Exception:
            return None

    def _semantic_qa_gate(self, user_message: str) -> bool:
        """True when high-confidence semantic QA should win over memory TF-IDF."""
        try:
            _qa = self._resolve_semantic_qa()
            if _qa is not None:
                try:
                    hit = _qa.answer(user_message.strip().rstrip("?？ "))
                    if hit is not None and hit[1] >= 0.80:
                        # High-confidence semantic QA -> skip memory, let unified handle
                        return True
                except Exception as exc:
                    logger.warning("Semantic QA gate failed: %s", exc, exc_info=True)
        except Exception as exc:
            logger.debug("Semantic QA gate unavailable: %s", exc)
        return False

    async def _try_memory_retrieval(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        if not self.enable_memory_enhancement:
            return None
        # General gate: if Unified's semantic QA can answer with high
        # confidence, let it win over memory's TF-IDF (which is coarse and
        # mis-matches "capital of Japan" -> France). No keyword hard-code.
        if self._semantic_qa_gate(user_message):
            return None
        try:
            memory_response = await self.memory_integration.try_memory_retrieval(
                user_message, context
            )
            if memory_response:
                self.stats["memory_hits"] += 1
                response_time = (time.time() - start_time) * 1000
                self._update_stats(response_time)
                logger.info(f"Memory hit: {response_time:.0f}ms")
                return memory_response
        except Exception as e:
            logger.warning(f"Memory retrieval failed: {e}", exc_info=True)
        return None

    def _update_stats(self, response_time: float) -> None:
        self.stats["total_response_time"] += response_time
        if self.stats["total_requests"] > 0:
            self.stats["average_response_time"] = (
                self.stats["total_response_time"] / self.stats["total_requests"]
            )
            self.stats["memory_hit_rate"] = self.stats["memory_hits"] / self.stats["total_requests"]

    def _backend_category(self, bt) -> str:
        """Compare the backend's CATEGORY (local/cloud) against the mode gate."""
        if bt in (LLMBackend.ED3N, LLMBackend.GARDEN, LLMBackend.UNIFIED, LLMBackend.LOCAL):
            return "local"
        return "cloud" if bt.value in self._CLOUD_PROVIDERS else "local"

    def _fusion_open_domain_gate(self, text: str) -> bool:
        """True when the query stays on unified (deterministic/QA shapes)."""
        import re as _re

        if _re.search(r"\d\s*[+\-*/^]|(true|false)\b|=", text):
            return True
        semantic_qa = getattr(self, "semantic_qa", None)
        if semantic_qa is not None:
            try:
                if semantic_qa.answer(text.rstrip("?？= ")) is not None:
                    return True
            except Exception as _e:
                logger.debug("semantic_qa check failed: %s", _e)
        return False

    def _fusion_candidates(self, allowed) -> List[Any]:
        return [
            bt
            for bt in self.backends
            if bt != LLMBackend.UNIFIED and self._backend_category(bt) in allowed
        ]

    def _fusion_priority_key(self, bt) -> int:
        backends_cfg = self.config.get("backends") or {}
        bid = next((b for b, c in backends_cfg.items() if c.get("provider") == bt.value), None)
        cfg = backends_cfg.get(bid, {}) if bid is not None else {}
        return int(cfg.get("priority", 99))

    async def _fusion_backend_healthy(self, bt) -> bool:
        try:
            return bool(
                await self._submit_waiting(
                    self.backends[bt].check_health(),
                    timeout=timeout_value("llm.health_check", 5.0),
                    label=f"health:{bt.value}",
                )
            )
        except Exception as exc:
            logger.warning(
                "check_health crashed during ranking for %s: %s", bt.value, exc, exc_info=True
            )
            return False

    async def _fusion_attempt(self, bt, user_message: str, context: Dict[str, Any], gen_params):
        try:
            system_prompt = str(context.get("system_prompt") or "")
            if system_prompt:
                # generate_text(editorial) 契約：直給 system+原文，不做
                # Angela 風格包裝（generate_text 明示「不走 Angela 風格包裝」）。
                msgs = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ]
            else:
                msgs = self._construct_angela_prompt(user_message, context)
            resp = await self._submit_backend_call(
                self.backends[bt],
                prompt=msgs[-1]["content"],
                messages=msgs,
                temperature=gen_params.temperature,
                max_tokens=gen_params.max_tokens,
                timeout=gen_params.timeout,
                label=f"cloud-fusion:{bt.value}",
                context=context,
            )
            if resp and resp.text and resp.text.strip():
                resp.metadata = resp.metadata or {}
                resp.metadata["fusion"] = "unified-context+llm"
                return resp
        except Exception as exc:
            logger.warning(f"[fusion] {bt.value} failed: {exc}")
        return None

    async def _maybe_cloud_fusion(self, user_message: str, context: Dict[str, Any], gen_params):
        """unified+LLM fusion gate.

        Returns an LLMResponse from the best cloud/LLM backend when ALL of:
          - deployment.mode includes llm (local+llm / llm / auto)
          - active_backend is unified (offline core handled deterministic/QA already)
          - query is open-domain: NOT math, NOT logic proposition, NOT a KB hit
          - a non-unified backend is registered and healthy
        Returns None to stay on the unified path otherwise.
        """
        if self.active_backend_type != LLMBackend.UNIFIED:
            return None
        mode = self.deployment_mode
        if mode not in ("local+llm", "llm", "auto"):
            return None
        text = user_message.strip()
        # deterministic layers / QA shapes stay on unified
        # 封閉域判定服務的是「使用者問題」的路由；editorial 呼叫（潤色/改寫）
        # 經 context 標明非查詢任務，數字/= 不代表它在解題 → 不適用該判定。
        if not context.get("bypass_fusion_gate") and self._fusion_open_domain_gate(text):
            return None
        # pick best non-unified backend (compare the backend's CATEGORY —
        # local/cloud — against the mode gate, not the provider name:
        # "llamacpp" in {"local"} is always False, which silently disabled
        # the whole fusion path for every deployment mode).
        candidates = self._fusion_candidates(self._allowed_types())
        if not candidates:
            return None

        for bt in sorted(candidates, key=self._fusion_priority_key):
            if await self._fusion_backend_healthy(bt):
                logger.info(f"[fusion] open-domain → {bt.value} (unified context carried)")
                resp = await self._fusion_attempt(bt, user_message, context, gen_params)
                if resp is not None:
                    return resp
                return None
        return None

    async def _try_neural_bridge(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """NeuralBridge path — bypasses LLM text transfer when the switch is ON.

        Routes the message through the direct neural connection: StateMatrix
        axis values are injected into the GARDEN SNN as input activations and
        the SNN output is written back to the state matrix. Returns None when
        the switch is off, the GARDEN backend is unavailable, or the neural
        route produced no usable response (caller then falls back to LLM).
        """
        try:
            from ai.bridge.neural_bridge import neural_bridge_enabled

            if not neural_bridge_enabled():
                return None
        except Exception:
            return None

        from services.llm.providers.registry import LLMBackend

        garden_backend = self.backends.get(LLMBackend.GARDEN)
        if garden_backend is None:
            return None

        start_time = time.time()
        try:
            result = await self._submit_backend_call(
                garden_backend,
                prompt=user_message,
                messages=[{"role": "user", "content": user_message}],
                temperature=0.7,
                max_tokens=512,
                timeout=timeout_value("llm.neural_bridge", 30.0),
                label="neural-bridge",
                context=context,
            )
        except Exception as e:
            logger.warning(f"NeuralBridge route failed: {e}", exc_info=True)
            return None

        if not result or not result.text or _is_known_fallback(result.text):
            return None

        response_time_ms = (time.time() - start_time) * 1000
        result.metadata = result.metadata or {}
        result.metadata["neural_bridge"] = True
        result.metadata["bypassed_llm"] = True
        result.metadata["route"] = "neural_bridge"
        result.response_time_ms = response_time_ms
        logger.info(
            f"NeuralBridge route: {response_time_ms:.0f}ms " f"(bypassed LLM text transfer)"
        )
        self.stats["total_response_time"] += response_time_ms
        return result

    # Stopwords excluded from fact-overlap matching: matching on these alone
    # would hijack unrelated queries ("你好嗎" must not recall cat facts).
    _FACT_MATCH_STOPWORDS = frozenset(
        ["什麼", "怎麼", "如何", "嗎", "呢", "是", "的", "有", "在", "了", "我", "請", "請問"]
    )

    # Weak ASCII 4-grams excluded for the same reason (any English query
    # shares "that"/"with" with some fact eventually).
    _FACT_MATCH_ASCII_STOPWORDS = frozenset(
        ["that", "this", "with", "have", "what", "when", "where", "which", "your", "from"]
    )

    async def _query_taught_facts(self, user_message: str) -> List[Dict[str, Any]]:
        """Direct facts-only lookup for taught facts (prefix-filtered).

        The chat-time top-3 semantic hits are dominated by near-duplicate
        conversation echoes, which bury the fact below any fixed cutoff —
        and the rank decays as history grows (measured 49/50, worsening).
        The store-side where_document filter restricts ranking to taught
        facts so cutoff width no longer matters. Returns [] on any failure
        (fail-open to templates).
        """
        try:
            from ai.memory.vector_store import get_vector_store

            store = get_vector_store()
            if store is None:
                return []
            # Facts-only ranking: width covers the whole fact set (dozens
            # today) so near-duplicate fact phrasings ("我的X叫Y" x N) are
            # decided by the overlap filter below, not by vector rank.
            results = await store.semantic_search(
                user_message, 200, {"$contains": "User taught Angela:"}
            )
            docs = (results.get("documents") or [[]])[0]
            distances = (results.get("distances") or [[]])[0]
            out = []
            for i, doc in enumerate(docs):
                if not isinstance(doc, str) or not doc.startswith("User taught Angela:"):
                    continue
                try:
                    relevance = max(0.0, 1.0 - float(distances[i]))
                except (IndexError, TypeError, ValueError):
                    relevance = 0.5
                out.append({"role": "long_term_memory", "content": doc, "relevance": relevance})
            return out
        except Exception as e:
            logger.debug(f"Taught-fact lookup skipped: {e}")
            return []

    def _filter_taught_facts(self, entries) -> List[Dict[str, Any]]:
        """Only LearningHandler-taught facts (stable "User taught Angela:"
        storage prefix). Conversation history shares the long_term_memory
        role and would otherwise self-match the query text itself.
        """
        return [
            e
            for e in entries
            if isinstance(e, dict)
            and e.get("role") == "long_term_memory"
            and isinstance(e.get("content"), str)
            and e["content"].startswith("User taught Angela:")
        ]

    def _recall_math_guard(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Deterministic math wins over fuzzy memory: a math-shaped query
        sharing one coincidental bigram with a fact ("一百加二十是多少"
        vs "…一百度") must compute, not recall. (Live hijack 2026-10-09.)
        """
        try:
            return self._query_type(user_message, context) == "math"
        except Exception as exc:
            # Silent failure here means a math query may recall a loosely
            # overlapping fact instead of computing — worth a trace.
            logger.debug(f"Math-over-memory guard unavailable: {exc}")
            return False

    def _recall_registry_guard(self, user_message: str) -> bool:
        """Handler-backed intents win over recall: an imperative with an
        explicit verb ("組裝一個chip查看代理", "記住我的狗叫旺財") must
        reach its handler, not recall a loosely overlapping fact
        (live 2026-10-10: chip recall ate a compose request on "chip").
        """
        try:
            from services.execution.gate_execution import (
                _REGISTRY_DISPATCH_INTENTS,
                GateExecutionOwner,
            )

            owner = GateExecutionOwner.__new__(GateExecutionOwner)
            return bool(owner._registry_handler_for(user_message, _REGISTRY_DISPATCH_INTENTS))
        except Exception as exc:
            # Same class of failure: a dispatchable request would be answered
            # from memory instead of reaching its handler.
            logger.debug(f"Registry-dispatch guard unavailable: {exc}")
            return False

    def _recall_code_guard(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Code requests win over recall: writing/reviewing code must reach the
        code path, not answer from a fact sharing one ASCII 4-gram
        (live 2026-10-18: "寫一個 Python 函式算費波那契" recalled
        "我喜歡用 Python" via "pyth", confidence 0.9 — same hijack family
        as the 2026-10-09/10 math/registry cases, one entry point over).
        """
        try:
            return self._query_type(user_message, context) == "code"
        except Exception as exc:
            # Same class of failure: a code request answered from memory.
            logger.debug(f"Code-over-memory guard unavailable: {exc}")
            return False

    def _build_fact_chunks(self, user_message: str) -> List[str]:
        """CJK bigrams carry word-level meaning in 2 chars; ASCII needs
        longer windows (" a"/"us" match everything — live 2026-10-10:
        an English relay recalled the AsyncIO fact). ASCII runs below
        4 chars contribute nothing.
        """
        lowered = user_message.strip().lower()
        import re as _re_chunks

        chunks = [lowered[i : i + 2] for i in range(len(lowered) - 1)]
        chunks = [c for c in chunks if len(c) >= 2 and c not in self._FACT_MATCH_STOPWORDS]
        for run in _re_chunks.findall(r"[a-z0-9]{4,}", lowered):
            for i in range(len(run) - 3):
                gram = run[i : i + 4]
                if gram not in self._FACT_MATCH_ASCII_STOPWORDS:
                    chunks.append(gram)
        # Keep 2-char chunks only when they carry a CJK char: pure
        # ASCII/punct bigrams (" a", "us") match everything across
        # languages — ASCII is covered by the 4-grams above instead.
        chunks = [c for c in chunks if _re_chunks.search(r"[一-鿿]", c or "") or len(c or "") >= 4]
        return chunks

    @staticmethod
    def _fact_relevance(entry: Dict[str, Any]) -> float:
        try:
            return float(entry.get("relevance", 0.5))
        except (TypeError, ValueError):
            return 0.5

    def _best_taught_fact(self, facts: List[Dict[str, Any]], chunks: List[str]) -> Optional[str]:
        """Overlap COUNT decides (primary): among near-duplicate fact
        phrasings ("我的X叫Y" x N) every candidate shares 我的, so a
        boolean any-match degrades to pure vector relevance and a
        stale fact can outrank the right one (live: cat beat fox).
        """
        best = None
        for entry in facts:
            content = entry.get("content")
            if not content or not isinstance(content, str):
                continue
            lowered_content = content.lower()
            # Match against the FACT PART only: the storage prefix
            # ("user taught angela:") contributes matchable ASCII chunks
            # ("us", "ta", "al"…) so any English query self-matches every
            # fact (live: English relay recalled AsyncIO fact).
            fact_part = lowered_content.split("user taught angela:", 1)
            haystack = fact_part[-1] if len(fact_part) > 1 else lowered_content
            overlap = sum(1 for c in chunks if c in haystack)
            if overlap == 0:
                continue
            relevance = self._fact_relevance(entry)
            key = (overlap, relevance)
            if best is None or key > best[0]:
                best = (key, content)
        if best is None:
            return None
        return best[1]

    async def _recall_user_fact(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """Answer from retrieved long-term user facts when one clearly matches.

        Closes the learn/recall loop for the no-LLM path: retrieved_context
        (RAG user_fact entries) previously only reached LLM prompts, so
        template-routed follow-ups answered from generic social templates
        while the fact sat unused. Only fires on a shared non-stopword chunk
        (len>=2) with a long_term_memory entry; otherwise returns None and the
        pipeline proceeds exactly as before.
        """
        try:
            if not self._looks_like_question(user_message):
                # A statement is a *teaching* turn, not a query: answering
                # "我叫小明" with a remembered fact (the cat, the fox…) is
                # worse than acknowledging the statement.
                return None
            entries = list(context.get("retrieved_context") or [])
            entries.extend(await self._query_taught_facts(user_message))
            facts = self._filter_taught_facts(entries)
            if not facts or not user_message:
                return None
            if self._recall_math_guard(user_message, context):
                return None
            if self._recall_registry_guard(user_message):
                return None
            if self._recall_code_guard(user_message, context):
                return None
            chunks = self._build_fact_chunks(user_message)
            if not chunks:
                return None
            fact = self._best_taught_fact(facts, chunks)
            if fact is None:
                return None
            prefix = "User taught Angela:"
            if fact.startswith(prefix):
                fact = fact[len(prefix) :].strip()
            # A recalled fact is memory evidence. With a generator registered
            # the model must phrase the reply (the memory layer keeps the
            # record, not the voice); only the native path answers verbatim.
            if self._llm_backend_available():
                from services.llm.memory_evidence import remember as remember_evidence

                remember_evidence(context, fact, "user_fact")
                return None
            response_time = (time.time() - start_time) * 1000
            return ChatResponse(
                text=f"我記得：{fact}",
                backend="memory",
                model="user-fact-recall",
                tokens_used=50,
                response_time_ms=response_time,
                confidence=0.9,
                hit_score=0.9,
                hit_source="user_fact",
                route="COMPOSED",
            )
        except Exception as e:
            logger.debug(f"User fact recall skipped: {e}")
            return None

    async def _tm_short_circuit_pre(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """The neural retrieval first, then the Model Bus + the fact recall.

        **為什麼神經層要排在模板前面**：模板是 L0（確定性＋反射＋字典，階梯
        定義裡「會回罐頭」）；而 unified engine 的語意檢索層（SLS 梯度）與
        統計核心是 L1／L2 的東西——它會**從對話裡學到的**。讓罐頭模板先答，
        等於讓「被教過的話」永遠沒有機會浮出來，學習就只是裝飾。
        """
        neural = self._try_neural_retrieval(user_message, context)
        if neural is not None:
            return neural
        if hasattr(self, "model_bus") and self.model_bus:
            model_bus_result = await self._try_model_bus_match(user_message, context)
            if model_bus_result is not None:
                return model_bus_result
        # A statement that teaches a fact gets an acknowledgment (before the
        # templates: the canned greeting was the QA-machine shape).
        try:
            teaching_ack = await self.memory_integration.try_teaching_ack(user_message)
        except Exception as exc:
            logger.debug("teaching acknowledgment skipped: %s", exc)
            teaching_ack = None
        if teaching_ack is not None:
            return teaching_ack
        # The conversation (the freshest source) before the long-term taught
        # facts: the taught facts are older and can be about something else
        # ("我喜歡用 Python" vs the "我喜歡喝拿鐵" said a minute ago).
        try:
            conversation_recall = await self.memory_integration.try_conversation_recall(
                user_message, context
            )
        except Exception as exc:
            logger.debug("conversation recall skipped: %s", exc)
            conversation_recall = None
        if conversation_recall is not None:
            return conversation_recall
        return await self._recall_user_fact(user_message, context, start_time)

    def _template_layers_enabled(self, user_message: str) -> bool:
        """Code-WRITE and translation requests skip ALL template layers;
        template_matcher must exist.

        If the code-write guard cannot run, a code request is answered from
        canned templates (the live Unity regression this rule exists to stop) —
        never let that be invisible. Translation requests likewise fall
        through to the honest refusal instead of an intimacy/weather
        template matched on some incidental keyword.

        A memory question ("我剛才說我在哪裡工作？") also skips them: the
        memory layer owns it, and when memory has nothing to answer with, the
        honest reply is that we do not know — not "工作辛苦了！你真的很棒！"
        matched on the word 工作. A canned line here is a *wrong* answer that
        looks confident, which is exactly what the standard set scores as
        off-topic.
        """
        if _RECALL_META_QUESTION.search(user_message or ""):
            return False
        if _TRANSLATION_REQUEST_RE.search(user_message or ""):
            return False
        try:
            from services.execution.gate_execution import GateExecutionOwner

            if GateExecutionOwner.is_code_write_request(user_message):
                return False
        except Exception as exc:
            logger.debug(f"Code-write guard unavailable: {exc}")
        return bool(getattr(self, "template_matcher", None))

    @staticmethod
    def _query_type(user_message: str, context: Optional[Dict[str, Any]] = None) -> str:
        """The primary query type of this request — classified ONCE.

        The router used to call ``QueryClassifier().classify()`` in six
        places while the pipeline classified the same message separately:
        the duplicate-classification debt the status matrix records as the top
        architectural gap. The decision is now read from the request
        (the gate execution and the context scheduler both publish it), and
        only computed here when nobody has yet.
        """
        ctx = context or {}
        cached = ctx.get("_classify_result_type")
        if cached:
            return str(cached).lower()
        plan = ctx.get("_preprocessing_plan")
        if isinstance(plan, dict) and plan.get("query_type"):
            return str(plan["query_type"]).lower()
        try:
            from ai.core.query_classifier import QueryClassifier

            result = QueryClassifier().classify(user_message)
            return str(getattr(result.primary_type, "value", result.primary_type) or "").lower()
        except Exception as exc:
            logger.debug("Query type unavailable: %s", exc)
            return ""

    @staticmethod
    def _is_factual_query(user_message: str, context: Optional[Dict[str, Any]] = None) -> bool:
        """Detect factual/task queries that must not be answered by feeling templates.

        KNOWLEDGE needs the question form as well: the trained classifier
        dictionary tags time words (今天/明天) as knowledge, so a plain feeling
        statement ("我今天很開心") must not be treated as a query.

        The classification is read from the request's preprocessing plan when
        there is one: the pipeline and the router used to classify the same
        message separately, so the two could disagree about what the message
        is (the duplicate-classification debt the status matrix records as
        the top architectural gap). One classification per request, one
        decision.
        """
        try:
            _eqt = AngelaLLMService._query_type(user_message, context)
            _question_shaped = bool(_INFORMATION_REQUEST_RE.search(user_message.strip()))
            return _eqt in (
                "code",
                "math",
                "logic",
                "file",
                "task",
                "system",
                "execute",
                "search",
            ) or (_eqt == "knowledge" and _question_shaped)
        except Exception as exc:
            # Falling back to "not factual" restores the very bug this guard
            # fixes (a knowledge question answered by a feeling template), so
            # a broken classifier must be visible.
            logger.debug(f"Factual-query guard unavailable: {exc}")
            return False

    def _tm_social_route(
        self, user_message: str, start_time: float, social_entry: Any
    ) -> Optional[Dict[str, Any]]:
        """Select the template for a social input (greeting/farewell/thanks)."""
        _preferred_id, _cat_name = social_entry
        try:
            from ai.memory.memory_template import ResponseCategory
            from ai.memory.template_library import get_template_library

            lib = get_template_library()
            chosen = None
            # Try preferred template ID first
            if _preferred_id:
                for t in lib.get_all_templates():
                    if t.id == _preferred_id:
                        chosen = t
                        break
            # Fall back to category
            if not chosen:
                cat = ResponseCategory(_cat_name)
                templates = lib.get_by_category(cat)
                if templates:
                    import random as _rand

                    chosen = _rand.choice(templates)
            if chosen:
                return {
                    "content": chosen.content,
                    "hit_source": "social",
                    "score": 0.9,
                    "template_id": getattr(chosen, "id", None),
                }
        except Exception as exc:
            logger.debug(f"Social template lookup failed: {exc}")
        return None

    def _tm_keyword_route(
        self, user_message: str, start_time: float, _lib: Any, _factual_query: bool
    ) -> Optional[Dict[str, Any]]:
        """Keyword-based category routing: a template's own keyword pins its category.

        Selecting the matched template (instead of a random sibling from its
        category) is what makes the match meaningful — a keyword that really
        appears in the message pins the exact category.
        """
        from ai.memory.memory_template import ResponseCategory  # noqa: F401

        try:
            _best_tpl = _pick_relevant_template(_lib.get_all_templates(), user_message)
            _best_cat = _best_tpl.category if _best_tpl is not None else None
            if _best_cat is not None and not _factual_query:
                _usable_k = _usable_templates(_lib.get_by_category(_best_cat))
                if _best_tpl is not None and _best_tpl in _usable_k:
                    _ch_k = _best_tpl
                else:
                    import random as _rand_k

                    _ch_k = _rand_k.choice(_usable_k) if _usable_k else None
                if _ch_k is not None:
                    return {
                        "content": _ch_k.content,
                        "hit_source": "keyword-category",
                        "score": 0.8,
                        "template_id": getattr(_ch_k, "id", None),
                    }
        except Exception as exc:
            logger.debug(f"Keyword-category template failed: {exc}")
        return None

    def _tm_emotion_route(
        self, user_message: str, start_time: float, _lib: Any, _factual_query: bool
    ) -> Optional[Dict[str, Any]]:
        """AI-driven social routing: EmotionAnalyzer for emotional content."""
        from ai.memory.memory_template import ResponseCategory

        _emotion_to_category = {
            "sad": "support",
            "fear": "support",
            "angry": "support",
            "happy": "small_talk",
            "surprise": "curiosity",
            "curious": "curiosity",
            "calm": "small_talk",
        }
        # Topic-shaped categories (weather/food/games) require a shared keyword
        # with the message; empathetic support/emotional ones may pick at random.
        _TOPIC_EMOTION_CATEGORIES = frozenset({"small_talk", "curiosity"})
        _emotion_cat = None
        try:
            _ea = EmotionAnalyzer()
            _ea_result = _ea.analyze_emotion(user_message)
            _detected = _ea_result.get("emotion", "")
            _intensity = _ea_result.get("intensity", 0.0)
            if _detected and _intensity > 0.3:
                _emotion_cat = _emotion_to_category.get(_detected)
        except Exception as e:
            logger.debug(f"EmotionAnalyzer skipped (routing falls through): {e}")
        if _emotion_cat and _factual_query:
            _emotion_cat = None
        if _emotion_cat:
            try:
                _cat_e = ResponseCategory(_emotion_cat)
                _tpls_e = _usable_templates(_lib.get_by_category(_cat_e))
                _ch_e = _pick_relevant_template(_tpls_e, user_message)
                if _ch_e is None and _emotion_cat not in _TOPIC_EMOTION_CATEGORIES:
                    import random as _rand_e

                    _ch_e = _rand_e.choice(_tpls_e) if _tpls_e else None
                if _ch_e is not None:
                    return {
                        "content": _ch_e.content,
                        "hit_source": "emotion-analyzer",
                        "score": 0.8,
                        "template_id": getattr(_ch_e, "id", None),
                    }
            except Exception as e:
                logger.debug(f"Composed emotion template failed, falling through: {e}")
        return None

    def _tm_pattern_route(
        self, user_message: str, start_time: float, _lib: Any
    ) -> Optional[Dict[str, Any]]:
        """Structural pattern fallback for greeting/farewell only."""
        from ai.memory.memory_template import ResponseCategory

        _PATTERN_CATEGORY = {
            "farewell": [
                "good night",
                "goodnight",
                "晚安",
                "see you",
                "see ya",
                "see you later",
            ],
            "greeting": [
                "morning",
                "good morning",
                "早上好",
                "午安",
                "afternoon",
                "evening",
            ],
        }
        _input_lower2 = user_message.strip().lower()
        for _cat_name, _patterns in _PATTERN_CATEGORY.items():
            for _pat in _patterns:
                if _pat.lower() in _input_lower2 or _input_lower2 in _pat.lower():
                    try:
                        _cat = ResponseCategory(_cat_name)
                        _tpls = _lib.get_by_category(_cat)
                        if not _tpls:
                            _FALLBACK = {
                                "support": "affirmation",
                                "apology": "affirmation",
                                "gratitude": "affirmation",
                            }
                            _fb = _FALLBACK.get(_cat_name)
                            if _fb:
                                _tpls = _lib.get_by_category(ResponseCategory(_fb))
                        if not _tpls:
                            break  # no templates for this category, try next pattern
                        import random as _rand3

                        _ch = _rand3.choice(_tpls)
                        if _is_known_fallback(_ch.content):
                            # Ignorance template must never block the
                            # LLM/fallback chain: try next pattern.
                            break
                        return {
                            "content": _ch.content,
                            "hit_source": "pattern-category",
                            "score": 0.8,
                            "template_id": getattr(_ch, "id", None),
                        }
                    except Exception as e:
                        logger.debug(f"Composed pattern template failed: {e}")
                    break
            else:
                continue
            break
        return None

    async def _tm_matcher_route(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[Dict[str, Any]]:
        """Select a template by matcher score (semantic / learned match)."""
        matcher = self.template_matcher
        if matcher is None:
            return None
        match_result = matcher.match(user_message, context)
        match_score = match_result.score
        match_result = self._avoid_repeating(match_result, context)
        tmpl_cfg = _get_llm_config("template_match", {})
        composed_thresh = tmpl_cfg.get("composed", 0.8)
        hybrid_thresh = tmpl_cfg.get("hybrid", 0.5)
        # Ignorance templates ("I don't know") must never win over the
        # LLM/fallback chain that could actually answer.
        if _is_known_fallback(match_result.template_content):
            logger.debug("Skipped ignorance template match; falling through")
            return None
        if match_score > composed_thresh:
            return {
                "content": match_result.template_content,
                "hit_source": "template",
                "score": match_score,
                "template_id": getattr(match_result, "template_id", None),
                "match_result": match_result,
                "compose": "composed",
            }
        if match_score > hybrid_thresh:
            return {
                "content": match_result.template_content,
                "hit_source": "template",
                "score": match_score,
                "template_id": getattr(match_result, "template_id", None),
                "match_result": match_result,
                "compose": "hybrid",
            }
        return None

    def _avoid_repeating(self, match_result: Any, context: Dict[str, Any]) -> Any:
        """Do not answer with the same line twice in a row.

        A human does not repeat the same sentence; the canned-answer shape
        ("你今天過得如何？嗯…讓我想一下喔。") is the single most machine-like
        thing the native path does. When the matched template is one the
        conversation just used, another template of the same category is
        chosen instead.
        """
        try:
            history = (context or {}).get("history") or []
            recent = {
                str(entry.get("content") or "").strip()
                for entry in history[-6:]
                if isinstance(entry, dict) and entry.get("role") == "assistant"
            }
            recent.discard("")
            if not recent:
                return match_result
            content = str(getattr(match_result, "template_content", "") or "").strip()
            if not content or content not in recent:
                return match_result
            template_id = getattr(match_result, "template_id", None)
            templates = getattr(self.template_matcher, "templates", {}) or {}
            template = templates.get(template_id) if template_id else None
            category = getattr(template, "category", None)
            alternatives = [
                candidate
                for candidate in templates.values()
                if str(getattr(candidate, "content", "")).strip() not in recent
                and (category is None or getattr(candidate, "category", None) == category)
            ]
            if not alternatives:
                return match_result
            chosen = alternatives[0]
            try:
                return match_result.__class__(
                    score=match_result.score,
                    level=match_result.level,
                    template_id=chosen.id,
                    template_content=chosen.content,
                    match_time_ms=match_result.match_time_ms,
                    metadata=dict(getattr(match_result, "metadata", {}) or {}),
                )
            except Exception:
                return match_result
        except Exception as exc:
            logger.debug("anti-repeat template selection skipped: %s", exc)
            return match_result

    async def _try_template_match(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        pre = await self._tm_short_circuit_pre(user_message, context, start_time)
        if pre is not None:
            return pre
        if not self._template_layers_enabled(user_message):
            return None
        try:
            from ai.memory.template_library import get_template_library

            _lib = get_template_library()
            _factual_query = self._is_factual_query(user_message, context)
            # Social input detection: common greetings/farewells/thanks that
            # TemplateMatcher can't match (input text ≠ response text). Map to
            # preferred template IDs, falling back to category.
            _SOCIAL_MAP = {
                "你好": ("greeting_general", "greeting"),
                "hello": ("greeting_general", "greeting"),
                "hi": ("greeting_general", "greeting"),
                "how are you": ("greeting_general", "greeting"),
                "你好嗎": ("greeting_general", "greeting"),
                "你好吗": ("greeting_general", "greeting"),
                "最近怎麼樣": ("greeting_general", "greeting"),
                "最近怎么样": ("greeting_general", "greeting"),
                "近來可好": ("greeting_general", "greeting"),
                "近来可好": ("greeting_general", "greeting"),
                "早安": ("greeting_morning", "greeting"),
                "早上好": ("greeting_morning", "greeting"),
                "晚安": ("farewell_sleep", "farewell"),
                "再見": ("farewell_general", "farewell"),
                "再见": ("farewell_general", "farewell"),
                "goodbye": ("farewell_general", "farewell"),
                "bye": ("farewell_general", "farewell"),
                "拜拜": ("farewell_general", "farewell"),
                "謝謝": ("affirmation_thanks", "affirmation"),
                "谢谢": ("affirmation_thanks", "affirmation"),
                "謝謝你": ("affirmation_thanks", "affirmation"),
                "谢谢你": ("affirmation_thanks", "affirmation"),
                "thank you": ("affirmation_thanks", "affirmation"),
                "thanks": ("affirmation_thanks", "affirmation"),
                "哈哈": (None, "small_talk"),
                "呵呵": (None, "small_talk"),
                "ok": ("affirmation_yes", "affirmation"),
                "好": ("affirmation_yes", "affirmation"),
                "嗯": ("affirmation_yes", "affirmation"),
            }
            _social = _SOCIAL_MAP.get(user_message.strip().lower())
            _selection: Optional[Dict[str, Any]] = None
            if _social:
                # A social input pins its category: the keyword/emotion layers
                # must not substitute a different template for it. If the
                # social selection fails, the matcher below is the last resort.
                _selection = self._tm_social_route(user_message, start_time, _social)
            else:
                for route in (
                    lambda: self._tm_keyword_route(user_message, start_time, _lib, _factual_query),
                    lambda: self._tm_emotion_route(user_message, start_time, _lib, _factual_query),
                    lambda: self._tm_pattern_route(user_message, start_time, _lib),
                ):
                    _selection = route()
                    if _selection is not None:
                        break
            if _selection is None:
                _selection = await self._tm_matcher_route(user_message, context, start_time)
            if _selection is None:
                return None
            return await self._serve_template_selection(
                _selection, user_message, context, start_time
            )
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            logger.warning(f"P0-2 template matching failed: {e}", exc_info=True)
        return None

    def _llm_backend_available(self) -> bool:
        """True when a backend that can generate the reply is registered.

        The unified engine is the project's own offline stack, not a language
        model: with it alone the canned fallback is the only thing that can
        answer, so templates may still be served verbatim.

        The check itself lives in ``generation_gate`` (one definition): the
        older copy here called every non-unified backend generative, which
        handed a template to ED3N/GARDEN — engines that cannot follow a prompt.
        """
        from services.llm.generation_gate import has_generative_backend

        return has_generative_backend(self)

    async def _serve_template_selection(
        self,
        selection: Dict[str, Any],
        user_message: str,
        context: Dict[str, Any],
        start_time: float,
    ) -> Optional[LLMResponse]:
        """Turn a template selection into an answer — or into model context.

        A canned template is a *style example*, not an answer. For an AI
        project the template belongs in the model's context (a tone/wording
        example the model rephrases in its own words), not in the user's
        face: serving it verbatim is the "rigid template" failure mode.
        Therefore, when a language model is available the selection is handed
        to it as an example and the model writes the reply. Only when no
        model can answer (offline / degraded) is the template served as-is —
        the one job a fixed string legitimately does.
        """
        content = str(selection.get("content") or "")
        if not content:
            return None

        # Do not repeat the line the conversation just used: a human does not
        # answer the same thing twice in a row, and the canned-answer shape is
        # the most machine-like thing the native path does.
        #
        # **例外**：重複性工作、高確定性的請求（寫程式、算式、定義、查詢）
        # 本來就該給一樣的答案——那不是罐頭，是確定性。這種請求走的是確定性
        # 路線（數學／知識／工具），本來就不受模板選擇影響；這裡再擋一次是
        # 為了「要求可重複」的語意。
        recent = set()
        if not self._is_repetitive_request(user_message, context):
            recent = self._recent_answers(context)
        if content.strip() in recent:
            alternative = self._alternative_template(selection, recent)
            if alternative:
                selection = dict(selection)
                selection["content"] = alternative
                content = alternative

        if self._llm_backend_available():
            context["template_example"] = {
                "content": content,
                "hit_source": selection.get("hit_source", "template"),
                "score": selection.get("score", 0.0),
                "template_id": selection.get("template_id"),
            }
            self.stats["composed_responses"] += 1
            logger.debug(
                "Template %s selected → handed to the model as a style example",
                selection.get("template_id") or selection.get("hit_source"),
            )
            return None

        # No model available: the template is the degraded-mode answer.
        _match_result = selection.get("match_result")
        _compose = selection.get("compose")
        if _match_result is not None and _compose in ("composed", "hybrid"):
            if _compose == "composed":
                return await self._build_composed_response(
                    user_message, context, _match_result, selection.get("score", 0.0), start_time
                )
            return await self._build_hybrid_response(
                user_message, context, _match_result, selection.get("score", 0.0), start_time
            )
        response_time = (time.time() - start_time) * 1000
        self.stats["composed_responses"] += 1
        return ChatResponse(
            text=content,
            backend="composed-template",
            model="template-based",
            tokens_used=50,
            response_time_ms=response_time,
            confidence=0.8,
            hit_score=selection.get("score", 0.8),
            hit_source=selection.get("hit_source", "template"),
            route="COMPOSED",
            metadata={"route": "COMPOSED", "degraded": True},
        )

    def _bus_effective_thresholds(self, selected_model: str):
        """direct_threshold and draft_low, MetaController-adjusted."""
        direct_threshold = 0.8
        draft_low = 0.4
        if self.meta_controller is not None:
            adj = self.meta_controller.get_threshold_adjustment(f"model_bus:{selected_model}")
            direct_threshold = max(0.5, min(0.95, direct_threshold + adj))
            draft_low = max(0.2, min(0.6, draft_low + adj * 0.5))
        return direct_threshold, draft_low

    def _bus_gate_routing_mode(self, user_message: str, context: Dict[str, Any]) -> str:
        """Gate through PriorityNegotiator routing mode before returning."""
        routing_mode = "neutral"
        try:
            pn_vote = _negotiator.resolve({**context, "user_message": user_message})
            routing_mode = pn_vote.get("routing_mode", "neutral")
        except Exception as e:
            logger.warning("PriorityNegotiator resolve failed: %s", e, exc_info=True)
        return routing_mode

    def _bus_direct_hit(
        self, decision, result, context, user_message: str, direct_threshold: float
    ) -> Optional[LLMResponse]:
        """Conservative-mode gate, then return the bus hit (or stash a draft)."""
        routing_mode = self._bus_gate_routing_mode(user_message, context)
        effective_threshold = direct_threshold
        if routing_mode == "conservative":
            effective_threshold = max(0.9, direct_threshold)
        if decision.confidence < effective_threshold:
            logger.info(
                f"ModelBus draft (conservative mode threshold): {decision.selected_model} (conf={decision.confidence:.2f})"
            )
            context["draft_response"] = result.text
            context["draft_model"] = decision.selected_model
            return None
        logger.info(
            f"ModelBus direct hit: {decision.selected_model} (conf={decision.confidence:.2f}, mode={routing_mode})"
        )
        if self.meta_controller is not None:
            self.meta_controller.record_confidence(
                f"model_bus:{decision.selected_model}", decision.confidence
            )
        return LLMResponse(
            text=result.text,
            confidence=decision.confidence,
            model=decision.selected_model,
            backend="model_bus",
            response_time_ms=decision.total_latency_ms,
        )

    async def _try_model_bus_match(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        bus = self.model_bus
        if bus is None:
            return None
        try:
            query_type = context.get("intent", "auto")
            decision = await bus.route(user_message, query_type, context)

            if decision.selected_model == "none":
                return None

            result = decision.results.get(decision.selected_model)
            if not result or not result.text or _is_known_fallback(result.text):
                return None

            direct_threshold, draft_low = self._bus_effective_thresholds(decision.selected_model)

            if decision.confidence >= direct_threshold:
                return self._bus_direct_hit(
                    decision, result, context, user_message, direct_threshold
                )

            if draft_low <= decision.confidence < direct_threshold:
                logger.info(
                    f"ModelBus draft provided: {decision.selected_model} (conf={decision.confidence:.2f}) for LLM refinement"
                )
                context["draft_response"] = result.text
                context["draft_model"] = decision.selected_model

        except Exception as e:
            logger.warning(f"ModelBus pre-match failed: {e}", exc_info=True)
        return None

    async def _build_composed_response(
        self, user_message, context, match_result, match_score, start_time
    ) -> ChatResponse:
        composer = self.response_composer
        if composer is None:
            raise RuntimeError("ResponseComposer not initialized")
        composed_response = composer.compose_response(
            match_result.template_content, match_score, context
        )
        response_time = (time.time() - start_time) * 1000
        self.stats["composed_responses"] += 1

        if hasattr(self, "deviation_tracker"):
            tracker = getattr(self, "deviation_tracker", None)
            if tracker is not None:
                tracker.record(
                    user_input=user_message,
                    match_score=match_score,
                    route=self.ResponseRoute.COMPOSED,
                    response_text=composed_response.text,
                    tokens_used=50,
                    response_time_ms=response_time,
                    composition_time_ms=composed_response.composition_time_ms,
                    match_time_ms=match_result.match_time_ms,
                    quality_score=composed_response.confidence,
                )

        matcher = self.template_matcher
        if matcher is not None:
            matcher.record_template_usage(match_result.template_id, True)
        logger.info(f"COMPOSED route: {response_time:.0f}ms, match_score={match_score:.2f}")

        return ChatResponse(
            text=composed_response.text,
            backend="composed-template",
            model="template-based",
            tokens_used=50,
            response_time_ms=response_time,
            confidence=composed_response.confidence,
            hit_score=match_score,
            hit_source="template",
            route="COMPOSED",
            metadata={
                "route": "COMPOSED",
                "match_score": match_score,
                "template_id": match_result.template_id,
            },
        )

    async def _build_hybrid_response(
        self, user_message, context, match_result, match_score, start_time
    ) -> ChatResponse:
        composer = self.response_composer
        if composer is None:
            raise RuntimeError("ResponseComposer not initialized")
        composed_response = composer.compose_response(
            match_result.template_content, match_score, context
        )
        llm_response = await self._generate_with_llm(user_message, context)

        _comp = composed_response.text.rstrip()
        _llm = (llm_response.text or "").strip()
        # Only append a *substantive* second half: an empty answer, the echo
        # of the question, or a fragment would turn a good reply into noise
        # ("the question + a stray clause").
        _is_echo = bool(_llm) and _llm == (user_message or "").strip()
        if not llm_response.error and _llm and not _is_echo and len(_llm) >= 4:
            _sep = "\n" if len(_comp) > 20 else " "
            hybrid_text = f"{_comp}{_sep}{_llm}"
        else:
            hybrid_text = _comp

        response_time = (time.time() - start_time) * 1000
        self.stats["hybrid_responses"] += 1

        if hasattr(self, "deviation_tracker"):
            tracker = getattr(self, "deviation_tracker", None)
            if tracker is not None:
                tracker.record(
                    user_input=user_message,
                    match_score=match_score,
                    route=self.ResponseRoute.HYBRID,
                    response_text=hybrid_text,
                    tokens_used=200,
                    response_time_ms=response_time,
                    composition_time_ms=composed_response.composition_time_ms,
                    match_time_ms=match_result.match_time_ms,
                )

        logger.info(f"HYBRID route: {response_time:.0f}ms, match_score={match_score:.2f}")

        return ChatResponse(
            text=hybrid_text,
            backend="hybrid",
            model="template+llm",
            tokens_used=200,
            response_time_ms=response_time,
            confidence=0.85,
            hit_score=match_score,
            hit_source="template",
            route="HYBRID",
            metadata={
                "route": "HYBRID",
                "match_score": match_score,
            },
        )

    async def _try_model_bus(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """Try Model Bus for capability-based routing, returns None if unavailable or fails"""
        if self.model_bus:
            try:
                plan = self._get_preprocessing_plan(user_message, context)
                query_type = plan.query_type
                decision = await self.model_bus.route(user_message, query_type, context)
                if decision.selected_model != "none":
                    result = decision.results.get(decision.selected_model)
                    if result is None:
                        return None
                    if not result.text or _is_known_fallback(result.text):
                        return None
                    return LLMResponse(
                        text=result.text,
                        backend=result.model_id,
                        model=result.model_id,
                        tokens_used=0,
                        response_time_ms=result.latency_ms,
                        confidence=result.confidence,
                        metadata={
                            "bus_route": True,
                            "query_type": query_type,
                            "route_reason": decision.reason,
                            "route": "model_bus",
                        },
                    )
            except Exception as e:
                logger.warning(f"Model Bus route failed: {e}", exc_info=True)
        return None

    async def _fallback_response(self, user_message: str, context: Dict[str, Any]) -> LLMResponse:
        """Offline fallback: Model Bus → Deterministic math → Reflex →
        Support template → NeuroBlender → honest "don't know".
        Question-shaped inputs that reached here have already been
        through semantic-QA/stat-core; fragments would be non-answers, so
        questions get an honest "don't know" instead."""
        looks_like_question = self._looks_like_question(user_message)

        for tier in (
            self._fb_model_bus,
            self._fb_pipeline_math,
            self._fb_deterministic_reasoning,
            self._fb_greeting_template,
            self._fb_emotional_support,
            self._fb_claim_reasoning,
            self._fb_neuro_blender,
            self._fb_honest_refusal,
        ):
            result = await tier(user_message, context, looks_like_question)
            if result is not None:
                return result
        # Tier 3 always returns (template-engine or error).
        return await self._fb_pure_template(user_message, context, looks_like_question)

    @staticmethod
    def _looks_like_question(user_message: str) -> bool:
        """Chinese question words can appear at END of sentence too."""
        import re as _re

        return bool(
            _re.search(
                r"[?？]\s*$"
                r"|^\s*(what|who|when|where|why|how|which|tell me|explain|please explain)\b"
                r"|(?:什么|什麼|哪些|如何|為何|为何|为什么|為什麼|哪里|哪裏|哪裡|是不是|能否|是否|多少|誰|谁|怎麼|怎么|幾|几)",
                user_message.strip(),
                _re.IGNORECASE,
            )
        )

    async def _fb_model_bus(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 0: Model Bus capability-based routing."""
        return await self._try_model_bus(user_message, context)

    async def _fb_pipeline_math(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 0.1: If Pipeline already confirmed math, use its result."""
        math_result = context.get("_math_result")
        if math_result and isinstance(math_result, dict) and math_result.get("response_text"):
            return LLMResponse(
                text=math_result["response_text"],
                backend="deterministic-math",
                model="pipeline-math",
                tokens_used=0,
                confidence=0.95,
                metadata={"fallback": True, "tier": "pipeline-math"},
            )
        # Tier 0.1b: word problems the pure-arithmetic extractor cannot parse
        # (2026-10-19 offline-speak): last deterministic chance before the
        # template/refusal tiers. Ambiguous shapes return None (honest fall).
        try:
            from services.math_verifier import solve_word_problem

            value = solve_word_problem(user_message)
            if value is not None:
                rendered = int(value) if float(value).is_integer() else value
                return LLMResponse(
                    text=str(rendered),
                    backend="deterministic-math",
                    model="word-problem",
                    tokens_used=0,
                    confidence=0.9,
                    metadata={"fallback": True, "tier": "word-problem"},
                )
        except Exception as exc:
            logger.debug(f"Word-problem fallback unavailable: {exc}")
        return None

    async def _fb_deterministic_reasoning(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 0.2: the deterministic teacher, then the intermediate layer.

        The teacher answers the comparison chains it knows ("A is taller than
        B"); the intermediate layer (ai.reasoning.neural_bridge) answers the
        paraphrases the teacher's fixed vocabulary cannot see ("X exceeds Y").
        Both are exact, so they beat an honest "don't know" — and they are
        what makes the project answerable with its own models only.
        """
        for route, backend in (
            ("reasoning", "deterministic-reasoning"),
            ("comparison_bridge", "neural-bridge"),
        ):
            try:
                from ai.arithmetic.deterministic_router import try_neural_bridge, try_reasoning

                fn = try_reasoning if route == "reasoning" else try_neural_bridge
                result = fn(user_message)
            except Exception as exc:
                logger.debug("fallback %s failed: %s", route, exc)
                continue
            if not result:
                continue
            return LLMResponse(
                text=str(result),
                backend=backend,
                model=backend,
                confidence=0.95,
                metadata={"route": route},
            )
        return None

    async def _fb_greeting_template(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 0.2: If Pipeline classified as reflex/greeting, use TemplateLibrary."""
        # Check if QueryClassifier in Pipeline already identified this as greeting/farewell
        if context.get("_dispatch_intent", "") not in ("generate", "GENERATE"):
            return None
        intent_result = context.get("_intent_result")
        if not (intent_result and isinstance(intent_result, dict)):
            return None
        if intent_result.get("sub_type", "") not in ("greeting", "farewell"):
            return None
        sub_type = intent_result.get("sub_type", "")
        try:
            from ai.memory.memory_template import ResponseCategory
            from ai.memory.template_library import get_template_library

            lib = get_template_library()
            cat = ResponseCategory.GREETING if sub_type == "greeting" else ResponseCategory.FAREWELL
            templates = lib.get_by_category(cat)
            if templates:
                import random as _rand

                text = _rand.choice(templates).content
                return LLMResponse(
                    text=text,
                    backend="composed-template",
                    model="template-library",
                    confidence=0.8,
                    metadata={"fallback": True, "tier": "template-library"},
                )
        except Exception as exc:
            logger.debug(f"Template library greeting/farewell failed: {exc}")
        return None

    async def _fb_emotional_support(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Emotional input (e.g. "I feel sad") deserves an empathetic
        SUPPORT template, not mood-glue fragments. Detect via
        bio_state dominant emotion + feeling verbs."""
        import re as _re

        bio_state = context.get("bio_state") or {}
        dominant = str(bio_state.get("dominant_emotion", "")).lower()
        # NB: the English alternatives carry the word boundary; the Chinese
        # ones must NOT ("\b" between two CJK characters is no boundary, so
        # the whole Chinese half of the pattern was unreachable).
        feels = _re.search(
            r"\b(i feel|i'm feeling|i am feeling|tired|exhausted|stressed|anxious|lonely)\b"
            r"|我覺得|我好|很難過|難過|傷心|好累|很累|疲累|疲憊|疲倦|壓力好大|焦慮|孤單",
            user_message,
            _re.IGNORECASE,
        )
        negative = dominant in ("sad", "fear", "angry", "disgust")
        if not (feels or (negative and not looks_like_question)):
            return None
        try:
            from ai.memory.memory_template import ResponseCategory
            from ai.memory.template_library import get_template_library

            library = get_template_library()
            templates = library.get_by_category(ResponseCategory.EMOTIONAL)
            if not templates:
                templates = library.get_by_category(ResponseCategory.SUPPORT)
            if templates:
                text = self._pick_support_template(templates, user_message, context).replace(
                    "{user_name}", context.get("user_name", "朋友")
                )
                return LLMResponse(
                    text=text,
                    backend="local-fallback",
                    model="support-template",
                    confidence=0.5,
                    metadata={"fallback": True, "tier": "support", "emotion": dominant},
                )
        except Exception as exc:
            logger.warning(f"Support template fallback failed: {exc}")
        return None

    def _pick_support_template(
        self, templates: Any, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> str:
        """keyword-relevant pick instead of blind random: match template
        content against the user's own words first — and never repeat the
        line the conversation just used (a human does not)."""
        import re as _re2

        # Traditional→Simplified for cross-script template matching
        # (templates are simplified; user may write traditional).
        normalized_msg = to_simplified(user_message).lower()
        # CJK: single-char granularity (难 vs 别难过 share 难+过)
        user_words = set(_re2.findall(r"[\u4e00-\u9fff]|[A-Za-z]{3,}", normalized_msg))
        recent = self._recent_answers(context)
        scored = []
        for t in templates:
            c = str(getattr(t, "content", ""))
            tw = set(_re2.findall(r"[\u4e00-\u9fff]|[A-Za-z]{3,}", c.lower()))
            overlap = len(user_words & tw)
            scored.append((overlap, c))
        scored.sort(key=lambda x: -x[0])
        fresh = [(score, c) for score, c in scored if c.strip() not in recent]
        if not fresh:
            fresh = scored
        if fresh and fresh[0][0] > 0:
            return fresh[0][1]
        return random.choice([c for _, c in fresh])

    def _try_neural_retrieval(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """The answering engine's own neural retrieval (the taught/trained facts).

        This is the layer that makes the dialogue *learning* instead of
        copying: a pair taught in this conversation is retrievable here.
        """
        try:
            engine = None
            for backend in (getattr(self, "backends", {}) or {}).values():
                candidate = getattr(backend, "_engine", None)
                if candidate is not None and hasattr(candidate, "core"):
                    engine = candidate
                    break
            if engine is None:
                return None
            # Only the pairs **taught in this conversation** are trusted
            # here. The checkpoint's trained facts are matched by the SLS
            # projection, whose similarity is not trustworthy (it paired
            # "自來水的硬度" with the calorie claim) — a wrong answer is
            # worse than a canned line, so those stay in the engine's own
            # path where the gate belongs.
            pairs = getattr(engine, "_taught_pairs", None) or []
            if not pairs:
                return None
            similarity, answer = self._closest_taught_pair(user_message, pairs)
            if answer is None or similarity < _NEURAL_RETRIEVAL_MIN_SIM:
                return None
            # A taught pair is a *memory* of an exchange, however the encoder
            # found it. Similarity is neural, the content is not: replaying it
            # verbatim pre-empts a registered model exactly like a template
            # would, and the `hit_source="neural"` label then makes retrieval
            # look like generation. With a generator present the pair is
            # evidence; the model writes the reply.
            if self._llm_backend_available():
                from services.llm.memory_evidence import remember as remember_evidence

                remember_evidence(context, str(answer), "taught_facts")
                return None
            return ChatResponse(
                text=str(answer),
                backend="semantic-qa",
                model="unified-semantic-qa",
                tokens_used=0,
                confidence=float(similarity),
                hit_score=float(similarity),
                hit_source="neural",
                route="NEURAL",
                metadata={"neural": True, "similarity": float(similarity)},
            )
        except Exception as exc:
            logger.debug("neural retrieval skipped: %s", exc)
            return None

    @staticmethod
    def _closest_taught_pair(message: str, pairs: List[Any]) -> Tuple[float, Optional[str]]:
        """The taught pair closest to the message (the encoder's cosine).

        The same *contact* the neural bridge uses: the encoder puts the
        message and the taught question in the same space, so a taught
        exchange can be recalled by meaning, not by keyword.
        """
        try:
            import numpy as np
            from ai.unified_engine.semantic_qa import _features

            query = np.asarray(_features(message or ""), dtype=np.float32)
            query_norm = float(np.linalg.norm(query)) or 1.0
            best_score = 0.0
            best_answer: Optional[str] = None
            for pair in pairs:
                try:
                    question, answer = pair[0], pair[1]
                except (TypeError, IndexError):
                    continue
                vector = np.asarray(_features(str(question)), dtype=np.float32)
                norm = float(np.linalg.norm(vector)) or 1.0
                if vector.shape != query.shape:
                    continue
                score = float(query @ vector) / (query_norm * norm)
                if score > best_score:
                    best_score = score
                    best_answer = str(answer)
            return best_score, best_answer
        except Exception as exc:
            logger.debug("taught-pair lookup failed: %s", exc)
            return 0.0, None

    def _is_repetitive_request(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> bool:
        """True when the same answer twice is the *right* answer.

        Writing code, computing, defining, looking up: the answer is
        determined, so repeating it is correct — that is determinism, not a
        canned line. The variety rule applies to the *feeling* answers.
        """
        try:
            if self._is_factual_query(user_message, context or {}):
                return True
        except Exception:
            logger.debug("ignored Exception (best-effort path)", exc_info=True)
        text = (user_message or "").lower()
        return bool(
            re.search(
                r"寫|做|產生|生成|幫我|再寫|再給|重新|一樣的|同樣的|"
                r"write|generate|code|same|again|repeat|compute|calculate",
                text,
                re.IGNORECASE,
            )
        )

    def _alternative_template(self, selection: Dict[str, Any], recent: set) -> str:
        """Another template of the same category that the conversation has not used."""
        try:
            from ai.memory.template_library import get_template_library

            library = get_template_library()
            template_id = selection.get("template_id")
            template = None
            if template_id:
                template = getattr(library, "_templates", {}).get(template_id)
            category = getattr(template, "category", None)
            for candidate in getattr(library, "_templates", {}).values():
                content = str(getattr(candidate, "content", "") or "").strip()
                if not content or content in recent:
                    continue
                if category is not None and getattr(candidate, "category", None) != category:
                    continue
                return content
        except Exception as exc:
            logger.debug("alternative template lookup skipped: %s", exc)
        return ""

    @staticmethod
    def _recent_answers(context: Optional[Dict[str, Any]]) -> set:
        """The answers the conversation just used (the anti-repeat memory)."""
        try:
            history = (context or {}).get("history") or []
            return {
                str(entry.get("content") or "").strip()
                for entry in history[-20:]
                if isinstance(entry, dict) and entry.get("role") == "assistant"
            } - {""}
        except Exception:
            return set()

    async def _fb_claim_reasoning(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 0.6: an assertion with its condition and its exception.

        "X 這句話對嗎？" is a *claim* question: the honest answer states the
        fact **with its condition** and **names the exception** (the
        "most correct" shape). The claim library is the knowledge asset
        (ai/reasoning/claims.yaml); a claim it does not know is left to the
        honest refusal.
        """
        try:
            from ai.reasoning.claims import answer_claim_question

            text = answer_claim_question(user_message)
        except Exception as exc:
            logger.debug("claim reasoning failed: %s", exc)
            return None
        if not text:
            return None
        started = time.time()
        response_time = (time.time() - started) * 1000
        self._update_stats(response_time)
        return LLMResponse(
            text=text,
            backend="claim-reasoning",
            model="claim-library",
            confidence=0.8,
            response_time_ms=response_time,
            metadata={"fallback": True, "tier": "claim"},
        )

    async def _fb_honest_refusal(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 1.5/1.6: Questions get an honest "don't know"; task-shaped
        inputs that survived everything get an honest "can't do" — never
        small-talk. looks_like_question only covers questions, so imperative
        tasks ("寫Unity腳本", "講講量子力學") fell to Tier 2/3 rambles
        instead (live 2026-10-10). Chit-chat types keep Tier 2/3.
        文案按查詢語言切換（2026-10-19：英文問句離線不再收到中文拒答）。"""
        lang = detect_response_language(user_message)
        # Translation is task-shaped even when phrased as a question
        # ("我愛你英文怎麼說？"): an honest can't-do beats a random template
        # or a bare "I don't know".
        _is_translation = bool(_TRANSLATION_REQUEST_RE.search(user_message or ""))
        if looks_like_question and not _is_translation:
            self._record_abstain("honest-no-answer")
            return LLMResponse(
                text=_HONEST_NO_ANSWER.get(lang, _HONEST_NO_ANSWER["en"]).format(
                    name=context.get("user_name") or ("你" if lang == "zh" else "You")
                ),
                backend="local-fallback",
                model="honest-no-answer",
                confidence=0.4,
                metadata={
                    "fallback": True,
                    "tier": "honest",
                    "language": lang,
                    "abstain": {
                        "v": ABSTAIN_ENVELOPE_VERSION,
                        "reason": "no_answer",
                        "language": lang,
                        "tier": "honest",
                    },
                },
            )
        _task_types = frozenset(
            {
                "code",
                "execute",
                "file",
                "task",
                "system",
                "knowledge",
                "creative",
                "logic",
                "search",
                "vision",
                "audio",
                "civil",
                "command",
                "math",
            }
        )
        _qtype = self._query_type(user_message, context)
        if _qtype in _task_types or _is_translation:
            _backends = getattr(self, "backends", None) or {}
            _has_llm = any(getattr(_bt, "value", str(_bt)) != "unified" for _bt in _backends)
            _why_key = f"{lang}_{'llm' if _has_llm else 'no_llm'}"
            self._record_abstain("honest-cannot-do")
            return LLMResponse(
                text=_HONEST_CANNOT_DO.get(lang, _HONEST_CANNOT_DO["en"]).format(
                    name=context.get("user_name") or ("你" if lang == "zh" else "You"),
                    why=_HONEST_CANNOT_DO_WHY.get(_why_key, _HONEST_CANNOT_DO_WHY["en_llm"]),
                ),
                backend="local-fallback",
                model="honest-cannot-do",
                confidence=0.4,
                metadata={
                    "fallback": True,
                    "tier": "honest-task",
                    "language": lang,
                    "abstain": {
                        "v": ABSTAIN_ENVELOPE_VERSION,
                        "reason": "cannot_do",
                        "language": lang,
                        "tier": "honest-task",
                    },
                },
            )
        return None

    def _record_abstain(self, kind: str) -> None:
        counts = getattr(self, "_abstain_counts", None)
        if counts is None:
            counts = {"honest-no-answer": 0, "honest-cannot-do": 0}
            self._abstain_counts = counts
        counts[kind] = counts.get(kind, 0) + 1
        # 閉環分母：棄權本體在建立時自記 True（served 回合由
        # record_served_turn 從 chat 回饋路徑補 False）。
        recent = getattr(self, "_abstain_recent", None)
        if recent is None:
            recent = deque(maxlen=20)
            self._abstain_recent = recent
        recent.append(True)
        state_store.emit_event(
            "llm.abstained",
            {"kind": kind, "total": counts.get(kind, 0)},
        )

    def record_served_turn(self) -> None:
        """記錄一次「正常送出」的回合（非棄權）——abstain 閉環的分母。

        棄權本體（Tier 1.5/1.6）已在 _record_abstain 建立時自記；chat 回饋
        路徑對非棄權回答呼叫此方法填補分母，get_abstain_routing() 聚合給
        abstain_voter（PriorityNegotiator）。Lazy-init：bare 執行個體
        （未跑 __init__ 的跨檔測試雙體）不炸。
        """
        recent = getattr(self, "_abstain_recent", None)
        if recent is None:
            recent = deque(maxlen=20)
            self._abstain_recent = recent
        recent.append(False)

    def get_abstain_routing(self) -> Optional[Dict[str, Any]]:
        """近期棄權率快照（abstain_voter 用）；無樣本時 None。

        樣本不足的門檻（ABSTAIN_MIN_TURNS）在 voter 端——快照只聚合事實。
        """
        recent = getattr(self, "_abstain_recent", None)
        if not recent:
            return None
        n = len(recent)
        abstains = sum(1 for a in recent if a)
        return {
            "recent_abstain_rate": round(abstains / n, 3),
            "sample_count": n,
            "abstains": abstains,
        }

    def get_abstain_stats(self) -> Dict[str, int]:
        """棄權遙測：honest 拒答/拒做次數（離線診斷與閉環回饋用）。"""
        counts = getattr(self, "_abstain_counts", None)
        if counts is None:
            return {"honest-no-answer": 0, "honest-cannot-do": 0}
        return dict(counts)

    async def _fb_neuro_blender(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> Optional[LLMResponse]:
        """Tier 2: NeuroBlender (smalltalk only — never for negative emotion).

        The composed reply must be **about what the user said**: a generic
        composition that shares nothing with the message is worse than the
        honest "I don't know", so the relevance bar decides which of the two
        the user gets.
        """
        try:
            if self._is_factual_query(user_message, context or {}):
                # A factual question ("量子糾纏是什麼？") is not small talk:
                # the composed line would be a generic non-answer, so the
                # honest refusal is the better answer.
                return None
            result = await self._try_neuro_blender(user_message, context)
            if result:
                if not self._reply_is_relevant(user_message, result.text):
                    logger.debug("NeuroBlender reply was not relevant; staying honest")
                    return None
                return result
        except Exception as e:
            logger.warning("NeuroBlender fallback failed: %s", e, exc_info=True)
        return None

    @staticmethod
    def _reply_is_relevant(user_message: str, reply: str) -> bool:
        """True when the reply shares content with what the user said.

        Chinese: the shared characters (the function words do not count).
        English: the shared words of three letters or more.
        """
        import re as _rel_re

        message = (user_message or "").strip()
        text = (reply or "").strip()
        if not text:
            return False

        def bigrams(value: str) -> set:
            chars = [c for c in _rel_re.findall(r"[\u4e00-\u9fff]", value)]
            return {"".join(chars[i : i + 2]) for i in range(len(chars) - 1)}

        # A single shared character is noise ("量子糾纏是什麼？" vs a generic
        # line can share one character); a shared two-character word is real.
        if bigrams(message) & bigrams(text):
            return True
        msg_words = {w.lower() for w in _rel_re.findall(r"[A-Za-z]{3,}", message)}
        reply_words = {w.lower() for w in _rel_re.findall(r"[A-Za-z]{3,}", text)}
        return bool(msg_words & reply_words)

    async def _fb_pure_template(
        self, user_message: str, context: Dict[str, Any], looks_like_question: bool
    ) -> LLMResponse:
        """Tier 3: pure template (always returns — template-engine or error)."""
        try:
            from ai.memory.memory_template import ResponseCategory
            from ai.memory.template_library import get_template_library

            library = get_template_library()
            emotion = context.get("bio_state", {}).get("dominant_emotion", "neutral").lower()
            category_map = {
                "happy": ResponseCategory.SMALL_TALK,
                "sad": ResponseCategory.SUPPORT,
                "angry": ResponseCategory.CASUAL,
                "neutral": ResponseCategory.SMALL_TALK,
                "calm": ResponseCategory.SMALL_TALK,
                "fear": ResponseCategory.SUPPORT,
                "surprise": ResponseCategory.CURIOSITY,
            }
            target_category = self._emotion_support_override(
                category_map.get(emotion, ResponseCategory.SMALL_TALK)
            )
            templates = library.get_by_category(target_category)
            if not templates:
                templates = library.get_by_category(ResponseCategory.SMALL_TALK)
            _lang = detect_response_language(user_message)
            if templates:
                template = random.choice(templates)
                text = template.content.replace("{user_name}", context.get("user_name", "朋友"))
            else:
                text = _OFFLINE_TEMPLATE_TEXT.get(_lang, _OFFLINE_TEMPLATE_TEXT["en"])
            return LLMResponse(
                text=text,
                backend="local-fallback",
                model="template-engine",
                confidence=0.5,
                metadata={"fallback": True},
            )
        except Exception as e:
            logger.error(f"Ultimate fallback failure: {e}", exc_info=True)
            return LLMResponse(
                text=_OFFLINE_ERROR_TEXT.get(
                    detect_response_language(user_message), _OFFLINE_ERROR_TEXT["en"]
                ),
                backend="error",
                model="error",
                confidence=0.0,
                error=safe_error(e),
            )

    @staticmethod
    def _emotion_support_override(target_category: Any) -> Any:
        """EmotionSystem temporal awareness: sustained negative → force SUPPORT;
        declining trend → prefer empathy over casual."""
        try:
            from ai.memory.memory_template import ResponseCategory
            from core.backbone import get_backbone

            # 方法非屬性：必須調用（R35 真 bug——缺括號致死分支恆走 except）。
            _es = get_backbone().emotion()
            if _es is not None:
                if _es._sustained_negative_counter >= 3:
                    return ResponseCategory.SUPPORT
                if _es._feedback_history and len(_es._feedback_history) >= 2:
                    _recent = list(_es._feedback_history)
                    if _recent[-1].get("engagement_ratio", 1.0) < _recent[0].get(
                        "engagement_ratio", 1.0
                    ):
                        return ResponseCategory.SUPPORT
        except Exception:
            # R35 lived under this pass: a dead branch here silently drops
            # the SUPPORT override and a negatively-engaged user keeps
            # getting generic templates with no signal.
            logger.warning("Emotion->SUPPORT routing override failed", exc_info=True)
        return target_category

    # ── NeuroBlender fallback helper ──────────────────────────────────────

    _neuro_vocab_instance: Optional[Tuple[Any, Any]] = None

    async def _try_neuro_blender(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        """尝试使用 NeuroBlender 合成回复"""
        # Lazy initialize NeuroVocabulary from TemplateLibrary
        if self.__class__._neuro_vocab_instance is None:
            from ai.memory.template_library import get_template_library
            from ai.response.composer import NeuroBlender, NeuroVocabulary

            vocab = NeuroVocabulary()
            library = get_template_library()
            count = vocab.decompose_from_templates(library)
            logger.info(f"[NeuroBlender] Decomposed {count} fragments from TemplateLibrary")

            # Try loading config fragments
            from core.config_loader import get_angela_config

            cfg = get_angela_config()
            neuro_cfg = cfg.get_authority("angela_core", {}).get("neuro_fragments", [])
            if neuro_cfg:
                vocab.load_from_config(neuro_cfg)
                logger.info(f"[NeuroBlender] Loaded {len(neuro_cfg)} config fragments")

            self.__class__._neuro_vocab_instance = (vocab, NeuroBlender(vocab))

        instance = self.__class__._neuro_vocab_instance
        if instance is None:
            raise RuntimeError("NeuroBlender initialization failed")
        vocab, blender = instance

        # Build state_dict from context with dynamic values
        bio = context.get("bio_state", {})
        axes = context.get("state_for_llm", {}).get("axes", {})
        state_dict = {
            "alpha": {
                "energy": axes.get("alpha", {})
                .get("values", {})
                .get("energy", 0.6 - 0.3 * bio.get("stress_level", 0.0))
            },
            "beta": {"curiosity": axes.get("beta", {}).get("values", {}).get("curiosity", 0.5)},
            "gamma": {
                "valence": axes.get("gamma", {})
                .get("values", {})
                .get("valence", bio.get("valence", 0.0))
            },
            "delta": {"intimacy": axes.get("delta", {}).get("values", {}).get("intimacy", 0.4)},
            "epsilon": {
                "precision": axes.get("epsilon", {}).get("values", {}).get("precision", 0.4)
            },
            "zeta": {
                "temporal_coherence": axes.get("zeta", {})
                .get("values", {})
                .get("temporal_coherence", 0.5)
            },
            "theta": {"novelty": axes.get("theta", {}).get("values", {}).get("novelty", 0.3)},
            "eta": {
                "execution_count": axes.get("eta", {}).get("values", {}).get("execution_count", 0.5)
            },
        }

        # Build intent_vec from QueryClassifier (AI-driven) instead of hardcoded keywords
        intent_vec: Dict[str, float] = {"casual": 0.5}
        emotion = bio.get("dominant_emotion", "").lower()
        if emotion in ("sad", "fear", "angry"):
            intent_vec["support"] = 0.7
        if emotion in ("happy", "surprise"):
            intent_vec["excited"] = 0.6
        try:
            _type_to_intent = {
                "math": ("math", 0.8),
                "logic": ("math", 0.6),
                "code": ("code", 0.8),
                "creative": ("creative", 0.7),
                "knowledge": ("knowledge", 0.7),
                "opinion": ("casual", 0.6),
                "command": ("command", 0.7),
                "file": ("command", 0.7),
                "search": ("search", 0.7),
                "greeting": ("casual", 0.9),
                "reflex": ("casual", 0.8),
            }
            _qtype = self._query_type(user_message, context)
            if _qtype in _type_to_intent:
                _key, _base = _type_to_intent[_qtype]
                intent_vec[_key] = max(_base * 0.8, intent_vec.get(_key, 0.0))
        except Exception as exc:
            logger.debug("QueryClassifier intent_vec fallback: %s", exc)

        empathy_valence = bio.get("valence", 0.0)
        user_name = context.get("user_name", "朋友")

        result = blender.synthesize(
            state_dict=state_dict,
            intent_vec=intent_vec,
            empathy_valence=empathy_valence,
            user_name=user_name,
            user_message=user_message,
        )

        return LLMResponse(
            text=result.text,
            backend="local-fallback",
            model="neuro-blender",
            confidence=result.confidence,
            metadata={"fallback": True, "neuro_blend": True, "fragments": result.fragments_used},
        )

    # ========== 记忆增强系统 - 辅助方法 ==========

    def _inject_negotiator_signals(self, context: Dict[str, Any]) -> None:
        """Inject the AL snapshot + MetaController calibration into context
        for PriorityNegotiator.
        """
        # Each signal is injected by its own helper: one broken source must
        # not take the others down with it.
        self._inject_al_state(context)
        self._inject_meta_calibration(context)
        self._inject_abstain_routing(context)

    def _inject_al_state(self, context: Dict[str, Any]) -> None:
        """Inject the single AL snapshot (contract §9 exchange quantity).

        Phase 3 item 3: the AL-sourced voters (heartbeat health, DLI life
        cycle state) read this one dict instead of the router reaching into
        AL internals one getter at a time. No key (snapshot unavailable) →
        those voters abstain (D11: unobserved never votes).
        """
        try:
            from core.life.al_state import get_al_state

            context["al_state"] = get_al_state().as_dict()
        except Exception:
            logger.warning("AL snapshot unavailable", exc_info=True)

    def _inject_meta_calibration(self, context: Dict[str, Any]) -> None:
        """Inject MetaController calibration into context for PriorityNegotiator."""
        if self.meta_controller is None:
            return
        try:
            adj = self.meta_controller.get_weighted_adjustment()
            context["meta_calibration"] = {"weighted_adjustment": adj}
        except Exception:
            logger.warning("MetaController calibration unavailable", exc_info=True)

    def _inject_abstain_routing(self, context: Dict[str, Any]) -> None:
        """Inject the recent abstain rate for abstain_voter.

        The loop: a high recent abstain rate votes for conservative routing
        until it recovers.
        """
        try:
            ar = self.get_abstain_routing()
            if ar is not None:
                context["abstain_routing"] = ar
        except Exception:
            logger.warning("Abstain routing snapshot unavailable", exc_info=True)

    async def _auto_select_generation(
        self,
        user_message: str,
        context: Dict[str, Any],
        gen_timeout,
        gen_temperature,
        gen_max_tokens,
    ):
        """AutoSelector dynamic decision.

        Returns (timeout, temperature, max_tokens, need_fallback); the
        neuroblender budget signal sets need_fallback=True with unchanged
        params (caller then returns the canned fallback response).
        """
        if self.auto_selector is None:  # call-site already guards; defensive
            return gen_timeout, gen_temperature, gen_max_tokens, False
        try:
            ctx = {
                "intent": context.get("intent", "general"),
                "complexity": context.get("complexity", 0.5),
                "user_message": user_message,
                "energy": context.get("energy"),
            }
            auto_result = await self.auto_selector.decide(context=ctx)

            if auto_result.backend.value == "neuroblender":
                logger.info("[auto] 預算不足，使用 NeuroBlender 降級")
                return gen_timeout, gen_temperature, gen_max_tokens, True

            if auto_result.backend.value != (
                self.active_backend_type.value if self.active_backend_type else ""
            ):
                backend_map = {
                    "ollama": LLMBackend.OLLAMA,
                    "llamacpp": LLMBackend.LLAMA_CPP,
                    "openai": LLMBackend.OPENAI,
                    "anthropic": LLMBackend.ANTHROPIC,
                    "google": LLMBackend.GOOGLE,
                }
                mapped = backend_map.get(auto_result.backend.value)
                if mapped and mapped in self.backends:
                    prev = self.active_backend_type.value if self.active_backend_type else "none"
                    self.active_backend = self.backends[mapped]
                    self.active_backend_type = mapped
                    logger.info(f"[auto] 切換後端: {prev} → {mapped.value}")

            return (
                auto_result.time_budget_ms / 1000.0,
                auto_result.temperature,
                auto_result.max_tokens,
                False,
            )
        except Exception as e:
            logger.warning(f"[auto] 動態決策失敗: {e}，使用默認參數", exc_info=True)
            return gen_timeout, gen_temperature, gen_max_tokens, False

    def _apply_negotiator_bias(self, decision, gen_temperature, gen_max_tokens):
        """PriorityNegotiator: weighted fusion replaces hardcoded priority chain.
        Each voter (lifecycle, emotional, intent, angela_emotion, causal)
        votes for routing_mode/response_style with confidence weight.
        Categorical fields use weighted plurality; numeric fields use weighted averaging.
        """
        routing_mode = decision.get("routing_mode")
        if routing_mode == "conservative":
            gen_temperature = max(0.1, gen_temperature - 0.3)
            gen_max_tokens = min(gen_max_tokens, 384)
        elif routing_mode == "exploratory":
            gen_temperature = min(1.5, gen_temperature + 0.3)
            gen_max_tokens = max(gen_max_tokens, 768)

        temp_bias = decision.get("temperature_bias", 0.0)
        tokens_bias = decision.get("tokens_bias", 0)
        if abs(temp_bias) > 0.001 or tokens_bias != 0:
            gen_temperature = max(0.1, min(1.5, gen_temperature + temp_bias))
            gen_max_tokens = max(128, min(1024, gen_max_tokens + tokens_bias))
            logger.debug(
                f"[causal_routing] Applied temp_bias={temp_bias:+.3f}, "
                f"tokens_bias={tokens_bias:+d} → "
                f"temperature={gen_temperature:.2f}, max_tokens={gen_max_tokens}"
            )
        return routing_mode, gen_temperature, gen_max_tokens

    async def _prepare_generation_context(
        self, user_message: str, context: Dict[str, Any]
    ) -> Tuple[Optional[LLMResponse], GenerationParams]:
        defaults = _get_llm_config("defaults", {})
        # backend.timeout 必須是正數才採用；非數值/非正值（設定檔型別錯誤、mock 物件等）
        # 回退到預設值，否則 AsyncMock 之類會流進 wait_for 造成 TypeError 與孤兒協程
        _backend_timeout = getattr(self.active_backend, "timeout", None)
        gen_timeout = (
            _backend_timeout
            if isinstance(_backend_timeout, (int, float))
            and not isinstance(_backend_timeout, bool)
            and _backend_timeout > 0
            else defaults.get("timeout_default", 30.0)
        )
        gen_temperature = defaults.get("temperature", 0.7)
        gen_max_tokens = defaults.get("max_tokens", 512)

        # Inject the AL snapshot + MetaController calibration
        self._inject_negotiator_signals(context)

        if self.llm_mode == "auto" and self.auto_selector is not None:
            gen_timeout, gen_temperature, gen_max_tokens, need_fallback = (
                await self._auto_select_generation(
                    user_message, context, gen_timeout, gen_temperature, gen_max_tokens
                )
            )
            if need_fallback:
                params = GenerationParams(gen_timeout, gen_temperature, gen_max_tokens)
                return await self._fallback_response(user_message, context), params

        decision = _negotiator.resolve(context)
        routing_mode, gen_temperature, gen_max_tokens = self._apply_negotiator_bias(
            decision, gen_temperature, gen_max_tokens
        )

        state_store.emit_event(
            "routing.context_prepared",
            {
                "routing_mode": routing_mode,
                "temperature": round(gen_temperature, 2),
                "max_tokens": gen_max_tokens,
                "resolved_by": decision.get("resolved_by"),
                "voter_contributions": decision.get("voter_contributions"),
            },
        )
        # Store actual routing_mode for post-generation feedback loop
        context["_actual_routing_mode"] = routing_mode
        return None, GenerationParams(gen_timeout, gen_temperature, gen_max_tokens)

    async def _upgrade_digested_context(
        self, messages: List[Dict[str, str]], context: Dict[str, Any]
    ) -> None:
        if not (context.get("llm_context_digest") is True or context.get("force_llm") is True):
            return
        try:
            from services.llm.context_scheduler import get_context_scheduler

            conversation_id = str(
                context.get("conversation_id") or context.get("session_id") or "default"
            )
            scheduler = get_context_scheduler()
            for message in messages:
                content = str(message.get("content", ""))
                if "[Digested Context]" not in content:
                    continue
                digest = await scheduler.digest_with_llm(content, conversation_id, llm_service=self)
                if digest:
                    message["content"] = f"[Digested Context — LLM]\n{digest}"
        except Exception as exc:
            logger.debug("LLM context digest upgrade skipped: %s", exc)

    # Query types cheap enough for the small executor model (fast replies;
    # anything else stays on the thinker). Slice of Phase 3 dual-model.
    _LIGHT_QUERY_TYPES = frozenset({"greeting", "reflex"})

    async def _refresh_qwen_health(self, qwen_type: Any) -> bool:
        """Refresh the cached qwen health bit at most once per 60s; never blocks."""
        now = time.time()
        if now - getattr(self, "_qwen_last_check", 0.0) > 60.0:
            self._qwen_last_check = now
            try:
                self._qwen_healthy = await self._submit_waiting(
                    self.backends[qwen_type].check_health(),
                    timeout=timeout_value("llm.health_check", 5.0),
                    label="health:llamacpp-qwen",
                )
            except Exception:
                self._qwen_healthy = False
        return bool(getattr(self, "_qwen_healthy", False))

    async def _select_light_backend(
        self, user_message: str, context: Optional[Dict[str, Any]] = None
    ) -> tuple:
        """Return (backend, backend_type) for simple chitchat when the executor
        slot is registered and recently healthy; else (None, None) to keep the
        active (thinker) backend. Health is cached 60s; never blocks requests.
        """
        try:
            qwen_type = LLMBackend.LLAMA_CPP_QWEN
        except Exception:
            return None, None
        if qwen_type not in getattr(self, "backends", {}):
            return None, None
        qtype = self._query_type(user_message, context)
        if not qtype:
            return None, None
        if qtype not in self._LIGHT_QUERY_TYPES:
            return None, None
        # Greetings carrying a question ("hi, what is X") still need the
        # thinker: length doesn't decide, question markers do.
        import re as _re_light

        if _re_light.search(
            r"[?？]|what|who|when|where|why|how|which|什麼|什么|多少|幾點|几点|怎麼|怎么|如何|嗎|吗|呢|多少|是否|能否",
            user_message,
            _re_light.IGNORECASE,
        ):
            return None, None
        if not await self._refresh_qwen_health(qwen_type):
            return None, None
        return self.backends[qwen_type], qwen_type

    def _resolve_forced_backend(self, slot: Any) -> Tuple[Any, Any]:
        """Resolve a role's forced backend slot to ``(backend, backend_type)``.

        Exact token match only — the same rule as fallback pass 1 — so a
        ``llamacpp-qwen`` slot never degrades onto the base ``llamacpp`` model
        when both are registered. An unknown slot is not fatal: we log and let
        normal selection run, because a deleted model must not brick chat.
        """
        if not slot:
            return None, None
        token = self._backend_token(slot)
        for backend_type, backend in list(getattr(self, "backends", {}).items()):
            if self._backend_token(getattr(backend_type, "value", backend_type)) == token:
                return backend, backend_type
        logger.warning("Role slot %r is not a registered backend; using normal selection", slot)
        return None, None

    async def _choose_backend(self, user_message: str, context: Dict[str, Any]) -> Tuple[Any, Any]:
        """Pick the backend for this turn: forced role slot first, light model second."""
        forced_backend, forced_type = self._resolve_forced_backend(
            context.get("_force_backend_slot")
        )
        if forced_backend is not None:
            logger.info("Role slot: forced backend %s", getattr(forced_type, "value", forced_type))
            return forced_backend, forced_type

        light_backend, light_type = await self._select_light_backend(user_message, context)
        if light_backend is not None:
            logger.info("Dual-model: simple query → executor (qwen)")
        return light_backend, light_type

    @staticmethod
    def _stamp_role_metadata(response: Any, context: Dict[str, Any]) -> None:
        """Tag the response with the playable role id (additive ``metadata`` key)."""
        role_id = context.get("_role_id")
        metadata = getattr(response, "metadata", None)
        if role_id and isinstance(metadata, dict):
            metadata.setdefault("role_id", role_id)

    async def _call_llm_backend(
        self, user_message: str, context: Dict[str, Any], params: GenerationParams
    ) -> LLMResponse:
        context["_completion_token_reserve"] = params.max_tokens
        messages = self._construct_angela_prompt(user_message, context)
        await self._upgrade_digested_context(messages, context)
        _enforce_prompt_budget(messages, context)

        light_backend, light_type = await self._choose_backend(user_message, context)

        async def _do_call() -> Optional[LLMResponse]:
            backend = light_backend if light_backend is not None else self.active_backend
            if backend is None:
                raise RuntimeError("No LLM backend available")
            backend_type = (
                light_type
                if light_backend is not None
                else getattr(self, "active_backend_type", None)
            )
            context["_used_backend_type"] = backend_type
            label = f"llm:{backend_type.value if backend_type else 'gen'}"
            stream_cb = context.get("_stream_callback")
            call_timeout = params.timeout
            if stream_cb is not None:
                # Streaming: tokens arrive progressively; the total wall must
                # cover slow CPU inference (HTTP 60s wall is what SSE avoids).
                call_timeout = max(float(call_timeout or 0), 600.0)
            return await self._submit_backend_call(
                backend,
                prompt=messages[-1]["content"],
                messages=messages,
                temperature=params.temperature,
                max_tokens=params.max_tokens,
                timeout=call_timeout,
                label=label,
                **({"stream_callback": stream_cb} if stream_cb is not None else {}),
            )

        backend_type = getattr(self, "active_backend_type", None)
        label = f"{backend_type.value if backend_type else 'gen'}"
        return await _call_with_retry(_do_call, label=label)

    async def _post_process_response(
        self, response: LLMResponse, user_message: str, context: Dict[str, Any], start_time: float
    ) -> LLMResponse:
        _has_text = bool((getattr(response, "text", None) or "").strip())
        self._stamp_role_metadata(response, context)
        backend_type = self.active_backend_type
        if (
            self.llm_mode == "auto"
            and self.auto_selector is not None
            and AutoDecision is not None
            and backend_type is not None
        ):
            elapsed = (time.time() - start_time) * 1000
            self.auto_selector.record_result(
                AutoDecision(backend=AutoBackendChoice(backend_type.value)),
                actual_ms=elapsed,
                success=not response.error and _has_text,
            )

        if response.error or not _has_text:
            # A backend may return text="" WITHOUT an error flag (ollama empty
            # stream, ED3N no-match).  Treat empty as a failure so the fallback
            # chain / _fallback_response still produces a user-facing answer
            # instead of handing an empty string to the chat route.
            if response.error:
                logger.warning(f"LLM 回應錯誤: {response.error}")
            else:
                logger.warning("LLM 回應為空，觸發 fallback")
            # Resilience: a backend that just failed gets one health probe; if
            # it is down it is demoted now (not left active forever failing
            # every request). Revive re-adds it when healthy again.
            try:
                await self._demote_unhealthy_active(context)
            except Exception as exc:
                logger.debug("Backend demote skipped: %s", exc)
            if self._angela_fallback_chain:
                return await self._try_fallback_chain(
                    user_message, context, self._angela_fallback_chain
                )
            return await self._fallback_response(user_message, context)

        return response

    async def _handle_generation_timeout(self, context, gen_params, start_time) -> None:
        """Record timeout learning + demote unhealthy backend + auto-selector fail."""
        self._record_route_learning(context, "timeout", gen_params.timeout * 1000)
        try:
            await self._demote_unhealthy_active(context)
        except Exception as exc:
            logger.debug("Backend demote on timeout skipped: %s", exc)
        if (
            self.llm_mode == "auto"
            and self.auto_selector is not None
            and AutoDecision is not None
            and self.active_backend_type is not None
        ):
            elapsed = (time.time() - start_time) * 1000
            self.auto_selector.record_result(
                AutoDecision(backend=AutoBackendChoice(self.active_backend_type.value)),
                actual_ms=elapsed,
                success=False,
            )

    async def _fallback_after_failure(
        self, user_message: str, context: Dict[str, Any]
    ) -> LLMResponse:
        """Angela fallback chain when configured, else the canned fallback."""
        if self._angela_fallback_chain:
            return await self._try_fallback_chain(
                user_message, context, self._angela_fallback_chain
            )
        return await self._fallback_response(user_message, context)

    async def _generate_with_llm(self, user_message: str, context: Dict[str, Any]) -> LLMResponse:
        start_time = time.time()

        # Late-starting LLM servers (pruned at boot) get one throttled
        # re-probe per minute on the live path — no restart needed.
        try:
            await self._maybe_revive_backends()
        except Exception as exc:
            logger.debug("Backend revive skipped: %s", exc)

        early, gen_params = await self._prepare_generation_context(user_message, context)
        if early is not None:
            return early

        # unified+LLM fusion: when a cloud/LLM backend is available AND the
        # query is open-domain (beyond math/logic/QA/reflex), delegate to it
        # carrying unified's rich context (emotion/state/causal). Unified
        # keeps everything it is good at; LLM covers what n-grams cannot.
        cloud_resp = await self._maybe_cloud_fusion(user_message, context, gen_params)
        if cloud_resp is not None:
            return await self._post_process_response(cloud_resp, user_message, context, start_time)

        try:
            response = await self._call_llm_backend(user_message, context, gen_params)
            return await self._post_process_response(response, user_message, context, start_time)

        except asyncio.TimeoutError:
            logger.warning("LLM generation timeout", exc_info=True)
            await self._handle_generation_timeout(context, gen_params, start_time)
            return await self._fallback_after_failure(user_message, context)
        except Exception as e:
            logger.error(f"LLM generation error: {e}", exc_info=True)
            self._record_route_learning(context, "error", 0.0)
            return await self._fallback_after_failure(user_message, context)

    @staticmethod
    def _backend_token(value: Any) -> str:
        """Separator-insensitive token for a backend config id or enum value.

        Config ids carry separators (``llamacpp-local``, ``ollama-llama3``)
        while enum values do not (``llamacpp``, ``ollama``), so a plain
        substring test never matched the configured fallback chain and Angela
        answered "I can't do that" while healthy local models sat idle.
        """
        return re.sub(r"[^a-z0-9]", "", str(value).lower())

    @staticmethod
    def _plan_dedup(bt: Any, planned: set, ordered: List[Any]) -> None:
        """Append bt once (dedup across all three planning passes)."""
        if bt in planned:
            return
        planned.add(bt)
        ordered.append(bt)

    def _plan_exact_pass(
        self, available: List[Any], chain: List[str], planned: set, ordered: List[Any]
    ) -> List[str]:
        """Pass 1 (exact): whole-chain token map, authoritative before prefix pass."""
        by_token: Dict[str, Any] = {}
        for bt in available:
            token = self._backend_token(getattr(bt, "value", bt))
            if token:
                by_token.setdefault(token, bt)

        unresolved: List[str] = []
        for backend_name in chain:
            token = self._backend_token(backend_name)
            match = by_token.get(token)
            if match is not None:
                self._plan_dedup(match, planned, ordered)
            else:
                unresolved.append(backend_name)
        return unresolved

    def _plan_prefix_pass(
        self, unresolved: List[str], available: List[Any], planned: set, ordered: List[Any]
    ) -> None:
        """Pass 2 (prefix): vendor/model labels resolve to matching backends."""
        for backend_name in unresolved:
            token = self._backend_token(backend_name)
            if not token:
                continue
            for bt in available:
                bt_token = self._backend_token(getattr(bt, "value", bt))
                if bt_token and token.startswith(bt_token):
                    self._plan_dedup(bt, planned, ordered)
                    break

    def _plan_fallback_backends(self, chain: List[str], exclude: Any = None) -> List[Any]:
        """Backend types to try, in order, for the given configured chain.

        Three passes:

        1. **Exact** — ``llamacpp-qwen`` resolves to ``LLAMA_CPP_QWEN``.  This
           pass runs first for the whole chain so a configured slot never
           cross-matches its sibling (``llamacpp-qwen`` must not fall onto
           ``LLAMA_CPP`` when the qwen slot exists).
        2. **Prefix** — ids that carry a vendor/model label
           (``llamacpp-local`` → ``llamacpp``, ``google-gemini`` → ``google``)
           resolve to the matching backend.  Only reached for names that had no
           exact match, which is what keeps pass 1 authoritative.
        3. **Every other registered backend** — chains are written against the
           full catalogue, so they routinely name backends this deployment
           disabled (ollama, anthropic, google under ``deployment.mode=local``).
           Without this pass a single backend hiccup degraded all the way to a
           refusal even though another healthy model was registered.

        ``exclude`` is the backend that just failed and must not be retried.
        """
        available = [bt for bt in list(self.backends) if bt is not exclude]

        ordered: List[Any] = []
        planned: set = set()

        unresolved = self._plan_exact_pass(available, chain, planned, ordered)
        self._plan_prefix_pass(unresolved, available, planned, ordered)

        # Pass 3: every other registered backend (chains name disabled ones).
        for bt in available:
            self._plan_dedup(bt, planned, ordered)
        return ordered

    async def _try_fallback_chain(
        self, user_message: str, context: Dict[str, Any], chain: List[str]
    ) -> LLMResponse:
        """嘗試降級鏈中的後端"""
        # The configured fallback_chain is a DICT mapping backend -> fallbacks
        # (ed3n-v1: [garden-1g, ollama-llama3], ...).  Flatten all of its
        # values into one ordered, deduped list so iterating it reaches the
        # actual fallback backends (garden-1g etc.) instead of the dict keys
        # (which would retry the just-failed backend and never reach garden).
        if isinstance(chain, dict):
            flattened: List[str] = []
            seen_names: set = set()
            for value in chain.values():
                entries = [value] if isinstance(value, str) else list(value)
                for entry in entries:
                    if entry not in seen_names:
                        seen_names.add(entry)
                        flattened.append(entry)
            chain = flattened

        # The backend that just failed must not be retried in this pass.
        failed_type = context.get("_used_backend_type") or getattr(
            self, "active_backend_type", None
        )
        ordered = self._plan_fallback_backends(chain, exclude=failed_type)

        for btype in ordered:
            bobj = self.backends.get(btype)
            if bobj is None:
                continue
            try:
                full_prompt = self._construct_angela_prompt(user_message, context)
                response = await self._submit_backend_call(
                    bobj,
                    prompt=full_prompt[-1]["content"],
                    messages=full_prompt,
                    temperature=llm_param("llm.generation.temperature", 0.7),
                    max_tokens=512,
                    timeout=timeout_value("llm.fallback_chain", 30.0),
                    label=f"fallback:{btype.name}",
                )
                # Backends signal failure by RETURNING an error
                # response, not by raising — so a non-empty success is
                # the only case worth returning.  Anything else must
                # fall through to the next backend, or the chain would
                # hand the caller an error/empty answer instead of a
                # real fallback.
                if response is not None and not response.error and response.text:
                    self.active_backend = bobj
                    self.active_backend_type = btype
                    logger.info(f"[Fallback] Switched to {btype.name}")
                    return response
                logger.warning(
                    "[Fallback] Backend %s returned error/empty, trying next",
                    btype.name,
                )
                continue
            except Exception:
                logger.warning(
                    "[Fallback] Backend %s failed, trying next fallback",
                    btype.name,
                    exc_info=True,
                )
                continue
        return await self._fallback_response(user_message, context)

    def _record_route_learning(
        self, context: Dict[str, Any], status: str, latency_ms: float
    ) -> None:
        """學習閉環：記錄 LLM 路由結果到雙層配置"""
        try:
            from core.config_loader import get_angela_config

            cfg = get_angela_config()
            provider = self.active_backend.__class__.__name__ if self.active_backend else "unknown"
            intent = (
                context.get("intent", context.get("origin", "general")) if context else "general"
            )
            if status == "success":
                cfg.learn(
                    "route_success",
                    {"provider": provider, "intent": intent, "latency_ms": latency_ms},
                )
            else:
                cfg.learn("route_fail", {"provider": provider, "intent": intent, "error": status})
        except Exception as e:
            logger.warning("Failed to learn route_fail: %s", e, exc_info=True)

    def _template_fallback_reject(self, response: LLMResponse) -> bool:
        if str(getattr(response, "backend", "")) == "local-fallback" or str(
            getattr(response, "model", "")
        ) in ("honest-no-answer", "empty-input"):
            logger.debug("Skipped template storage for fallback response")
            return True
        return False

    @staticmethod
    def _template_stat_core_reject(response: LLMResponse) -> bool:
        # Never memorize statistical-core guesses: their confidence is
        # heuristic, and fabricated answers (e.g. "…please=true") poison
        # the template pool and get replayed verbatim later. Only
        # deterministic/semantic-qa/reflex routes are trustworthy enough.
        route = ""
        md = getattr(response, "metadata", None)
        if isinstance(md, dict):
            route = str(md.get("route", ""))
        if route in ("statistical-core", "none") or (
            not route
            and "=" in (response.text or "")[:80]
            and (response.text or "").strip().lower().endswith(("=true", "=false"))
        ):
            logger.debug("Skipped template storage for stat-core guess")
            return True
        return False

    @staticmethod
    def _template_neuroblender_reject(response: LLMResponse) -> bool:
        # Never memorize NeuroBlender fragments: they are emotion-glued
        # sentence concatenations that would replay as fake answers to
        # unrelated questions (measured live).
        model_name = str(getattr(response, "model", "") or "")
        if "neuro-blender" in model_name or response.backend == "local-fallback":
            logger.debug("Skipped template storage for NeuroBlender fragment")
            return True
        return False

    @staticmethod
    def _template_trivial_reject(response: LLMResponse) -> bool:
        """Never memorize trivial/garbage responses that would poison the
        template pool: single-token answers, echo-answers ("X=X"),
        pure numbers, or very short responses.
        """
        import re as _re_trash

        _text_raw = (response.text or "").strip()
        if (
            len(_text_raw) < 5
            or _re_trash.match(r"^[\w\s.=/+\-*]+$", _text_raw)
            or _re_trash.match(r"^[\d.\s]+$", _text_raw)
            or "=" in _text_raw
            and len(_text_raw.split("=")) == 2
            and _text_raw.split("=")[0].strip() == _text_raw.split("=")[1].strip()
        ):
            logger.debug("Skipped template storage for trivial/garbage response")
            return True
        return False

    @staticmethod
    def _template_nonanswer_reject(response: LLMResponse) -> bool:
        # Never memorize non-answers (refusals / "I don't know" / empty).
        # The neural SNN backends (ED3N etc.) report a high confidence even
        # for "Sorry, I didn't understand what you meant.", so the confidence
        # gate above is insufficient — storing such text as a template would
        # later serve it back verbatim as a "real" answer.
        _text = (response.text or "").strip().lower()
        if not _text or any(
            p in _text
            for p in (
                # English refusals
                "sorry",
                "i don't understand",
                "i did not understand",
                "i don't know",
                "i do not know",
                "cannot help",
                "can't help",
                "no answer",
                "unknown",
                # Chinese refusals
                "對不起",
                "抱歉",
                "不明白",
                "不清楚",
                "不知道",
                "無法",
                "幫不上忙",
                "做不到",
                "暫時無法",
                "沒有答案",
                "我不能",
                # English honest-abstain copy (_HONEST_NO_ANSWER/_HONEST_CANNOT_DO)
                "don't have enough knowledge",
                "can't complete this task",
            )
        ):
            logger.debug("Skipped template storage for non-answer response")
            return True
        return False

    def _template_store_reject(self, response: LLMResponse, require_verified: bool = True) -> bool:
        """Run every fossilization gate; True = do not store.

        Each sub-gener fires its own original debug log on rejection.
        require_verified=False is the solution-rule distillation path: it
        swaps the curator "verified" mark for deterministic verification in
        ai.rules (verify_solution), keeping every other gate.
        """
        # Verified-only fossilization (measured live 2026-10-09): every
        # response reaching this LLM_FULL path is an unverified
        # generation, and auto-fossilizing them poisoned the template
        # pool with greetings-for-recall-questions, "I'm Gemma" identity
        # leaks, destructive-action claims, prompt echoes and refusals —
        # all replayed verbatim later with high TF-IDF scores. Fallback
        # responses are never storable. A curated caller may still store
        # by marking metadata {"verified": True}.
        if response.confidence < 0.5:
            return True
        md_verified = getattr(response, "metadata", None)
        verified = isinstance(md_verified, dict) and md_verified.get("verified") is True
        if self._template_fallback_reject(response):
            return True
        if require_verified and not verified:
            logger.debug("Skipped template storage for unverified generation")
            return True
        if self._template_stat_core_reject(response):
            return True
        if self._template_neuroblender_reject(response):
            return True
        if self._template_trivial_reject(response):
            return True
        return self._template_nonanswer_reject(response)

    @staticmethod
    def _learn_sentence_mappings(nv, axes, desc_text: str) -> None:
        for axis_name, ax in axes.items():
            vals = ax.get("values", {})
            for k, v in vals.items():
                nv.learn_mapping(f"{axis_name}.{k}", v, desc_text)

    def _learn_neuro_vocab_mappings(self, response: LLMResponse, context: Dict[str, Any]) -> None:
        """C6: 從回應文本萃取自我描述句，學習數值→語意映射"""
        if self.__class__._neuro_vocab_instance is None:
            return
        import re as _re

        nv = self.__class__._neuro_vocab_instance[0]
        state_for_llm = context.get("state_for_llm")
        if not (state_for_llm and response.text):
            return
        sentences = _re.split(r"(?<=[。！？.!?\n])\s*", response.text)
        desc_pattern = _re.compile(r"(我感覺|像是|有點|好像|覺得|似乎|彷彿)")
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence or len(sentence) < 4:
                continue
            match = desc_pattern.search(sentence)
            if not match:
                continue
            desc_text = sentence[:80]
            # 映射到最近一次軸點位數值
            self._learn_sentence_mappings(nv, state_for_llm.get("axes", {}), desc_text)
        # C6 Phase 4: sync learned mappings to StateStore for persistence
        nv.sync_to_state_store()

    async def _record_cognitive_activity(self, response: LLMResponse, user_message: str) -> None:
        """C1: 通过协调器记录认知投入（如果 CDM 可用）"""
        if not hasattr(self, "memory_coordinator") or self.memory_coordinator is None:
            return
        try:
            from core.cdm_dividend_model import CognitiveActivity

            await self.memory_coordinator.store_experience(
                raw_data=response.text,
                data_type="response_template",
                metadata={"llm_generated": True},
                activity_type=CognitiveActivity.LEARNING,
                duration=2.0,
                intensity=response.confidence,
                context={"user_message": user_message},
            )
        except Exception as e:
            logger.warning("Failed to record cognitive activity: %s", e, exc_info=True)

    async def _store_response_as_template(
        self, user_message: str, response: LLMResponse, context: Dict[str, Any]
    ) -> None:
        """
        将新回應存储为模板候选，并从中萃取數值→語意映射（C6）

        Args:
            user_message: 用户消息
            response: LLM 回應
            context: 上下文
        """
        try:
            if self._template_store_reject(response):
                return

            self._learn_neuro_vocab_mappings(response, context)

            # 创建模板
            from ai.memory.memory_template import ResponseCategory, create_template

            template = create_template(
                content=response.text,
                category=ResponseCategory.SMALL_TALK,  # 默认类别
                keywords=self._extract_keywords(user_message),
                metadata={
                    "llm_generated": True,
                    "llm_backend": response.backend,
                    "llm_model": response.model,
                    "original_query": user_message,
                    "created_at": time.time(),
                },
            )

            # 存储到记忆系统
            if hasattr(self, "memory_manager") and self.memory_manager is not None:
                await self.memory_manager.store_template(template)

            await self._record_cognitive_activity(response, user_message)

            logger.debug(f"Stored new template for query: '{user_message}'")

        except (IOError, KeyError, AttributeError, ValueError) as e:
            # template storage is best-effort, non-critical
            logger.warning(f"Failed to store response as template: {e}", exc_info=True)

    def _maybe_distill_solution_rule(self, user_message: str, response: LLMResponse) -> None:
        """成功回答 → 確定性驗證後入規則庫（ai.rules），失敗靜默跳過。

        與模板池共用全部 fossilization 門（fallback/stat-core/neuroblender/
        trivial/nonanswer/confidence），唯一差異：不需策展 verified 標記，
        改由 verify_solution() 的算術自洽驗證把關；動態查詢（時鐘/天氣/
        相對日期）永不入庫，避免過期答案重放。
        """
        try:
            if response.error:
                return
            if self._template_store_reject(response, require_verified=False):
                return
            if clock_query_kind(user_message) is not None:
                return
            from ai.rules import get_rule_store, is_dynamic_query

            if is_dynamic_query(user_message):
                return
            get_rule_store().remember(user_message, response.text)
        except (ImportError, ValueError, KeyError, AttributeError, OSError) as exc:
            logger.debug("solution-rule distillation skipped: %s", exc)

    async def _solution_rules_response(
        self, user_message: str, context: Dict[str, Any], start_time: float
    ) -> Optional[LLMResponse]:
        """已驗證規則庫命中：同一問題（保守正規化身分）逐字重放，0 tokens。"""
        try:
            from ai.rules import get_rule_store

            rule = get_rule_store().recall(user_message)
        except (ImportError, ValueError, KeyError, AttributeError, OSError) as exc:
            logger.debug("solution rule recall skipped: %s", exc)
            return None
        if rule is None:
            return None
        response_time = (time.time() - start_time) * 1000
        self._update_stats(response_time)
        self.stats["memory_hits"] += 1
        logger.info(
            "[SolutionRule] hit kind=%s serves=%d conf=%.2f (%.0fms)",
            rule.kind,
            rule.serves,
            rule.confidence,
            response_time,
        )
        # P1 closed loop: chat_routes pops this marker after the response ships
        # and feeds record_outcome(success/failure) back into the rule's
        # confidence (consume-once; context is per-turn, so no cross-turn leak).
        context["_solution_rule_hit"] = {"rule_id": rule.id, "answer": rule.answer}
        return LLMResponse(
            text=rule.answer,
            backend="solution-rule",
            model=f"rule:{rule.kind}",
            tokens_used=0,
            response_time_ms=response_time,
            confidence=rule.confidence,
            metadata={"solution_rule": True, "rule_id": rule.id, "source": "solution-rule"},
        )

    async def _connector_solution_rules(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[LLMResponse]:
        return await self._solution_rules_response(
            user_message, context, self._route_start(context)
        )

    def _schedule_precompute_tasks(
        self, user_message: str, context: Dict[str, Any], user_id: str = ""
    ) -> None:
        if not self.enable_memory_enhancement:
            return
        if not hasattr(self, "task_generator") or not hasattr(self, "precompute_service"):
            return
        try:
            topic = context.get("topic", "general")
            interaction = {"topic": topic, "message": user_message}
            self.task_generator.analyze_patterns([interaction], user_id=user_id)
            tasks = self.task_generator.generate_tasks(context)
            for task in tasks:
                task_id = f"{task['task_type']}_{int(time.time())}_{task.get('topic', 'general')}"
                from ai.memory.precompute_service import PrecomputeTask

                self.precompute_service.enqueue(
                    PrecomputeTask(task_id=task_id, priority=task.get("priority", 5))
                )
        except Exception as e:
            logger.debug(f"Precompute scheduling skipped: {e}")

    def _extract_keywords(self, text: str) -> List[str]:
        """提取关键词（中英）——過濾停用詞，保留主體詞。

        2026-10-19 稽核修復：原版只過濾中文停用詞且 [:5] 截斷，導致
        "What is the capital of Japan?" 存成 ["what","is","the","capital","of"]
        （主體 Japan 被截掉、關鍵詞全是停用詞），檢索時以 0.9 信心答錯國名。
        現與 ham_manager 共用同一組停用詞（TEMPLATE_STOPWORDS）。
        """
        from ai.memory.ham_memory.ham_manager import TEMPLATE_STOPWORDS

        zh_stopwords = {
            "你",
            "我",
            "他",
            "她",
            "的",
            "了",
            "吗",
            "呢",
            "吧",
            "啊",
            "是",
            "在",
            "有",
        }
        words = re.findall(r"[一-鿿]{2,}|[a-zA-Z']{2,}", text)
        keywords = [
            w
            for w in words
            if w not in zh_stopwords and w.lower() not in TEMPLATE_STOPWORDS and len(w) > 1
        ]
        return keywords[:5]

    def _ed3n_fallback_text(self, text: str) -> str:
        """Fallback text generation via ED3N engine"""
        try:
            # Reuse the ED3N instance from ModelBus if available
            bus = self.model_bus
            engine = bus._registry.get("ed3n", (None,))[0] if bus is not None else None
            if engine is None:
                from ai.ed3n.ed3n_engine import ED3NEngine

                engine = ED3NEngine.get_shared()
            result = engine.process(text, depth="shallow")
            return result if result else ""
        except Exception as e:
            logger.warning(f"ED3N fallback text failed: {e}", exc_info=True)
            return ""

    @staticmethod
    def _editorial_fusion_ctx(system_prompt: str, editorial: bool) -> Dict[str, Any]:
        """editorial（潤色/改寫）呼叫的 fusion context；一般呼叫維持空 dict。"""
        if not editorial:
            return {}
        return {"bypass_fusion_gate": True, "system_prompt": system_prompt}

    async def generate_text(
        self,
        prompt: str,
        max_tokens: int = 512,
        temperature: float = 0.7,
        system_prompt: str = "",
        editorial: bool = False,
    ) -> str:
        """
        純文字生成介面（供 ProjectCoordinator 等內部元件使用）
        不走 Angela 風格包裝，直接返回 LLM 原始文字。

        editorial=True：逐段改寫/潤色類任務（非使用者查詢）。封閉域閘門
        （數字運算/=、QA 命中）不適用於改寫 → 允許 fusion 雲端執行，並
        把 system_prompt 原樣帶給後端（不做 Angela 包裝）。
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        if not self.is_available or self.active_backend is None:
            ed3n_text = self._ed3n_fallback_text(prompt)
            return ed3n_text

        # B1: internal callers (research synthesis, coordinator, …) must not
        # bypass fusion — open-domain prompts get the same unified→LLM
        # delegation as the main path; gated prompts fall through to unified.
        try:
            gen_params = GenerationParams(
                timeout_value("llm.generate_text", 60.0), temperature, max_tokens
            )
            fused = await self._maybe_cloud_fusion(
                prompt, self._editorial_fusion_ctx(system_prompt, editorial), gen_params
            )
            if fused is not None and fused.text and not fused.error:
                logger.info("[generate_text] fusion → %s", fused.backend)
                return str(fused.text)
        except Exception as exc:
            logger.debug("generate_text fusion skipped: %s", exc)

        async def _do_call() -> Optional[LLMResponse]:
            backend = self.active_backend
            if backend is None:
                raise RuntimeError("No LLM backend available")
            return await self._submit_backend_call(
                backend,
                prompt=messages[-1]["content"],
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout_value("llm.generate_text", 60.0),
                label="generate_text",
            )

        try:
            response = await _call_with_retry(_do_call, label="generate_text")
            return response.text if not response.error else self._ed3n_fallback_text(prompt)
        except (asyncio.TimeoutError, Exception):
            logger.warning("generate_text failed after retries", exc_info=True)
            return self._ed3n_fallback_text(prompt)

    def _ed3n_fallback_response(self, messages: List[Any]) -> LLMResponse:
        """ED3N fallback reply built from the last message's content."""
        last_content = (
            messages[-1].content
            if isinstance(messages[-1], ChatMessage)
            else (str(messages[-1]) if messages else "")
        )
        text = self._ed3n_fallback_text(last_content)
        return LLMResponse(text=text, backend="ed3n", model="ed3n-v1", confidence=0.6)

    async def _fire_on_message_pipeline(self, messages: List[Any], model_id: Optional[str]) -> None:
        """P6-1: fire on_message pipeline for plugin system (handlers can
        annotate/modify data).
        """
        try:
            from core.plugin import plugin_manager as _pm

            user_text = (
                messages[-1].content
                if isinstance(messages[-1], ChatMessage)
                else str(messages[-1]) if messages else ""
            )
            if user_text:
                await _pm.execute_pipeline(
                    "on_message",
                    {
                        "user_message": user_text,
                        "model_id": model_id,
                    },
                )
        except Exception as e:
            logger.warning("Failed to execute on_message plugin pipeline: %s", e, exc_info=True)

    async def _fire_on_response_pipeline(self, chat_resp, model_id: Optional[str]) -> None:
        """P7: fire on_response pipeline for plugin system."""
        try:
            from core.plugin import plugin_manager as _pm

            await _pm.execute_pipeline(
                "on_response",
                {
                    "response_text": chat_resp.text if not chat_resp.error else "",
                    "model_id": model_id,
                    "tokens_used": chat_resp.tokens_used,
                },
            )
        except Exception as e:
            logger.warning("Failed to execute on_response plugin pipeline: %s", e, exc_info=True)

    @staticmethod
    def _convert_chat_messages(messages: List[Any]) -> List[Dict[str, Any]]:
        """Normalize ChatMessage/dict/other into OpenAI-style dicts."""
        converted_messages: List[Dict[str, Any]] = []
        for msg in messages:
            if isinstance(msg, ChatMessage):
                converted_messages.append({"role": msg.role, "content": msg.content})
            elif isinstance(msg, dict):
                converted_messages.append(msg)
            else:
                converted_messages.append({"role": "user", "content": str(msg)})
        return converted_messages

    async def chat_completion(
        self, messages: List[ChatMessage], model_id: Optional[str] = None, **kwargs
    ) -> LLMResponse:
        """
        聊天補全介面（遷移自 multi_llm_adapter.py，thin wrapper）
        用於向後相容需要 chat_completion() 的消費者。
        """
        if not self.is_available or self.active_backend is None:
            return self._ed3n_fallback_response(messages)

        # P6-1: fire on_message pipeline for plugin system
        await self._fire_on_message_pipeline(messages, model_id)

        try:
            converted_messages = self._convert_chat_messages(messages)

            max_tokens = kwargs.get("max_tokens", 256)
            temperature = kwargs.get("temperature", 0.7)

            async def _do_chat() -> Optional[LLMResponse]:
                backend = self.active_backend
                if backend is None:
                    raise RuntimeError("No LLM backend available")
                return await self._submit_backend_call(
                    backend,
                    prompt=converted_messages[-1]["content"],
                    messages=converted_messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout_value("llm.generate_text", 60.0),
                    label="chat_completion",
                )

            chat_resp = await _call_with_retry(_do_chat, label="chat_completion")

            # P7: fire on_response pipeline for plugin system
            await self._fire_on_response_pipeline(chat_resp, model_id)

            return LLMResponse(
                text=chat_resp.text if not chat_resp.error else "",
                backend=chat_resp.backend,
                model=chat_resp.model,
                tokens_used=chat_resp.tokens_used,
                response_time_ms=chat_resp.response_time_ms,
                confidence=chat_resp.confidence,
                error=chat_resp.error,
            )

        except asyncio.TimeoutError:
            logger.warning("chat_completion timeout", exc_info=True)
            return self._ed3n_fallback_response(messages)
        except Exception as e:
            logger.error(f"chat_completion error: {e}", exc_info=True)
            return self._ed3n_fallback_response(messages)


def _get_llm_config(key: str, default=None):
    """Get LLM service settings from the unified system/llm config (settings.*)."""
    try:
        from core.system.config.tiered_loader import get_config

        _cfg = get_config("system/llm")
        settings = (_cfg or {}).get("settings", {})
        return settings.get(key, default)
    except Exception:
        logger.warning(f"_get_llm_config({key}) failed, using default", exc_info=True)
        return default


# 全局實例
_llm_service: Optional[AngelaLLMService] = None
_llm_service_lock: Optional[asyncio.Lock] = None


async def get_llm_service(force_reload: bool = False) -> AngelaLLMService:
    """獲取全局 LLM 服務實例"""
    global _llm_service, _llm_service_lock

    if _llm_service_lock is None:
        _llm_service_lock = asyncio.Lock()

    # Reentrancy guard: during auto-mode initialization, NeuroAutoSelector's
    # _get_available_backends() calls back into get_llm_service() while the
    # outer call still holds _llm_service_lock (asyncio.Lock is NOT
    # reentrant) → the inner `async with` would wait forever on a lock held
    # by the same task → startup deadlock.  If the instance is already
    # (being) built, hand it back without re-acquiring the lock.
    if not force_reload and _llm_service is not None:
        return _llm_service

    async with _llm_service_lock:
        if _llm_service is None or force_reload:
            _llm_service = AngelaLLMService()
            await _llm_service.initialize()
            get_registry().register("angela_llm_service", _llm_service)

    return _llm_service


async def angela_llm_response(
    user_message: str,
    history: Optional[List[Dict[str, str]]] = None,
    user_name: str = "朋友",
    origin: str = "Human",
    force_llm: bool = False,
) -> str:
    """
    生成 Angela 的回應（便捷接口 - 2030 Standard）
    """
    service = await get_llm_service()

    context: Dict[str, Any] = {"history": history or [], "user_name": user_name, "origin": origin}
    if force_llm:
        context["force_llm"] = True

    response = await service.generate_response(user_message, context)

    if response.error:
        logger.warning(f"LLM 響應錯誤: {response.error}")

    return response.text
