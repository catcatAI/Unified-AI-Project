# =============================================================================
# ANGELA-MATRIX: [L2] [αβγδ] [A] [L3+]
# =============================================================================
# 職責: 聊天與對話服務 (Chat Service)
# 管理 Angela 的對話邏輯、意圖識別與回應合成。
# =============================================================================

import asyncio
import io
import logging
import os
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Response models that must never be Hebbian-learned (they teach refusal
# patterns, not knowledge). Mirrors the template verified-only gate.
_NON_LEARNING_MODELS = frozenset(
    {
        "honest-no-answer",
        "honest-cannot-do",
        "empty-input",
        "manifest-exhausted",
        # Emotion-glued fragments (same exclusion as template fossilization).
        # support-template stays learnable: empathy associations are the
        # point of emotional learning, unlike canned refusals.
        "neuro-blender",
    }
)


def _garden_field(response: Any, name: str) -> Any:
    if isinstance(response, dict):
        return response.get(name)
    return getattr(response, name, None)


def _garden_guard_unservable(text: str) -> bool:
    try:
        from ai.memory.ham_memory.ham_manager import is_unservable_template

        if is_unservable_template(text):
            return False
    except Exception:
        # Fail-closed: if the poison guard cannot run, do NOT learn.
        # A fail-open here bakes refusals/echoes into GARDEN with 0.7
        # confidence (the exact 2026-10-10 audit finding this guard exists for).
        logger.warning("Poison guard unavailable; refusing GARDEN learn", exc_info=True)
        return False
    return True


def _garden_guard_model_backend(response: Any, text: str) -> bool:
    model = str(_garden_field(response, "model") or "")
    if model in _NON_LEARNING_MODELS:
        return False
    backend = str(_garden_field(response, "backend") or "")
    if backend == "local-fallback" and len(text.strip()) < 20:
        return False
    return True


def _should_garden_learn(user_message: Any, response: Any) -> bool:
    """Gate live chat turns out of GARDEN Hebbian learning.

    Every turn used to bake (user_message, response.text) with default
    confidence 0.7 — including refusals, fallbacks, rambles and errors
    (audit 2026-10-10: the live twin of the template-poison loop).
    Returns False for anything not worth learning; failures never block.
    """
    try:
        text = _garden_field(response, "text") or ""
        if not isinstance(text, str) or not text.strip():
            return False
        if _garden_field(response, "error"):
            return False
        if not _garden_guard_model_backend(response, text):
            return False
        return _garden_guard_unservable(text)
    except Exception:
        logger.warning("Learn-gate evaluation failed; refusing GARDEN learn", exc_info=True)
        return False


def _training_quarantine_pass(response: Any) -> bool:
    """Training-entry quarantine (data-life P0): refuse live-turn output that
    is a refusal / fallback / error / canned line. The 2026-10-10 audit found
    these were baked into learning with high confidence (the live twin of the
    template-poison loop); every learning entry point must pass this gate.

    Reuses the GARDEN guards so there is ONE definition of "unservable output"
    (no drift between the two paths). Fail-closed: a broken guard never lets
    polluted text into training.
    """
    try:
        text = _garden_field(response, "text") or ""
        if not isinstance(text, str) or not text.strip():
            return False
        if _garden_field(response, "error"):
            return False
        if not _garden_guard_model_backend(response, text):
            return False
        return _garden_guard_unservable(text)
    except Exception:
        logger.warning("Training quarantine failed; refusing to learn", exc_info=True)
        return False


class ChatService:
    """聊天服務 — 透過 AngelaLLMService 生成回應。"""

    def __init__(self, llm_service=None):
        self._llm_service = llm_service
        self._initialized = False
        self._continuous_learning = None
        self._garden_engine = None
        self._garden_learn_count = 0
        self._ed3n_learning_integration = None
        self._ham_sync_task: Optional[asyncio.Task] = None
        self._ham_sync_interval: int = 3600
        # Strong references for fire-and-forget background tasks so they are
        # never garbage-collected mid-execution (asyncio docs pattern).
        self._background_tasks: set = set()
        self._vector_store = None
        self._ham_memory = None
        self._training_coordinator = None
        self._cl_state_dir = os.path.join(
            os.path.dirname(__file__), "..", "..", "..", "..", "data", "cl_state"
        )
        self._cultural_context = None
        self._knowledge_pipeline = None
        self._vector_store_backoff_until = 0.0
        self._vector_store_recent_fail = False
        self._repl_eda_context = False

    def _vector_store_backoff_active(self) -> bool:
        """True while vector enrichment backs off after a failure."""
        try:
            return time.time() < float(self._vector_store_backoff_until or 0.0)
        except Exception:
            return False

    def _spawn_background_task(self, coro) -> asyncio.Task:
        """Create a fire-and-forget task while keeping a strong reference.

        Un-referenced tasks may be garbage-collected mid-execution; the set
        holds them until completion (asyncio docs pattern).
        """
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    def _detect_drive_intent(self, text: str) -> Optional[str]:
        """Detect a Google Drive intent from user text via config keywords.

        Returns ``"google_drive"`` when a configured drive keyword matches,
        otherwise ``None``.
        """
        if not text:
            return None
        try:
            from core.config_loader import get_angela_config

            keywords = get_angela_config().get_intent_keywords("google_drive")
        except Exception:
            logger.debug("Failed to load Google Drive intent keywords", exc_info=True)
            keywords = []
        lowered = text.lower()
        for kw in keywords:
            if not kw:
                continue
            if kw.lower() in lowered:
                return "google_drive"
        return None

    @property
    def model_bus(self):
        """Return the ModelBus from the underlying LLM router, if available."""
        if self._llm_service and hasattr(self._llm_service, "model_bus"):
            return self._llm_service.model_bus
        return None

    def record_served_turn(self) -> None:
        """Abstain 閉環鉤子：把「正常送出」回合記進 LLM 路由器的近期窗口。

        棄權本體（Tier 1.5/1.6 honest refusal）已在路由器內自記 True；
        這裡只補分母（chat 回饋路徑對非棄權回答呼叫）。Lazy delegate——
        llm 服務缺席或無此方法時靜默跳過（best-effort 回饋路徑）。
        """
        llm = self._llm_service
        if llm is None:
            return
        recorder = getattr(llm, "record_served_turn", None)
        if recorder:
            recorder()

    @property
    def memory_manager(self):
        """HAM memory manager, owned by the underlying LLM router.

        ChatService never assigns ``self.memory_manager`` — the memory
        subsystem is created by ``AngelaLLMService._init_memory_enhancement()``.
        The API probes therefore read a missing attribute off the chat service
        and permanently reported ``{"initialized": false}`` for
        ``/context/summary``, ``/context/memory/recent`` and the system status
        card, even while HAM was live and answering queries.
        """
        llm = self._llm_service
        if llm is None:
            try:
                from services.llm import router as _router

                llm = _router._llm_service
            except Exception as exc:
                # 曾有同类 bug 让 HAM 活着却被报成未初始化（见 docstring）—必须留痕
                logger.warning(
                    "memory_manager probe failed (llm router unavailable): %s", exc, exc_info=True
                )
                return None
        return getattr(llm, "memory_manager", None)

    async def _ham_sync_loop(self) -> None:
        """Background task: sync ED3N dictionary to HAM memory periodically."""
        import random

        # Jitter prevents thundering herd when multiple instances start together
        while True:
            try:
                jitter = random.uniform(0, min(300, self._ham_sync_interval * 0.1))
                await asyncio.sleep(self._ham_sync_interval + jitter)
                if self._ed3n_learning_integration:
                    result = self._ed3n_learning_integration.synchronize_knowledge()
                    synced = result.get("synced", 0)
                    errors = result.get("errors", [])
                    if synced > 0:
                        logger.info("HAM sync: %d ED3N entries synchronized", synced)
                    if errors:
                        logger.warning("HAM sync errors: %s", errors[:3])
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("HAM sync loop error: %s", e, exc_info=True)

    async def _init_legacy_ed3n(self) -> None:
        """Init legacy ED3N continuous-learning pipeline (ANGELA_LEGACY_ED3N=1)."""
        if os.environ.get("ANGELA_LEGACY_ED3N") != "1":
            return
        try:
            from ai.ed3n.continuous_learning import ContinuousLearningPipeline
            from ai.ed3n.ed3n_engine import ED3NEngine

            engine = ED3NEngine.get_shared()
            from ai.ed3n.ed3n_trainer import ED3NTrainer

            trainer = ED3NTrainer(engine)
            state_path = os.path.join(self._cl_state_dir, "cl_state.json")
            if await asyncio.to_thread(os.path.exists, state_path):
                self._continuous_learning = ContinuousLearningPipeline.load(
                    self._cl_state_dir, engine=engine, trainer=trainer
                )
                logger.info("Loaded CL state from %s", state_path)
            else:
                self._continuous_learning = ContinuousLearningPipeline(
                    engine=engine,
                    trainer=trainer,
                    growth_interval=15,
                    train_interval=50,
                    min_examples_for_train=30,
                )
                engine._continuous_learning = self._continuous_learning
            logger.info("CLP wired into ED3NEngine for _maybe_learn()")
        except Exception as e:
            logger.warning("Continuous learning init skipped: %s", e)

    async def _init_training_coordinator(self) -> None:
        """Init TrainingCoordinator for domain training orchestration."""
        try:
            from api.lifespan import get_training_coordinator

            self._training_coordinator = get_training_coordinator()
            logger.info("TrainingCoordinator wired into ChatService")
        except Exception as e:
            logger.warning("TrainingCoordinator not available: %s", e, exc_info=True)

    async def _init_garden_learner(self) -> None:
        """Init the GARDEN engine — the *structure learner*.

        The GARDEN is no longer the answering engine (the unified engine is,
        and the LLM is the best of all), but it is still the only component
        that can learn **how to phrase** an answer: it learns the structure
        of an exchange ("我今天好累" → "辛苦啦！…") and recalls it later.

        That is the difference between a canned reply and a *personal* one,
        and it is what lets the project speak without an LLM: the agent
        answers in the way it was taught.
        """
        try:
            from ai.garden.garden_engine import GARDENEngine

            self._garden_engine = GARDENEngine(compatibility_mode=True)
            self._garden_engine.load_presets()
            logger.info("GARDEN structure learner initialized")
        except Exception as e:
            logger.warning("GARDEN engine init skipped: %s", e)

    async def _init_ed3n_learning_integration(self) -> None:
        """Init ED3N learning integration for HAM sync (Phase 5.2)."""
        try:
            from ai.ed3n.learning_integration import ED3NLearningIntegration

            cl_engine = self._continuous_learning.engine if self._continuous_learning else None
            self._ed3n_learning_integration = ED3NLearningIntegration(engine=cl_engine)
            logger.info("ED3N learning integration initialized")
        except Exception as e:
            logger.warning("ED3N learning integration init skipped: %s", e)

    async def _init_vector_store(self) -> None:
        """Init VectorMemoryStore for semantic memory retrieval (Phase 5.3)."""
        try:
            from ai.memory.vector_store import get_vector_store

            # Single-owner accessor: ChatService and every other writer (e.g.
            # LearningHandler persisting a user-taught fact) share one store.
            self._vector_store = get_vector_store()
            logger.info(
                "VectorStore initialized (backend=%s, %d vectors)",
                getattr(self._vector_store, "backend_type", "?"),
                getattr(self._vector_store, "vector_count", 0),
            )
        except Exception as e:
            logger.warning("VectorStore init skipped: %s", e)

    async def _init_ham_memory(self) -> None:
        """Init HAM memory for template-based retrieval (Phase 5.3)."""
        try:
            from core.backbone import get_backbone

            self._ham_memory = get_backbone().memory("ham")
            stats = self._ham_memory.get_stats()
            logger.info(
                "HAM memory initialized: %d templates, %d conversations",
                stats.get("template_count", 0),
                stats.get("conversation_count", 0),
            )
        except Exception as e:
            logger.warning("HAM memory init skipped: %s", e)

    async def _init_cultural_context(self) -> None:
        """Init CulturalContextModule."""
        try:
            from ai.context.cultural_context import CulturalContextModule

            self._cultural_context = CulturalContextModule()
            logger.info("CulturalContextModule initialized")
        except Exception as e:
            logger.warning("CulturalContextModule init skipped: %s", e, exc_info=True)

    async def _init_knowledge_pipeline(self) -> None:
        """Init KnowledgePipeline for pre-LLM local data lookup (§X #268)."""
        try:
            from ai.memory.grounded_knowledge import GroundedKnowledgeStore
            from ai.meta.knowledge_pipeline import KnowledgePipeline
            from ai.reasoning.planning_engine import PlanningEngine
            from services.math_verifier import MathVerifier
            from services.weather_service import WeatherService

            self._knowledge_pipeline = KnowledgePipeline(
                math_verifier=MathVerifier(),
                weather_service=WeatherService(),
                ham_memory=self._ham_memory,
                grounded_knowledge=GroundedKnowledgeStore(),
                planning_engine=PlanningEngine(),
            )
            logger.info("KnowledgePipeline initialized for pre-LLM lookup")
        except Exception as e:
            self._knowledge_pipeline = None
            logger.warning("KnowledgePipeline init skipped: %s", e)

    async def _schedule_ed3n_warmup(self) -> None:
        """Warm up ED3N dictionary (loads 460k entries) in background."""
        try:
            from ai.ed3n.ed3n_engine import ED3NEngine

            if os.environ.get("ANGELA_LEGACY_ED3N") == "1":
                self._spawn_background_task(
                    asyncio.to_thread(lambda: ED3NEngine.get_shared(load_trained=True).warm_up())
                )
                logger.info("ED3N dictionary warm-up scheduled (460k entries)")
        except Exception as e:
            logger.debug("ED3N warm-up skipped: %s", e)

    async def _register_learning_pipelines(self) -> None:
        """Register mid-layer learning coordinators (§5.5.2) into backbone."""
        try:
            from core.backbone import get_backbone

            backbone = get_backbone()
            backbone.register_learning("continuous", self._process_continuous_learning)
            backbone.register_learning("garden", self._process_garden_learning)
            logger.info("Learning pipelines registered into backbone coordinator")
        except Exception as exc:
            logger.warning("Backbone learning registration skipped: %s", exc, exc_info=True)

    async def initialize(self) -> None:
        if self._initialized:
            return
        if self._llm_service is None:
            from services.llm.router import get_llm_service

            self._llm_service = await get_llm_service()
        # Legacy ED3N continuous-learning: OFF by default — the unified engine
        # is the text core now. Set ANGELA_LEGACY_ED3N=1 to re-enable.
        import os as _os

        os = _os  # rebind for helpers

        await self._init_legacy_ed3n()
        await self._init_training_coordinator()
        await self._init_garden_learner()
        await self._init_ed3n_learning_integration()
        await self._init_vector_store()
        await self._init_ham_memory()
        await self._init_cultural_context()
        await self._init_knowledge_pipeline()
        await self._schedule_ed3n_warmup()

        self._initialized = True
        logger.info("ChatService initialized")
        await self._register_learning_pipelines()
        # Start periodic HAM sync background task (Phase 5.2)
        if self._ed3n_learning_integration:
            self._ham_sync_task = asyncio.create_task(self._ham_sync_loop())

    async def _try_repl_hardware_agent(
        self, user_message: str, context: Dict[str, Any]
    ) -> Optional[Any]:
        if context.get("conversation_path") != "repl":
            return None
        try:
            from ai.agents.agent_orchestrator import AgentOrchestrator

            is_ai_card = AgentOrchestrator.is_ai_card_request(user_message)
            is_followup = self._repl_eda_context and AgentOrchestrator.is_eda_followup_request(
                user_message
            )
            if not (AgentOrchestrator.is_eda_request(user_message) or is_followup):
                self._repl_eda_context = False
                return None
            if is_followup:
                context["_eda_followup"] = True
            from api.lifespan import get_agent_manager

            manager = get_agent_manager()
            if manager is None:
                return None
            route_result = await AgentOrchestrator(agent_manager=manager).route_task(
                user_message, context
            )
            primary = route_result.get("results", [{}])[0]
            agent_result = primary.get("result") or {}
            inner = agent_result.get("result") if isinstance(agent_result, dict) else None
            if not isinstance(inner, dict):
                return None
            if inner.get("status") in {"error", "unavailable", "failed"}:
                return None
            text = inner.get("message") or str(inner)
            self._repl_eda_context = bool(is_ai_card or is_followup)
            from core.interfaces.protocols import LLMResponse

            return LLMResponse(
                text=text,
                backend="specialized_agent",
                model=primary.get("agent", "agent"),
                confidence=0.9,
                metadata={"agent": primary.get("agent", "agent")},
            )
        except Exception as exc:
            logger.warning("REPL hardware agent routing unavailable: %s", exc)
            return None

    async def generate_response(
        self, user_message: str, user_name: str = "", context: Optional[dict] = None
    ):
        """Generate Angela's response to a user message."""
        if not self._initialized:
            await self.initialize()

        from services.llm.context_scheduler import get_context_scheduler

        merged_context = context or {}
        merged_context.setdefault("user_name", user_name)

        # ExecutionGate ownership lives at the request entry point:
        # api.routes.chat_routes._handle_chat_request → _handle_execution_gate
        # (shared by the HTTP route and the REPL through GateExecutionOwner).
        # ChatService only generates text; it never executes side effects, so a
        # direct caller cannot bypass the gate by reaching this method.
        preprocessing_plan = get_context_scheduler().plan_query(user_message, merged_context)

        if preprocessing_plan.allow_context_enrichment:
            merged_context = self._inject_cultural_context(merged_context, user_message)
            merged_context = await self._inject_memory_context(merged_context, user_message)
            merged_context, mm_adapter = await self._inject_multimodal_context(
                merged_context, user_message
            )
            merged_context = self._inject_grounded_context(merged_context, user_message)
            merged_context = await self._maybe_search_and_ground(user_message, merged_context)
        else:
            mm_adapter = None

        if preprocessing_plan.allow_specialized_agents:
            hardware_response = await self._try_repl_hardware_agent(user_message, merged_context)
            if hardware_response is not None:
                return hardware_response

        # Pre-LLM knowledge lookup (§X #268): try local data sources first
        if self._knowledge_pipeline and preprocessing_plan.allow_knowledge_pipeline:
            try:
                local_answer = await self._knowledge_pipeline.query(user_message, merged_context)
                if local_answer and local_answer.get("answer"):
                    return {
                        "response": local_answer["answer"],
                        "text": local_answer["answer"],
                        "response_text": local_answer["answer"],
                        "source": local_answer.get("source", "knowledge_pipeline"),
                        "confidence": local_answer.get("confidence", 0.9),
                        "emotion": merged_context.get("emotion", "neutral"),
                        "emotion_intensity": merged_context.get("emotion_intensity", 0.5),
                        "backend": "knowledge_pipeline",
                        "route": "knowledge",
                        "hit_score": local_answer.get("confidence", 0.9),
                        "hit_source": local_answer.get("source", "local"),
                    }
            except Exception as e:
                # Whole-pipeline failure (not a mere miss) must be visible:
                # silent fallback to LLM hallucination hides regressions.
                logger.warning("KnowledgePipeline query failed: %s", e, exc_info=True)

        response = await self._llm_service.generate_response(user_message, merged_context)
        if response is None:
            logger.warning("LLM generate_response returned None")
            return None
        response = self._post_process_response(response, merged_context)

        await self._process_multimodal_output(response, merged_context, mm_adapter)
        await self._process_learning(user_message, response, merged_context)
        self._schedule_grounded_learning(user_message, response)
        await self._store_interaction_memories(user_message, response, merged_context)

        return response

    def _inject_cultural_context(self, merged_context: dict, user_message: str) -> dict:
        if self._cultural_context is None:
            return merged_context
        try:
            lang = merged_context.get("language", "")
            enriched = self._cultural_context.enrich_context(
                merged_context, user_message, language_code=lang
            )
            return dict(enriched) if isinstance(enriched, dict) else merged_context
        except Exception as e:
            logger.warning("Cultural context enrichment skipped: %s", e, exc_info=True)
        return merged_context

    def _build_rag_entries(self, docs, distances) -> list:
        """Convert vector-store hits into structured retrieved_context entries."""
        rag_entries = []
        for i, d in enumerate(docs):
            if not d or not isinstance(d, str):
                continue
            distance = distances[i] if i < len(distances) else 1.0
            relevance = max(0.0, 1.0 - float(distance))
            rag_entries.append(
                {
                    "role": "long_term_memory",
                    "content": str(d)[:200],
                    "relevance": round(relevance, 3),
                }
            )
        return rag_entries

    def _vector_backoff(self, reason: str) -> None:
        self._vector_store_backoff_until = time.time() + 300.0
        self._vector_store_recent_fail = True
        logger.warning(reason)

    async def _inject_vector_context(self, merged_context: dict, user_message: str) -> None:
        """Vector search enrichment with tight timeout + backoff."""
        if self._vector_store is None or self._vector_store_backoff_active():
            return
        try:
            # Vector search is an enrichment only — never block the answer
            # path. Some backends (e.g. chromadb PersistentClient) are
            # pathologically slow to query in certain environments, so bind
            # it tightly and degrade gracefully when it overruns. On timeout
            # the backend backs off (not permanent: a transient stall must
            # not kill semantic memory for the process lifetime). The
            # underlying thread keeps the worker lock even after cancel,
            # so the backoff window (5min) lets it drain before retrying.
            # Role memory is a hard partition (P1-4): the namespace rides in the
            # chat context, so a role turn never recalls another role's rows.
            # Unscoped turns call the legacy 2-arg form on purpose — stores that
            # predate `namespace` (and test doubles) keep working untouched.
            _namespace = merged_context.get("_memory_namespace")
            _search = (
                self._vector_store.semantic_search(user_message, 3)
                if _namespace is None
                else self._vector_store.semantic_search(user_message, 3, None, _namespace)
            )
            vs_results = await asyncio.wait_for(_search, timeout=1.0)
            self._vector_store_recent_fail = False
            docs = vs_results.get("documents", [[]])[0]
            distances = vs_results.get("distances", [[]])[0]
            knowledge = [str(d)[:200] for d in docs if d and isinstance(d, str)]
            if knowledge:
                merged_context["dictionary_context"] = knowledge
                # RAG wiring: surface the SAME long-term semantic hits as
                # structured retrieved_context entries so prompt_builder
                # injects them for the LLM (previously they only reached
                # dictionary_context and open-domain answers could not
                # cite accumulated knowledge).
                rag_entries = self._build_rag_entries(docs, distances)
                if rag_entries:
                    existing = merged_context.get("retrieved_context") or []
                    merged_context["retrieved_context"] = existing + rag_entries
        except asyncio.TimeoutError:
            self._vector_backoff(
                "VectorStore query exceeded 1.0s budget; backing off vector "
                "enrichment for 5min to keep the answer path responsive"
            )
        except Exception as e:
            self._vector_backoff(f"VectorStore query failed; backing off: {e}")
            logger.debug("VectorStore failure detail", exc_info=True)

    async def _inject_ham_context(self, merged_context: dict, user_message: str) -> None:
        """HAM template retrieval enrichment."""
        if self._ham_memory is None:
            return
        try:
            ham_results = await self._ham_memory.retrieve_response_templates(
                user_message, top_k=3, min_score=0.3
            )
            memories = []
            for tpl, score in ham_results:
                content = tpl.get("content", "")
                if content:
                    memories.append(f"[past:{score:.2f}] {str(content)[:200]}")
            if memories:
                merged_context["conversation_memory"] = memories
        except Exception as e:
            logger.warning("HAM memory query failed: %s", e, exc_info=True)

    async def _inject_memory_context(self, merged_context: dict, user_message: str) -> dict:
        await self._inject_vector_context(merged_context, user_message)
        await self._inject_ham_context(merged_context, user_message)
        if "dictionary_context" in merged_context or "conversation_memory" in merged_context:
            logger.debug(
                "Memory context injected: dict=%d, conv=%d",
                len(merged_context.get("dictionary_context", [])),
                len(merged_context.get("conversation_memory", [])),
            )
        return merged_context

    async def _inject_multimodal_context(self, merged_context: dict, user_message: str):
        image_analysis = merged_context.get("image_analysis")
        mm_adapter = None
        if image_analysis and isinstance(image_analysis, dict):
            image_data = image_analysis.get("image_data")
            if image_data:
                try:
                    from ai.multimodal.multimodal_ed3n_adapter import MultimodalED3NAdapter

                    mm_adapter = MultimodalED3NAdapter()
                    mm_adapter.index_image_for_retrieval(
                        image_data,
                        key=f"chat_{abs(hash(image_data[:100])) & 0xFFFFFFFF:08x}",
                        label=merged_context.get("user_name", "user"),
                        metadata={"source": "chat_service", "message": user_message[:100]},
                    )
                    merged_context = mm_adapter.inject_into_context(
                        merged_context, image_data=image_data, top_k=3
                    )
                except Exception as e:
                    logger.warning(
                        "Multimodal retrieval failed (non-critical): %s", e, exc_info=True
                    )
        return merged_context, mm_adapter

    def _inject_grounded_context(self, merged_context: dict, user_message: str) -> dict:
        """Inject VERIFIED grounded-knowledge snippets (cheap local lookup)."""
        try:
            from ai.memory.grounded_learning_manager import get_grounded_learning_manager

            block = get_grounded_learning_manager().get_grounded_context(user_message)
            if block:
                merged_context["grounded_context"] = block
                logger.debug("Grounded context injected (%d chars)", len(block))
        except Exception as e:
            logger.warning("Grounded context injection skipped: %s", e, exc_info=True)
        return merged_context

    def _format_search_lines(self, usable: list, ws_top: int) -> str:
        """Format usable web-search hits into prompt-ready lines."""
        lines = []
        for r in usable[:ws_top]:
            title = r.get("title", "")
            snippet = (r.get("snippet") or "").strip()
            url = r.get("url", "")
            line = f"- {title}"
            if snippet:
                line += f": {snippet}"
            if url:
                line += f" ({url})"
            lines.append(line)
        return "\n".join(lines)

    async def _maybe_search_and_ground(self, user_message: str, merged_context: dict) -> dict:
        """Proactively web-search to ground an uncertain factual query.

        Only triggers when: (1) the query looks like a factual question, (2) we have
        NO verified knowledge for it yet (grounded_context empty), and (3) it is not an
        explicit search intent (WebSearchHandler owns those). The search result is
        injected as ``web_search_context`` for THIS answer and stored as VERIFIED knowledge
        so future identical queries skip the live search.

        Runs with a tight timeout so the answer path stays within seconds. Any failure
        is swallowed - the LLM still answers unaugmented.
        """
        try:
            from ai.memory.claim_extractor import is_searchable_query

            if not is_searchable_query(user_message):
                return merged_context
            # already have verified knowledge -> no need to search again
            if merged_context.get("grounded_context"):
                return merged_context

            from ai.memory.grounded_learning_manager import get_grounded_learning_manager
            from core.tools.web_search_tool import WebSearchTool

            tool = WebSearchTool()
            ws_cfg: Dict[str, Any] = {}
            try:
                from core.system.config.tiered_loader import get_config

                _llm_cfg = get_config("system/llm")
                ws_cfg = (_llm_cfg or {}).get("web_search", {}) or {}
            except Exception as e:
                logger.warning("Web search config not available: %s", e, exc_info=True)
            ws_timeout = float(ws_cfg.get("timeout", 2.5))
            ws_top = int(ws_cfg.get("max_results", 3))
            results = await asyncio.wait_for(
                asyncio.to_thread(tool.search, user_message, ws_top), timeout=ws_timeout
            )
            usable = [r for r in results if isinstance(r, dict) and "error" not in r]
            if not usable:
                return merged_context

            merged_context["web_search_context"] = self._format_search_lines(usable, ws_top)

            # remember as verified knowledge (sources = the search hits)
            get_grounded_learning_manager().learn_verified_from_search(user_message, usable)
            logger.debug("Proactive web grounding applied (%d results)", len(usable))
        except Exception as e:
            logger.warning("Proactive web grounding skipped: %s", e, exc_info=True)
        return merged_context

    async def _process_multimodal_output(self, response, merged_context: dict, mm_adapter) -> None:
        if mm_adapter is None or not merged_context.get("multimodal_entries"):
            return
        try:
            top_entry = merged_context["multimodal_entries"][0]
            latent = top_entry.get("vector")
            if latent and len(latent) >= 64:
                from ai.multimodal.multimodal_bridge import MultimodalBridge

                bridge = MultimodalBridge()
                decoded_img = bridge.decode_latent_to_image(latent[:64])
                if decoded_img is not None:
                    buf = io.BytesIO()
                    decoded_img.save(buf, format="PNG")
                    response.metadata["generated_image"] = buf.getvalue().hex()
                decoded_wav = bridge.decode_latent_to_waveform(latent[:64])
                if decoded_wav is not None:
                    response.metadata["generated_audio"] = decoded_wav[:16000]
        except Exception as e:
            logger.warning("Multimodal decode output failed (non-critical): %s", e, exc_info=True)

    def _answering_engine(self):
        """The engine that answers in native-only mode (the `unified` backend).

        The chat-time learning used to target the ED3N／GARDEN engines, which
        are **not** the model that answers (the unified engine is) — so the
        dialogue taught a model nobody listened to, and "learning" was
        disconnected from the answers. This is the model the learning has to
        reach.
        """
        try:
            llm = getattr(self, "_llm_service", None)
            if llm is None:
                from services.llm import router as _router

                llm = getattr(_router, "_llm_service", None)
            if llm is None:
                return None
            backends = getattr(llm, "backends", {}) or {}
            for backend in backends.values():
                engine = getattr(backend, "_engine", None)
                if engine is not None and hasattr(engine, "core"):
                    return engine
        except Exception as exc:
            logger.debug("answering engine lookup failed: %s", exc)
        return None

    @staticmethod
    def _is_canned_backend(backend: str) -> bool:
        """Canned/reflex/memory-quote backends must not be taught back."""
        if "template" in backend or "reflex" in backend or "local-fallback" in backend:
            return True
        # A quote from memory: teaching quotes teaches retrieval, and a wrong
        # quote compounds (the next answer is learned from the wrong one).
        return backend.startswith("memory") or "recall" in backend

    def _teach_answering_model(
        self, user_message: str, response_text: str, response: Any = None
    ) -> None:
        """Teach the answering model from one exchange.

        The unified engine holds the neural retrieval layer (the SLS gradient
        SemanticQA) and the statistical core — both are in the answering
        path, so a taught pair is retrievable **by the same engine that
        answers**. The pairs accumulate (the SLS layer retrains from the whole
        set), bounded so a long conversation cannot grow without limit.

        **不教罐頭句**：把 AI 自己剛講的固定句當成「教材」，模型學到的只是那
        句話（自我石化 ✗），不是對話裡學到的東西。只有真正有內容的回答
        （事實、檢索結果）才值得教。
        """
        text = (response_text or "").strip()
        if not text:
            return
        backend = str(getattr(response, "backend", "") or "").lower()
        route = str(getattr(response, "route", "") or "").lower()
        if self._is_canned_backend(backend):
            return
        engine = self._answering_engine()
        if engine is None:
            return
        try:
            qa = getattr(engine, "semantic_qa", None)
            if qa is None:
                from ai.unified_engine.semantic_qa import SemanticQA

                qa = SemanticQA()
                engine.semantic_qa = qa
            pairs = getattr(engine, "_taught_pairs", None)
            if not isinstance(pairs, list):
                pairs = []
                engine._taught_pairs = pairs
            pairs.append((user_message, text))
            if len(pairs) > 200:
                del pairs[:-200]
            # The SLS layer is **not** retrained here: its projection pairs the
            # wrong questions ("豆腐…" ↔ "大卡…"), so the taught pairs are
            # recalled by the encoder instead (the same contact the neural
            # bridge uses) and the SLS keeps its trained facts.
            core = getattr(engine, "core", None)
            if core is not None and hasattr(core, "learn_batch"):
                core.learn_batch([f"{user_message}\n{text}"])
        except Exception as exc:
            logger.debug("teaching the answering model failed: %s", exc)

    async def _process_learning(self, user_message: str, response, merged_context: dict) -> None:
        """統一經中層 LearningCoordinator 觸發學習（§5.5.2）。

        若 backbone 單例可用則經 `backbone.trigger_learning()` 依序執行
        已註冊 learners；否則 fallback 到原本的內嵌觸發（保持行為不倒退）。
        """
        # Mainline dispatch: an explicit "train me" request becomes a *trainable*
        # (input, output) sample in the TrainingCoordinator queue. Before this,
        # dispatch() had no production caller at all, so the priority queue never
        # received anything and the "sorted training execution" path was
        # unreachable end to end.
        try:
            from services.mainline_dispatcher import DispatchIntent as _DispatchIntent
            from services.mainline_dispatcher import dispatch as _mainline_dispatch

            decision = _mainline_dispatch(
                {"text": user_message},
                training_coordinator=self._training_coordinator,
                response_text=response.text,
            )
            if decision.intent is _DispatchIntent.TRAIN:
                self._apply_training_outcome(response, merged_context)
        except Exception as exc:
            logger.debug("Mainline dispatch failed (non-fatal): %s", exc, exc_info=True)

        try:
            from core.backbone import get_backbone

            backbone = get_backbone()
        except Exception as exc:
            logger.debug("Backbone unavailable, using inline learning trigger: %s", exc)
            backbone = None
        # The model that answers must learn from the exchange (the neural
        # retrieval + the statistical core), not only the legacy engines.
        try:
            response_text = str(getattr(response, "text", "") or "")
            if response_text and _should_garden_learn(user_message, response):
                self._teach_answering_model(user_message, response_text, response)
        except Exception as exc:
            logger.debug("answering-model teaching skipped: %s", exc)

        if backbone is not None:
            await backbone.trigger_learning(user_message, response, merged_context)
            return
        await self._process_continuous_learning(user_message, response, merged_context)
        await self._process_garden_learning(user_message, response)

    def _apply_training_outcome(self, response, merged_context: dict) -> None:
        """Tell the user the truth about a "train me" request.

        A queued sample is not a trained model. With the legacy learners off (the
        default) the sample is accepted and delivered, but nothing learns — so the
        reply must say so instead of letting the LLM imply it learned.
        """
        status = self.learning_status()
        merged_context["_training_requested"] = True
        merged_context["_training_effective"] = status["active"]
        merged_context["_training_status"] = status
        if status["active"]:
            note = "（已加入訓練佇列，會由持續學習消化。）"
        else:
            note = (
                "（注意：持續學習目前未啟用，這則訊息只會被記錄，"
                f"不會真的訓練模型；設定 {status['enable_env']}=1 可啟用。）"
            )
        text = getattr(response, "text", "") or ""
        if text and note not in text:
            try:
                response.text = f"{text.rstrip()}\n{note}"
            except Exception as exc:  # pragma: no cover - defensive
                logger.debug("Could not append training note: %s", exc)

    def learning_status(self) -> Dict[str, Any]:
        """Which learners are actually able to learn right now.

        The legacy ED3N pipeline and the legacy GARDEN engine are both opt-in
        (``ANGELA_LEGACY_ED3N=1``; the unified engine is the text core now), so in
        a default run both learners are registered but inert. Anything that
        claims "I learned from that" must consult this instead of assuming.
        """
        return {
            "continuous": self._continuous_learning is not None,
            "garden": self._garden_engine is not None,
            "active": bool(self._continuous_learning or self._garden_engine),
            "enable_env": "ANGELA_LEGACY_ED3N",
        }

    async def _process_continuous_learning(
        self, user_message: str, response, merged_context: dict
    ) -> None:
        if not self._continuous_learning:
            return
        try:
            if not _training_quarantine_pass(response):
                logger.debug("Skipping continuous learning — quarantined response")
                return
            if self._training_coordinator:
                if await self._training_coordinator.should_skip("general", user_message):
                    logger.debug("Skipping continuous learning — duplicate input")
                    return
            await self._continuous_learning.process_interaction_async(
                user_message, response.text, merged_context
            )
            if self._training_coordinator:
                await self._training_coordinator.record_training(
                    "general",
                    "ed3n",
                    1,
                    0.5,
                    [
                        {
                            "input": user_message,
                            "output": response.text,
                            "provenance": "live-turn/quarantine-pass",
                            "model": _garden_field(response, "model"),
                            "backend": _garden_field(response, "backend"),
                        }
                    ],
                )
        except Exception as e:
            logger.warning("Continuous learning interaction failed: %s", e)

    async def _process_garden_learning(
        self, user_message: str, response, context: Optional[dict] = None
    ) -> None:
        if not self._garden_engine:
            return
        if not _should_garden_learn(user_message, response):
            return
        try:
            if self._training_coordinator:
                if await self._training_coordinator.should_skip("knowledge", user_message):
                    logger.debug("Skipping GARDEN learning — duplicate input")
                    return
            self._garden_engine.learn_from_interaction(user_message, response.text)
            self._garden_learn_count += 1
            if self._training_coordinator:
                await self._training_coordinator.record_training(
                    "knowledge",
                    "garden",
                    1,
                    0.5,
                    [
                        {
                            "input": user_message,
                            "output": response.text,
                            "provenance": "live-turn/quarantine-pass",
                            "model": _garden_field(response, "model"),
                            "backend": _garden_field(response, "backend"),
                        }
                    ],
                )
            if self._garden_learn_count % 100 == 0:
                garden_state_dir = os.path.join(self._cl_state_dir, "garden_state")
                await asyncio.to_thread(os.makedirs, garden_state_dir, exist_ok=True)
                await asyncio.to_thread(self._garden_engine.save, garden_state_dir)
                logger.info("GARDEN engine saved after %d interactions", self._garden_learn_count)
        except Exception as e:
            logger.warning("GARDEN learning failed: %s", e, exc_info=True)

    def _schedule_grounded_learning(self, user_message: str, response) -> None:
        """Fire-and-forget: extract claims and verify them in the background.

        Must NOT be awaited — verification runs web searches off the answer
        path so the user-perceived latency stays within seconds.
        """
        try:
            from ai.memory.grounded_learning_manager import get_grounded_learning_manager

            mgr = get_grounded_learning_manager()
            resp_text = getattr(response, "text", str(response))
            self._spawn_background_task(mgr.queue_claims(user_message, resp_text))
        except Exception as e:
            logger.warning("Grounded learning schedule skipped: %s", e, exc_info=True)

    async def _build_memory_metadata(
        self, content: str, context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Compose stored-memory metadata: current emotion + scored importance.

        /context/memory/recent reads these keys straight off the record; before
        this they were never written, so every row in the MemoryViewer panel
        showed ``emotion: ""`` / ``importance: 0.0`` (reproduced live 2026-10-13).
        Importance comes from the existing HAM scorer, awaited here because the
        store path is already async — the synchronous facade calls
        ``asyncio.run()`` and would raise inside the running event loop.
        """
        metadata: Dict[str, Any] = {}

        raw_emotion = (context or {}).get("emotion") if isinstance(context, dict) else None
        if isinstance(raw_emotion, dict):
            emotion_name = raw_emotion.get("emotion")
        elif isinstance(raw_emotion, str):
            emotion_name = raw_emotion
        else:
            emotion_name = None
        if emotion_name:
            metadata["emotion"] = str(emotion_name)

        try:
            from ai.memory.ham_memory.ham_importance_scorer import ImportanceScorer

            metadata["importance"] = float(await ImportanceScorer().calculate(content, metadata))
        except Exception as e:
            logger.debug("Memory importance scoring skipped: %s", e, exc_info=True)
        return metadata

    async def _store_interaction_memories(
        self, user_message: str, response, context: Optional[Dict[str, Any]] = None
    ) -> None:
        # Vector-store writes are best-effort and must NOT block the answer path.
        # chromadb PersistentClient.add can take several seconds in some
        # environments, so we offload it to a background task (fire-and-forget),
        # mirroring how grounded-learning verification is already decoupled.
        if not response:
            return
        await self._persist_conversation_text(user_message, response.text, context)

    async def store_gate_interaction(
        self, user_message: str, response_text: str, context: Optional[Dict[str, Any]] = None
    ) -> None:
        """Persist a gate-executed interaction into the same memory stores.

        Gate shortcuts (web_search 等) 在 generate_response 之前就 return，
        跳過了 ``_store_interaction_memories``——研究結果原本不進
        HAM/vector 記憶（audit 2026-10-18：/context/memory/recent 對研究
        查詢 grep=0，普通對話有存）。此方法讓 gate 捷徑寫入同一批 store。
        """
        if not response_text:
            return
        await self._persist_conversation_text(user_message, response_text, context)

    async def _persist_conversation_text(
        self, user_text: str, assistant_text: str, context: Optional[Dict[str, Any]] = None
    ) -> None:
        """Shared write path for conversation memory (generate + gate 捷徑)."""
        _namespace = (context or {}).get("_memory_namespace")
        if self._vector_store is not None:
            try:
                import uuid as _uuid

                memory_id = f"chat_{_uuid.uuid4().hex[:12]}"
                content = f"User: {user_text}\nAngela: {assistant_text}"
                # Unscoped turns keep the legacy 3-arg call: custom stores that
                # predate `namespace` must not break for non-role chats.
                if _namespace is None:
                    _write = self._vector_store.add_memory(
                        memory_id, content, {"type": "conversation"}
                    )
                else:
                    _write = self._vector_store.add_memory(
                        memory_id, content, {"type": "conversation"}, namespace=_namespace
                    )
                self._spawn_background_task(_write)
            except Exception as e:
                logger.warning("VectorStore memory store failed: %s", e, exc_info=True)
        if getattr(self._llm_service, "enable_memory_enhancement", False):
            try:
                mm = getattr(self._llm_service, "memory_manager", None)
                if mm:
                    metadata = await self._build_memory_metadata(
                        f"{user_text}\n{assistant_text}", context
                    )
                    _remember = {
                        "raw_data": {"user": user_text, "assistant": assistant_text},
                        "data_type": "conversation",
                        "metadata": metadata,
                    }
                    if _namespace is not None:
                        _remember["namespace"] = _namespace
                    self._spawn_background_task(mm.store_experience(**_remember))
            except Exception as e:
                logger.warning("Memory store failed: %s", e, exc_info=True)

    def _post_process_response(self, response, context: dict):
        """Enrich response with biological/emotional state context.

        Stores bio_state snapshot in response metadata for all routes.
        Does NOT modify the response text — enrichment is metadata-only.
        """
        if not response or not response.text:
            return response

        bio_state = context.get("bio_state")
        emotion = context.get("emotion")

        if bio_state and hasattr(response, "bio_state"):
            response.bio_state = bio_state

        if emotion:
            if hasattr(response, "emotion"):
                response.emotion = emotion.get("emotion", "neutral")
            if hasattr(response, "emotion_confidence"):
                response.emotion_confidence = emotion.get("confidence", 0.5)
            if hasattr(response, "emotion_intensity"):
                response.emotion_intensity = emotion.get("intensity", 0.5)

        if response.metadata is None:
            response.metadata = {}
        response.metadata["bio_enriched"] = bool(bio_state)

        return response

    async def generate_text(
        self,
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        system_prompt: Optional[str] = None,
    ) -> Optional[str]:
        """Generate text via the underlying LLM service.

        Proxies to AngelaLLMService.generate_text() for use by
        document_router and other subsystems that need raw text
        generation without full chat context injection.
        """
        if not self._llm_service:
            logger.warning("ChatService.generate_text: LLM service not available")
            return None
        # C-param：AL 的內生相位進入請求參數（`core/life/al_generation_params`）。
        # 快照讀不到／冇 rhythm → 原值不動，這條路徑的行為與以前逐位相同。
        try:
            from core.life.al_generation_params import modulate
            from core.life.al_state import get_al_state

            mod = modulate(temperature, max_tokens, get_al_state())
            temperature, max_tokens = mod.temperature, mod.max_tokens
            if mod.source:
                logger.debug("[C-param] %s", mod.as_dict())
        except Exception as exc:  # AL 不在 → 不調制，不靜默改值
            logger.debug("AL generation modulation unavailable: %s", exc)
        try:
            if not hasattr(self._llm_service, "generate_text"):
                logger.warning("ChatService.generate_text: LLM service has no generate_text method")
                return None
            return str(
                await self._llm_service.generate_text(
                    prompt=prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    system_prompt=system_prompt,
                )
            )
        except Exception as e:
            logger.warning("ChatService.generate_text failed: %s", e)
            return None

    async def _cancel_background_tasks(self) -> None:
        """Cancel tracked fire-and-forget background tasks (ED3N warm-up, memory writes)."""
        for task in list(self._background_tasks):
            task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)
            self._background_tasks.clear()

    async def _stop_ham_sync(self) -> None:
        """Stop HAM sync background task (Phase 5.2)."""
        if self._ham_sync_task:
            self._ham_sync_task.cancel()
            try:
                await self._ham_sync_task
            except asyncio.CancelledError:
                pass  # awaiting a task we just cancelled: CancelledError is the expected outcome

    async def _final_ham_sync(self) -> None:
        """Final HAM sync on shutdown."""
        if self._ed3n_learning_integration:
            try:
                result = self._ed3n_learning_integration.synchronize_knowledge()
                logger.info("Final HAM sync on shutdown: %d entries", result.get("synced", 0))
            except Exception as e:
                logger.warning("Final HAM sync failed: %s", e, exc_info=True)

    async def _save_cl_state(self) -> None:
        """Save continuous-learning state on shutdown."""
        if self._continuous_learning:
            report = self._continuous_learning.get_learning_report()
            logger.info("Continuous learning final report:\n%s", report)
            try:
                await asyncio.to_thread(self._continuous_learning.save, self._cl_state_dir)
            except Exception as e:
                logger.warning("Failed to save CL state: %s", e)

    async def _save_garden_state(self) -> None:
        """Save GARDEN engine state on shutdown."""
        if self._garden_engine:
            try:
                garden_state_dir = os.path.join(self._cl_state_dir, "garden_state")
                await asyncio.to_thread(os.makedirs, garden_state_dir, exist_ok=True)
                await asyncio.to_thread(self._garden_engine.save, garden_state_dir)
                logger.info("GARDEN engine saved on shutdown")
            except Exception as e:
                logger.warning("Failed to save GARDEN state: %s", e)

    async def shutdown(self) -> None:
        self._initialized = False
        await self._cancel_background_tasks()
        await self._stop_ham_sync()
        await self._final_ham_sync()
        await self._save_cl_state()
        await self._save_garden_state()
        logger.info("ChatService shutdown")


# Backward-compatible alias (historical public name).
AngelaChatService = ChatService

__all__ = ["ChatService", "AngelaChatService"]
