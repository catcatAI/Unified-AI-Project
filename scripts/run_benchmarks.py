#!/usr/bin/env python3
"""
angela_bench — 可驗證的多後端基準 harness。

設計原則：
  1. 資料集每題附地面真值（benchmarks/data/native_bench_v1.json），評分程式化。
  2. 後端可插拔：native（ED3N+GARDEN+確定性引擎）、echo（正確率下限基線）、
     naive（關鍵詞返回基線）、ollama / openai（OpenAI 相容 chat completions）。
     所有後端共用同一份資料與評分器 → 分數可直接互相比較。
  3. 誠實報告：跳過≠通過；每套件分開計分；結果含逐題明細可供複審。

用法：
  python scripts/run_benchmarks.py                       # 全後端全套件
  python scripts/run_benchmarks.py --backend native      # 僅原生堆疊
  python scripts/run_benchmarks.py --suite math,knowledge
  python scripts/run_benchmarks.py --backend ollama --model llama3.1
  python scripts/run_benchmarks.py --backend openai --base-url http://host/v1
  python scripts/run_benchmarks.py --list-suites

退出碼：0 = 全部評分完成；1 = 參數/執行錯誤。
  --gate-native：CI 回歸門模式——native 套件分數低於 GATE_NATIVE 基準，
  或曾收錄於 benchmarks/gate_anchor.json 的題目本次答錯（LOST_CORRECT），
  即退出碼 2。錨只增不減：每次運行把本次答對併入錨，曾對的永不遺忘。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_SRC = REPO_ROOT / "apps" / "backend" / "src"
DATASET = REPO_ROOT / "benchmarks" / "data" / "native_bench_v1.json"

# ---------------------------------------------------------------- dataclasses


@dataclass
class BenchItem:
    id: str
    q: str
    suite: str
    metric: str
    ground_truth: Any = None
    gate: Optional[List[str]] = None
    entry: Optional[str] = None
    asserts: Optional[List[str]] = None


@dataclass
class ItemResult:
    item_id: str
    passed: bool
    skipped: bool = False
    answer: str = ""
    latency_ms: float = 0.0
    error: str = ""
    # Same item under the old "any keyword" rule. Reported so the gap between
    # "sounds related" and "is correct" stays visible (it was 2 items wide).
    loose_passed: Optional[bool] = None


@dataclass
class SuiteResult:
    backend: str
    suite: str
    total: int = 0
    passed: int = 0
    skipped: int = 0
    # Items the backend could not answer at all (quota, network, malformed
    # response). They are NOT wrong answers and must not be scored as such:
    # a rate-limited run scored 0% would be a lie about the other model.
    errors: int = 0
    latency_ms_sum: float = 0.0
    details: List[ItemResult] = field(default_factory=list)
    loose_passed: int = 0
    # "Not passed" is not one thing: a confident wrong sentence and an honest
    # "I don't know" score the same but are not the same quality. Correctness
    # work must be able to see the wrong ones.
    wrong: int = 0
    abstained: int = 0

    @property
    def accuracy(self) -> float:
        denom = self.total - self.skipped - self.errors
        return (self.passed / denom * 100) if denom else 0.0

    @property
    def wrong_rate(self) -> float:
        denom = self.total - self.skipped - self.errors
        return (self.wrong / denom * 100) if denom else 0.0

    @property
    def loose_accuracy(self) -> float:
        denom = self.total - self.skipped - self.errors
        return (self.loose_passed / denom * 100) if denom else 0.0

    @property
    def comparable(self) -> bool:
        """Whether the score may be compared with another backend."""
        return self.errors == 0

    @property
    def avg_latency_ms(self) -> float:
        denom = self.total - self.skipped
        return (self.latency_ms_sum / denom) if denom else 0.0


# ---------------------------------------------------------------- dataset


def load_dataset(path: Path = DATASET) -> List[BenchItem]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items: List[BenchItem] = []
    for suite_name, suite in data["suites"].items():
        for raw in suite["items"]:
            items.append(
                BenchItem(
                    id=raw["id"],
                    q=raw["q"],
                    suite=suite_name,
                    metric=suite["metric"],
                    ground_truth=raw.get("a"),
                    gate=raw.get("gate") or raw.get("distractors"),
                    entry=raw.get("entry"),
                    asserts=raw.get("asserts"),
                )
            )
    return items


# ---------------------------------------------------------------- backends


class EchoBackend:
    """正確率下限基線：原樣返回輸入。任何真後端都應顯著高於此線。"""

    name = "echo"

    async def answer(self, item: BenchItem) -> str:
        return item.q


class NaiveBackend:
    """關鍵詞基線：抓問題中的數字/關鍵詞做最低限度處理。

    數學：提取運算式直接求值（代表「不用 AI、只寫正則」的水平）。
    知識：返回空（代表無記憶的底線）。
    """

    name = "naive"

    async def answer(self, item: BenchItem) -> str:
        if item.suite == "math":
            expr = self._extract_expr(item.q)
            if expr:
                try:
                    value = eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - 受控白名單字元
                    return str(value)
                except Exception:
                    return ""
            return ""
        if item.suite == "knowledge":
            return ""
        if item.suite == "routing":
            return ""
        return ""

    @staticmethod
    def _extract_expr(q: str) -> str:
        # 只允許數字與四則/冪運算字元
        m = re.search(r"\d[\d\s\+\-\*/\(\)\.%×÷]*", q)
        if not m:
            return ""
        token = m.group(0).strip().rstrip("+-*/%")
        token = token.replace("×", "*").replace("÷", "/")
        if not re.search(r"\d", token) or not re.search(r"[\+\-\*/%]", token):
            return ""
        return token


def _resolve_query_type(query: str) -> str:
    """Resolve a query type through the shared ContextScheduler owner.

    ModelBus.route(query_type="auto") deliberately refuses to build its own
    QueryClassifier — the scheduler plan is the single ingest-time
    classification used across the whole chat path. Production injects that
    owner in services/llm/router.py::_resolve_query_type_for_bus; the harness
    must inject the same one, otherwise every ``route(q, "auto")`` call raises
    "requires an injected query_type_resolver" and the native knowledge suites
    silently score 0%.
    """
    from services.llm.context_scheduler import get_context_scheduler

    return str(get_context_scheduler().plan_query(query, {}).query_type)


class NativeBackend:
    """專案原生堆疊：QueryClassifier 路由 → ModelBus（ED3N + GARDEN）
    → 確定性數學引擎 → 沙箱執行。無外部 LLM。"""

    name = "native"
    _bus: Any = None
    _sandbox: Any = None

    def _ensure(self) -> None:
        if NativeBackend._bus is not None:
            return
        if str(BACKEND_SRC) not in sys.path:
            sys.path.insert(0, str(BACKEND_SRC))
        from ai.core.model_bus import ModelBus
        from ai.ed3n.ed3n_engine import ED3NEngine
        from ai.garden.garden_engine import GARDENEngine

        bus = ModelBus(query_type_resolver=_resolve_query_type)
        bus.register_ed3n(ED3NEngine())
        bus.register_garden(GARDENEngine())
        NativeBackend._bus = bus
        from services.handlers.code_execution_handler import CodeExecutionHandler

        NativeBackend._sandbox = CodeExecutionHandler()

    async def answer(self, item: BenchItem) -> str:
        self._ensure()
        bus = NativeBackend._bus

        if item.suite == "routing":
            from ai.core.query_classifier import QueryClassifier

            result = QueryClassifier().classify(item.q)
            return result.primary_type.value

        if item.suite == "math":
            from services.math_verifier import compute_arithmetic

            value = compute_arithmetic(item.q)
            if value is not None:
                # 與其他後端同格式：純文字答案
                return self._fmt_number(value)
            # 物理公式應用題（F=ma、v=at、E=½mv²…）走確定性解算器
            try:
                from ai.memory.formula_solver import solve

                solved = solve(item.q)
                if solved and solved.get("value") is not None:
                    return self._fmt_number(float(solved["value"]))
            except Exception:
                pass
            decision = await bus.route(item.q, "auto")
            return decision.results[decision.selected_model].text if decision.results else ""

        if item.suite in ("knowledge", "knowledge_mc"):
            # The chat path answers factual questions from the knowledge
            # layer (curated store, then the offline general layer) before
            # any generation. Measure that path, not the SNN fallback: the
            # bus does not do fact lookup and returns unrelated text.
            try:
                from ai.knowledge_base import route_knowledge

                kb = route_knowledge(item.q)
                if kb and str(kb).strip() and str(kb).strip().lower() != "none":
                    return str(kb)
            except Exception:
                pass
            # The knowledge layer abstained. Do NOT fall back to the SNN bus:
            # that is not the production path for facts (it generates
            # unrelated text) and it made the benchmark measure a pipeline no
            # user sees. The production chat path answers "I don't know"
            # here, so the honest measurement is an abstention.
            return ""

        if item.suite == "code":
            prompt = f"```python\n# Implement: {item.q}\n" f"def {item.entry}(...):\n    ...\n```\n"
            # 原生無代碼生成 LLM：直接透過沙箱驗證管線回報不可生成
            # （誠實計為失敗而非跳過，保留與 LLM 後端的可比性）
            del prompt
            return ""

        return ""

    @staticmethod
    def _fmt_number(value: float) -> str:
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)


class NativeMaxBackend(NativeBackend):
    """Historical alias for ``native`` (kept so old commands keep working).

    Knowledge questions now take the production knowledge path in
    ``NativeBackend`` itself (the two backends used to differ only there),
    so ``native-max`` and ``native`` are the same stack.
    """

    name = "native-max"


def _api_error_message(data: Any) -> str:
    """The API error message in *data*, whichever shape it arrived in.

    The Gemini OpenAI-compatible endpoint answers errors as a JSON array
    (``[{"error": {...}}]``); OpenAI-compatible servers use an object
    (``{"error": {...}}``). Both are checked, so a quota/auth/model error is
    reported as what it is instead of "unexpected response shape".
    """
    candidates: List[Any] = []
    if isinstance(data, dict):
        candidates.append(data)
    elif isinstance(data, list):
        candidates.extend(data)
    for entry in candidates:
        if not isinstance(entry, dict):
            continue
        error = entry.get("error")
        if not error:
            continue
        if isinstance(error, dict):
            return str(error.get("message") or error.get("status") or error)
        return str(error)
    return ""


class BackendError(RuntimeError):
    """The backend could not answer (quota, auth, network, empty completion).

    Distinct from "the model answered wrongly": an error must not be scored
    as a failure, otherwise a rate-limited run reports 0% for a model that
    never got the chance to answer.
    """


class OpenAICompatBackend:
    """OpenAI 相容 chat completions 端點（Ollama / vLLM / llama.cpp server /
    OpenAI / DeepSeek…）。同一份資料、同一個評分器 → 分數可直接對比。"""

    def __init__(self, model: str, base_url: str, api_key: str = "") -> None:
        self.name = f"openai-compat({model})"
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client: Any = False  # False = 未初始化；None = 用 urllib fallback

    def _ensure(self) -> Any:
        """Lazily build the httpx client; None means urllib fallback."""
        if self._client is False:
            try:
                import httpx

                self._client = httpx.Client(timeout=60.0)
            except ImportError:
                self._client = None
        return self._client

    async def answer(self, item: BenchItem) -> str:
        if item.suite == "code":
            prompt = (
                f"{item.q}\n\nProvide the complete function implementation only, "
                "inside a ```python code block. Do not include the asserts."
            )
        else:
            prompt = f"{item.q}\n\nAnswer concisely with just the answer."
        content = await asyncio.to_thread(self._chat, prompt)
        return content if isinstance(content, str) else ""

    # Retries for a rate-limited endpoint. A 429 is a temporary condition,
    # not a wrong answer — the retry gives the model a fair chance before the
    # item is reported as an error.
    MAX_RETRIES = 4
    RETRY_BASE_DELAY_S = 3.0

    def _post(self, payload: bytes, headers: Dict[str, str]) -> Any:
        client = self._ensure()
        if client is not None:
            resp = client.post(
                f"{self.base_url}/chat/completions", content=payload, headers=headers
            )
            return resp.json()
        import urllib.request

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
            return json.loads(r.read())

    def _chat(self, prompt: str) -> str:
        payload = json.dumps(
            {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "stream": False,
            }
        ).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        data: Any = {}
        for attempt in range(self.MAX_RETRIES):
            data = self._post(payload, headers)
            message = _api_error_message(data)
            if not message:
                break
            lowered = str(message).lower()
            is_transient = (
                "quota" in lowered
                or "rate" in lowered
                or "unavailable" in lowered
                or "high demand" in lowered
                or "overloaded" in lowered
            )
            if not is_transient or attempt == self.MAX_RETRIES - 1:
                break
            delay = self.RETRY_BASE_DELAY_S * (2**attempt)
            print(
                f"  [retry] {self.model}: transient error, waiting {delay:.0f}s "
                f"(attempt {attempt + 1}/{self.MAX_RETRIES})",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
        # An API error (quota / auth / model not found / overload) comes back
        # with no choices. Returning it as the "answer" would score a
        # transport failure as a wrong answer. The Gemini OpenAI-compatible
        # endpoint answers errors as a JSON *array*; OpenAI-compatible servers
        # use an object — both shapes must be recognised.
        api_error = _api_error_message(data)
        if api_error:
            raise BackendError(f"{self.model}: {api_error[:200]}")
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            # Include what actually came back: "unexpected response shape"
            # without the payload is a dead end for whoever reads the report.
            raw = json.dumps(data, ensure_ascii=False)[:300]
            raise BackendError(f"{self.model}: unexpected response shape: {raw}") from None
        if not str(content).strip():
            # An empty completion (some reasoning models answer with an
            # empty message when the budget is consumed by hidden thinking).
            raise BackendError(f"{self.model}: empty completion")
        return content


# ---------------------------------------------------------------- scoring


_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _numbers(text: str) -> List[float]:
    out = []
    for m in _NUM_RE.finditer(text):
        try:
            out.append(float(m.group(0)))
        except ValueError:
            continue
    return out


_FINAL_MARKER_RE = re.compile(r"final\s*answer\s*[:：]", re.I)


def _final_numbers(text: str) -> List[float]:
    """Numbers that can be *the* answer, not ones merely passed through.

    "3 + 5 * 2 = 10, 3 + 10 = 13" must not pass a 13-question when the stated
    final answer is 12. If the answer is marked, only the first number after
    the last marker counts; otherwise the last number is the answer.
    """
    marks = list(_FINAL_MARKER_RE.finditer(text))
    if marks:
        return _numbers(text[marks[-1].end() :])[:1]
    return _numbers(text)[-1:]


_ANS_END_RE = re.compile(r"<\s*al_out\b", re.I)


def _answer_body(text: str) -> str:
    """切掉模型自己附在答案後面的量測區塊（``<al_out> v=0.21 …``）。

    本專案的原生模型會在回應後面接一段情緒狀態 block（``health=0.86``
    之類）。那些數字**不是答案**，但 :func:`_final_numbers` 取的是「整段文字
    的最後一個數字」，於是「13」後面接了 ``v=0.4`` 會被判錯——那是評分的假陰性，
    不是模型的錯。關鍵詞同理：block 裡的詞不該替答案背書。

    只有 block 而沒有本文的輸出會變成空字串 → 判錯，這是對的（block 不是回應）。
    這個切法只作用在 numeric／keyword 評分；``sandbox-exec`` 跑的是程式碼，
    不動它。
    """
    m = _ANS_END_RE.search(text)
    if m is None:
        return text
    return text[: m.start()]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


# Scoring rule for free-text knowledge answers.
#   strict (default): the authored gold answer must be present AND every authored
#                     key concept must be present. A sentence that merely shares
#                     one keyword ("Organ failure" for a question about organs)
#                     is wrong, not "close".
#   loose:            the pre-2026-10-23 rule — ANY keyword counts as correct.
#                     Kept only so the inflation is measurable, never for gates.
SCORING_MODE = "strict"

_NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
    "twenty": "20",
}


# Unit labels carry no answer content: "100 degrees" and "100" are the same
# answer, and the question already states the unit. Kept general (not per item).
_ABSTAIN_MARKERS = (
    "i don't know",
    "i do not know",
    "not sure",
    "no answer",
    "unable to answer",
    "不知道",
    "無法回答",
    "无法回答",
)


def _looks_abstained(text: str) -> bool:
    low = _norm(text).strip()
    return not low or any(m in low for m in _ABSTAIN_MARKERS)


_ANSWER_UNITS = {
    "degree",
    "degrees",
    "celsius",
    "fahrenheit",
    "kelvin",
    "meter",
    "meters",
    "metre",
    "metres",
    "kilometer",
    "kilometers",
    "kilometre",
    "kilometres",
    "centimeter",
    "centimeters",
    "centimetre",
    "centimetres",
    "mile",
    "miles",
    "kilogram",
    "kilograms",
    "gram",
    "grams",
    "pound",
    "pounds",
    "second",
    "seconds",
    "minute",
    "minutes",
    "hour",
    "hours",
    "percent",
    "per",
    "cent",
}


def _canon(text: str) -> str:
    """Lowercase + number words to digits, so 'eight' and '8' compare equal."""
    out = _norm(text).replace("&", " and ")
    for word, digit in _NUMBER_WORDS.items():
        out = re.sub(rf"\b{word}\b", digit, out)
    return out


def score_item(item: BenchItem, answer: str, mode: Optional[str] = None) -> Tuple[bool, bool]:
    """回傳 (passed, skipped)。跳過僅用於資料集未覆蓋的後端限制。"""
    mode = mode or SCORING_MODE
    if answer is None:
        answer = ""
    text = str(answer)

    if item.metric == "numeric-match":
        body = _answer_body(text)
        nums = _numbers(body) if mode == "loose" else _final_numbers(body)
        target = float(item.ground_truth)
        for n in nums:
            if abs(n - target) < 1e-6 * max(1.0, abs(target)):
                return True, False
        return False, False

    if item.metric == "keyword-overlap":
        low = _canon(_answer_body(text))
        if mode == "loose":
            # The old rule: any single keyword counts. Not correctness.
            if item.gate:
                return any(_canon(g) in low for g in item.gate), False
            return bool(low.strip()), False
        gold = " ".join(
            w for w in _canon(str(item.ground_truth or "")).split() if w not in _ANSWER_UNITS
        )
        if gold and gold not in low:
            words = [w for w in re.findall(r"[a-z0-9]+", gold) if len(w) >= 2]
            if not words or not all(word in low for word in words):
                return False, False
        if item.gate:
            return all(_canon(g) in low for g in item.gate), False
        return bool(low.strip()), False

    if item.metric == "sandbox-exec":
        return _score_code(item, text)

    if item.metric == "mc-exact":
        # MC 評分：正確選項出現且所有干擾項都不出現——防止「全列出」過關。
        # 用詞邊界匹配：化學式干擾項（CO vs CO2）有前綴關係，子字串比對會誤殺
        low = _norm(text)

        def _has_token(needle: str) -> bool:
            return re.search(rf"\b{re.escape(_norm(needle))}\b", low) is not None

        correct_in = _has_token(str(item.ground_truth))
        distractor_in = any(_has_token(str(d)) for d in (item.gate or []))
        return (correct_in and not distractor_in), False

    if item.metric == "exact-match":
        return _norm(text) == _norm(str(item.ground_truth)), False

    return False, False


def _score_code(item: BenchItem, answer: str) -> Tuple[bool, bool]:
    """從回答中提取代碼，補上斷言，在專案沙箱執行驗證。"""
    m = re.search(r"```(?:python)?\s*\n(.*?)```", answer, re.DOTALL)
    code = m.group(1) if m else answer
    if item.entry not in code:
        return False, False
    assert_lines = "\n".join(f"assert {a}" for a in (item.asserts or []))
    payload = f"{code}\n{assert_lines}\nprint('BENCH_PASS')\n"
    global _CODE_HANDLER
    if _CODE_HANDLER is None:
        from services.handlers.code_execution_handler import CodeExecutionHandler

        _CODE_HANDLER = CodeExecutionHandler()
    loop = asyncio.new_event_loop()
    try:
        out = loop.run_until_complete(_CODE_HANDLER.handle(f"```python\n{payload}\n```"))
    except Exception:
        return False, False
    finally:
        loop.close()
    return ("BENCH_PASS" in out), False


_CODE_HANDLER: Any = None


# ---------------------------------------------------------------- runner


async def run_suite(
    backend: Any,
    items: List[BenchItem],
    suite: str,
    backend_name: str,
    min_interval: float = 0.0,
) -> SuiteResult:
    result = SuiteResult(backend=backend_name, suite=suite)
    last_call = 0.0
    for item in items:
        if min_interval > 0:
            wait = min_interval - (time.monotonic() - last_call)
            if wait > 0:
                time.sleep(wait)
        t0 = time.perf_counter()
        try:
            answer = await backend.answer(item)
        except BackendError as exc:
            # The backend could not answer at all — count it as an error, not
            # as a wrong answer, and keep the message for the report.
            result.total += 1
            result.errors += 1
            result.details.append(
                ItemResult(item_id=item.id, passed=False, error=f"backend error: {exc}")
            )
            continue
        except Exception as exc:
            result.total += 1
            result.errors += 1
            result.details.append(
                ItemResult(item_id=item.id, passed=False, error=f"backend error: {exc}")
            )
            continue
        last_call = time.monotonic()
        elapsed = (time.perf_counter() - t0) * 1000
        passed, skipped = score_item(item, answer)
        loose = None
        if item.metric == "keyword-overlap" and SCORING_MODE == "strict":
            loose = score_item(item, answer, mode="loose")[0]
        result.total += 1
        result.loose_passed += int(bool(loose))
        if not passed and not skipped:
            if _looks_abstained(str(answer)):
                result.abstained += 1
            else:
                result.wrong += 1
        result.skipped += int(skipped)
        result.passed += int(passed)
        result.latency_ms_sum += elapsed
        result.details.append(
            ItemResult(
                item_id=item.id,
                passed=passed,
                skipped=skipped,
                answer=str(answer)[:160],
                latency_ms=elapsed,
                loose_passed=loose,
            )
        )
    return result


async def run_backend(
    backend: Any,
    items: List[BenchItem],
    suites: List[str],
    min_interval: float = 0.0,
) -> List[SuiteResult]:
    name = getattr(backend, "name", backend.__class__.__name__)
    out = []
    for suite in suites:
        suite_items = [i for i in items if i.suite == suite]
        out.append(await run_suite(backend, suite_items, suite, name, min_interval))
    return out


# ---------------------------------------------------------------- report


def render_table(all_results: List[SuiteResult]) -> str:
    by_backend: Dict[str, List[SuiteResult]] = {}
    for r in all_results:
        by_backend.setdefault(r.backend, []).append(r)

    lines = []
    lines.append("| Backend | Suite | N | Pass | Skip | Err | Accuracy | Avg latency |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for backend_name, results in by_backend.items():
        for r in results:
            # A run with errors is NOT comparable: the accuracy is computed
            # over the answered items only, and saying so is the whole point.
            accuracy = f"{r.accuracy:.1f}%" if r.comparable else f"n/a ({r.errors} err)"
            lines.append(
                f"| {backend_name} | {r.suite} | {r.total} | {r.passed} | {r.skipped} "
                f"| {r.errors} | {accuracy} | {r.avg_latency_ms:.0f}ms |"
            )
    return "\n".join(lines)


def save_results(all_results: List[SuiteResult], out_path: Path) -> None:
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": DATASET.name,
        "results": [
            {
                "backend": r.backend,
                "suite": r.suite,
                "total": r.total,
                "passed": r.passed,
                "wrong": r.wrong,
                "abstained": r.abstained,
                "skipped": r.skipped,
                "errors": r.errors,
                "comparable": r.comparable,
                "scoring": SCORING_MODE,
                "accuracy": round(r.accuracy, 2) if r.comparable else None,
                "loose_accuracy": round(r.loose_accuracy, 2) if r.comparable else None,
                "avg_latency_ms": round(r.avg_latency_ms, 1),
                "details": [
                    {
                        "id": d.item_id,
                        "passed": d.passed,
                        "skipped": d.skipped,
                        "answer": d.answer,
                        "loose_passed": d.loose_passed,
                        "latency_ms": round(d.latency_ms, 1),
                        "error": d.error,
                    }
                    for d in r.details
                ],
            }
            for r in all_results
        ],
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- gate

# CI 回歸門：native 後端各套件的最低可接受通過率（%）。低於即退出碼 2。
# 基準取自 2026-09-22 本機官方運行（bench_20260922-091107）；
# 只升不降：能力提升時應同步上调門檻。
GATE_NATIVE: Dict[str, float] = {
    "math": 75.0,
    "knowledge": 25.0,
    "knowledge_mc": 90.0,
    "routing": 95.0,
}


# 回歸錨（LOST_CORRECT）：native backend/suite → 曾答對的題目 id 集合。
# 只增不減（單調遞增）：新增題目/能力只會擴錨；縮錨須人工審核直接改檔。
ANCHOR_PATH = REPO_ROOT / "benchmarks" / "gate_anchor.json"


def load_anchor(path: Path = ANCHOR_PATH) -> Dict[str, Any]:
    """讀取回歸錨；檔案缺失或損毀回空錨（門退化為純地板模式，不失效）。

    Metadata keys (``_scoring``) are kept: dropping them here would make
    update_anchor rewrite the file without the rule marker, and the
    ANCHOR-SCORING MISMATCH guard would never fire again — a silent way to
    disable the anti-inflation check.
    """
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    # The knowledge rows of the anchor were recorded when the offline wiki
    # index (gitignored derived data, 199MB, built by download+index scripts)
    # was present. A clean CI clone has no index, so those items cannot be
    # answered and LOST_CORRECT would fail for a missing *capability*, not a
    # regression. Drop ONLY those keys; accuracy floors still apply and the
    # math/routing/code anchors are untouched. Never silently rewrite the file.
    wiki_db = REPO_ROOT / "data" / "knowledge" / "wiki.sqlite"
    wiki_keys = ("native/knowledge", "native/knowledge_mc")
    if not wiki_db.is_file():
        print(
            "anchor: offline wiki index absent — skipping wiki-dependent LOST_CORRECT "
            "(accuracy floors still enforced)",
            file=sys.stderr,
        )
    anchor: Dict[str, Any] = {}
    for key, ids in raw.items():
        if key.startswith("_"):
            anchor[key] = ids
            continue
        if isinstance(key, str) and isinstance(ids, list):
            if not wiki_db.is_file() and key in wiki_keys:
                continue
            anchor[key] = sorted({str(i) for i in ids})
    return anchor


def load_anchor_raw(path: Path = ANCHOR_PATH) -> Dict[str, Any]:
    """Read the anchor verbatim for persistence (never drops keys).

    ``load_anchor`` filters wiki keys for *enforcement* when the offline index
    is absent. That filtered view must never be written back -- doing so would
    violate the monotone anchor (錨只增不減) by deleting recorded items.
    """
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for key, ids in raw.items():
        if isinstance(ids, list):
            out[key] = sorted({str(i) for i in ids})
        elif key.startswith("_"):
            out[key] = ids
    return out


def update_anchor(
    all_results: List[SuiteResult], anchor: Dict[str, Any], path: Path = ANCHOR_PATH
) -> int:
    """把本次 native 答對的題目併入錨並落盤（錨只增不減）。回傳新增數。

    The file always records which scoring rule the anchor was built under
    (``_scoring``): an anchor without that marker cannot warn about a rule
    change, and the warning is what stops a looser rule from looking like a
    capability gain.
    """
    # Merge into the RAW anchor so enforcement-only filtering never deletes
    # recorded items when we rewrite the file (monotone anchor invariant).
    anchor = load_anchor_raw(path)
    added = 0
    for r in all_results:
        if r.backend != "native":
            continue
        key = f"{r.backend}/{r.suite}"
        seen = set(anchor.get(key, []))
        for d in r.details:
            if d.passed and not d.skipped and d.item_id not in seen:
                seen.add(d.item_id)
                added += 1
        if seen:
            anchor[key] = sorted(seen)
    if added:
        payload: Dict[str, Any] = {
            key: value for key, value in anchor.items() if isinstance(value, list)
        }
        payload["_scoring"] = SCORING_MODE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return added


def check_gate(results: List[SuiteResult], anchor: Optional[Dict[str, List[str]]] = None) -> int:
    """回傳 0（全過）或 2（套件低於地板 LOST_CORRECT 錨題本次答錯）。"""
    anchor = anchor or {}
    # An anchor built under a different answer rule is not a capability baseline:
    # switching rules must never silently "recover" or "lose" items.
    anchor_scoring = anchor.get("_scoring")
    if anchor_scoring and anchor_scoring != SCORING_MODE:
        print(
            f"ANCHOR-SCORING MISMATCH: anchor={anchor_scoring} run={SCORING_MODE} "
            "(rebuild the anchor under the current rule before trusting LOST_CORRECT)",
            file=sys.stderr,
        )
    failed = []
    lost = []
    for r in results:
        if r.backend != "native":
            continue
        floor = GATE_NATIVE.get(r.suite)
        if floor is None:
            continue
        if r.accuracy < floor:
            failed.append((r.suite, r.accuracy, floor))
        anchor_ids = set(anchor.get(f"{r.backend}/{r.suite}", []))
        if not anchor_ids:
            continue
        for d in r.details:
            # 錨題本次未跑（不在 details）不追責；skip=無法評測也不算丟分。
            if d.item_id in anchor_ids and not d.passed and not d.skipped:
                lost.append((r.suite, d.item_id))
    for suite, acc, floor in failed:
        print(
            f"GATE FAIL: native/{suite} {acc:.1f}% < {floor:.1f}%",
            file=sys.stderr,
        )
    for suite, item_id in lost:
        print(
            f"LOST_CORRECT: native/{suite} item {item_id} 曾收錄於錨、本次未答對",
            file=sys.stderr,
        )
    return 2 if (failed or lost) else 0


# ---------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description="angela_bench — 可驗證的多後端基準")
    parser.add_argument("--dataset", default=str(DATASET))
    parser.add_argument("--backend", default="native,echo,naive")
    parser.add_argument("--suite", default="math,knowledge,knowledge_mc,code,routing")
    parser.add_argument("--model", default="", help="模型名（openai/ollama 後端）")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY", ""))
    parser.add_argument(
        "--request-interval",
        type=float,
        default=0.0,
        help=(
            "minimum seconds between two requests (0 = no pacing). Cloud endpoints "
            "have a per-minute request limit (Gemini 2.5 Flash: 15 RPM → use 4.2)"
        ),
    )
    parser.add_argument(
        "--scoring",
        choices=("strict", "loose"),
        default="strict",
        help=(
            "free-text knowledge scoring: strict = authored gold answer + all key "
            "concepts (correctness); loose = any keyword (legacy, for comparing "
            "inflation only)"
        ),
    )
    parser.add_argument("--out", default=str(REPO_ROOT / "benchmarks" / "results"))
    parser.add_argument(
        "--gate-native",
        action="store_true",
        help="CI 回歸門：native 分數低於 GATE_NATIVE 即退出碼 2",
    )
    parser.add_argument("--list-suites", action="store_true")
    args = parser.parse_args()
    global SCORING_MODE
    SCORING_MODE = args.scoring

    items = load_dataset(Path(args.dataset))
    anchor = load_anchor()
    if args.list_suites:
        for s in sorted({i.suite for i in items}):
            n = sum(1 for i in items if i.suite == s)
            print(f"{s}: {n} items")
        return 0

    suites = [s.strip() for s in args.suite.split(",") if s.strip()]
    backends: List[Any] = []
    for b in [x.strip() for x in args.backend.split(",") if x.strip()]:
        if b == "echo":
            backends.append(EchoBackend())
        elif b == "naive":
            backends.append(NaiveBackend())
        elif b == "native":
            backends.append(NativeBackend())
        elif b == "native-max":
            backends.append(NativeMaxBackend())
        elif b in ("ollama", "openai"):
            base_url = args.base_url
            model = args.model or ("llama3.1" if b == "ollama" else "gpt-4o-mini")
            backends.append(OpenAICompatBackend(model, base_url, args.api_key))
        else:
            print(f"unknown backend: {b}", file=sys.stderr)
            return 1

    all_results: List[SuiteResult] = []
    for backend in backends:
        name = getattr(backend, "name", backend.__class__.__name__)
        print(f"\n=== backend: {name} ===", flush=True)
        try:
            results = asyncio.run(
                run_backend(backend, items, suites, min_interval=args.request_interval)
            )
        except Exception as exc:
            print(f"backend {name} failed: {exc}", file=sys.stderr)
            continue
        for r in results:
            print(
                f"  {r.suite:10s} {r.passed}/{r.total} ({r.accuracy:.1f}%)"
                f"  skip={r.skipped}  avg={r.avg_latency_ms:.0f}ms"
                f"  correct={r.passed} wrong={r.wrong} abstain={r.abstained}"
                f"  scoring={SCORING_MODE}"
                + (
                    f"  loose={r.loose_accuracy:.1f}%"
                    if r.loose_accuracy and abs(r.loose_accuracy - r.accuracy) > 1e-9
                    else ""
                ),
                flush=True,
            )
        all_results.extend(results)

    print("\n=== comparison ===")
    print(render_table(all_results))

    # 錨先收本次答對（門失敗也照收：錨記錄的是能力事實，不是考試成績）。
    added = update_anchor(all_results, anchor)
    if added:
        print(f"anchor: +{added} 曾對題目併入 {ANCHOR_PATH.relative_to(REPO_ROOT)}")

    # Persist BEFORE the gate: a gate run is a measurement too, and returning
    # early used to leave the newest results file stale (the CI floors were
    # checked against a file the gate run itself never wrote).
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_file = out_dir / f"bench_{stamp}.json"
    save_results(all_results, out_file)
    print(f"\nresults saved: {out_file}")

    if args.gate_native:
        rc = check_gate(all_results, anchor)
        if rc == 0:
            print("gate: OK (native floors met)")
        return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
