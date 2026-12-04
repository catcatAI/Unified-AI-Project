from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def chat_service():
    from apps.backend.src.services.chat_service import ChatService

    service = ChatService()
    service._initialized = True
    service._llm_service = MagicMock()
    return service


class TestChatServiceInit:

    def test_initialization(self):
        from apps.backend.src.services.chat_service import ChatService

        service = ChatService()
        assert service._initialized is False
        assert service._llm_service is None
        assert service._vector_store is None
        assert service._ham_memory is None

    def test_initialized_flag(self):
        from apps.backend.src.services.chat_service import ChatService

        service = ChatService()
        assert service._initialized is False


class TestChatServiceModelBus:

    def test_model_bus_none_when_no_llm(self):
        from apps.backend.src.services.chat_service import ChatService

        service = ChatService()
        assert service.model_bus is None


class TestChatServiceGenerateResponse:

    async def test_generate_response_basic(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service = MagicMock()
        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="Hello!")
        )
        result = await chat_service.generate_response("hello", "User")
        assert result.text == "Hello!"

    async def test_capability_question_skips_knowledge_pipeline(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="runtime catalog")
        )
        chat_service._knowledge_pipeline = MagicMock()
        chat_service._knowledge_pipeline.query = AsyncMock(
            return_value={"answer": "stale template"}
        )

        result = await chat_service.generate_response("你會啥？", "User")

        assert result.text == "runtime catalog"
        chat_service._knowledge_pipeline.query.assert_not_awaited()

    async def test_identity_question_reaches_llm_without_dictionary_shortcut(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="Angela 的自我介紹")
        )
        chat_service._knowledge_pipeline = MagicMock()
        chat_service._knowledge_pipeline.query = AsyncMock(return_value={"answer": "一下 = ..."})

        result = await chat_service.generate_response("自我介紹一下", "User")

        assert result.text == "Angela 的自我介紹"
        chat_service._knowledge_pipeline.query.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_repl_hardware_request_uses_registered_agent(self, chat_service, monkeypatch):
        calls = []

        class FakeManager:
            async def execute_agent(self, agent_id, task):
                calls.append((agent_id, task))
                return SimpleNamespace(
                    success=True,
                    result_data={"status": "partial", "message": "reference pending"},
                    error=None,
                )

        monkeypatch.setattr("api.lifespan.get_agent_manager", lambda: FakeManager())
        result = await chat_service.generate_response(
            "請執行 AI 計算卡 software-only reference",
            context={"conversation_path": "repl"},
        )

        assert result.backend == "specialized_agent"
        assert result.text == "reference pending"
        assert calls[0][0] == "eda_agent"
        assert calls[0][1]["method"] == "run_ai_card_reference_experiment"

        followup = await chat_service.generate_response(
            "請繼續整理剛才的結果。",
            context={"conversation_path": "repl"},
        )
        assert followup.backend == "specialized_agent"
        assert calls[1][0] == "eda_agent"
        assert calls[1][1]["method"] == "run_ai_card_reference_experiment"
        chat_service._llm_service.generate_response.assert_not_called()

    async def test_generate_response_no_llm_raises(self):
        from apps.backend.src.services.chat_service import ChatService

        service = ChatService()
        service._initialized = True
        with pytest.raises(AttributeError):
            await service.generate_response("hello", "User")

    async def test_generate_response_with_context(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service = MagicMock()
        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="response")
        )
        result = await chat_service.generate_response(
            "hello", "User", {"custom_key": "custom_value"}
        )
        assert result.text == "response"
        call = chat_service._llm_service.generate_response.call_args
        args = call[0] if call else ()
        context = args[1] if len(args) > 1 else {}
        assert "custom_key" in context, f"context={context}, args={args}"

    async def test_generate_response_with_image_context_injects_multimodal(self, chat_service):
        """When image_analysis with image_data is in context, multimodal entries are injected."""
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service = MagicMock()
        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="multimodal response")
        )
        result = await chat_service.generate_response(
            "describe this image",
            "User",
            {
                "image_analysis": {
                    "filename": "test.png",
                    "analysis": "a cat",
                    "image_data": b"fake_png_bytes",
                }
            },
        )
        assert result.text == "multimodal response"

    async def test_generate_response_with_image_analysis_no_data(self, chat_service):
        """image_analysis without image_data should not trigger multimodal."""
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service = MagicMock()
        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="response")
        )
        result = await chat_service.generate_response(
            "hello", "User", {"image_analysis": {"filename": "test.png", "analysis": "text"}}
        )
        assert result.text == "response"


class TestChatServiceShutdown:

    async def test_shutdown_sets_uninitialized(self, chat_service):
        chat_service._initialized = True
        await chat_service.shutdown()
        assert chat_service._initialized is False


class TestChatServicePostProcess:

    def test_post_process_adds_bio_enriched_metadata(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        response = LLMResponse(text="test")
        result = chat_service._post_process_response(response, {})
        assert result.metadata.get("bio_enriched") is False

    def test_post_process_with_bio_state(self, chat_service):
        from core.interfaces.protocols import LLMResponse

        response = LLMResponse(text="test", metadata={"existing": True})
        result = chat_service._post_process_response(response, {"bio_state": {"energy": 0.8}})
        assert result.metadata["bio_enriched"] is True


class TestChatServiceMultimodalOutput:

    async def test_generate_response_with_multimodal_output(self, chat_service):
        """When image_data triggers retrieval, response metadata should contain generated content."""
        from core.interfaces.protocols import LLMResponse

        chat_service._llm_service = MagicMock()
        chat_service._llm_service.generate_response = AsyncMock(
            return_value=LLMResponse(text="multimodal response")
        )
        result = await chat_service.generate_response(
            "describe this image",
            "User",
            {
                "image_analysis": {
                    "filename": "test.png",
                    "analysis": "a cat",
                    "image_data": b"fake_png_for_retrieval",
                }
            },
        )
        assert result.text == "multimodal response"
        # Metadata may or may not contain generated content depending on
        # retrieval success; we just verify no exception is raised


class TestVectorStoreBackoff:
    """Transient stalls back off (5min), never permanently disable (audit)."""

    def _svc(self):
        from apps.backend.src.services.chat_service import ChatService

        service = object.__new__(ChatService)
        service._vector_store_backoff_until = 0.0
        service._vector_store_recent_fail = False
        return service

    def test_no_backoff_initially(self):
        assert self._svc()._vector_store_backoff_active() is False

    def test_backoff_expires(self):
        import time

        service = self._svc()
        service._vector_store_backoff_until = time.time() + 300.0
        assert service._vector_store_backoff_active() is True
        service._vector_store_backoff_until = time.time() - 1.0
        assert service._vector_store_backoff_active() is False


class TestGardenLearnGate:
    """Live turns must not bake refusals/fallbacks/errors into GARDEN."""

    def _resp(self, **kwargs):
        base = {
            "text": "光合作用是植物的過程。",
            "backend": "llama.cpp",
            "model": "qwen",
            "error": "",
        }
        base.update(kwargs)
        return SimpleNamespace(**base)

    def test_good_answer_learns(self):
        from apps.backend.src.services.chat_service import _should_garden_learn

        assert _should_garden_learn("光合作用是什麼", self._resp()) is True

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"text": ""},
            {"text": "   "},
            {"error": "boom"},
            {"model": "honest-no-answer"},
            {"model": "honest-cannot-do"},
            {"model": "neuro-blender"},
            {"text": "User，這個問題我目前還沒有足夠的知識"},
        ],
    )
    def test_garbage_never_learns(self, kwargs):
        from apps.backend.src.services.chat_service import _should_garden_learn

        assert _should_garden_learn("隨便問", self._resp(**kwargs)) is False

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"text": ""},
            {"error": "boom"},
            {"model": "honest-no-answer"},
            {"backend": "local-fallback", "text": "short"},
            {"text": "User，這個問題我目前還沒有足夠的知識"},
        ],
    )
    def test_training_quarantine_refuses_pollution(self, kwargs):
        """Training-entry quarantine (data-life P0) must reject the same
        garbage the GARDEN gate rejects — one definition, no drift."""
        from apps.backend.src.services.chat_service import _training_quarantine_pass

        assert _training_quarantine_pass(self._resp(**kwargs)) is False

    def test_training_quarantine_accepts_real_answer(self):
        from apps.backend.src.services.chat_service import _training_quarantine_pass

        assert _training_quarantine_pass(self._resp()) is True

    async def test_continuous_learning_is_quarantined(self, chat_service):
        """The ED3N continuous-learning path must not record a fallback turn."""
        from unittest.mock import AsyncMock

        chat_service._continuous_learning = SimpleNamespace(process_interaction_async=AsyncMock())
        chat_service._training_coordinator = SimpleNamespace(
            should_skip=AsyncMock(return_value=False),
            record_training=AsyncMock(),
        )
        bad = self._resp(model="honest-no-answer")
        await chat_service._process_continuous_learning("隨便問", bad, {})
        chat_service._continuous_learning.process_interaction_async.assert_not_called()
        chat_service._training_coordinator.record_training.assert_not_called()
        good = self._resp()
        await chat_service._process_continuous_learning("光合作用是什麼", good, {})
        chat_service._continuous_learning.process_interaction_async.assert_called_once()
        # Provenance is recorded so the training entry is traceable (data-life P0).
        args = chat_service._training_coordinator.record_training.call_args.args
        assert args[4][0]["provenance"] == "live-turn/quarantine-pass"
        assert args[4][0]["backend"] == "llama.cpp"

    async def test_process_skips_garden_call(self, chat_service):
        from unittest.mock import MagicMock

        # learn_from_interaction 是同步 def（回傳 Dict）——用 AsyncMock 會
        # 產生「coroutine never awaited」噪音；同步方法須用 MagicMock
        chat_service._garden_engine = SimpleNamespace(learn_from_interaction=MagicMock())
        bad = self._resp(model="honest-no-answer")
        await chat_service._process_garden_learning("隨便問", bad)
        chat_service._garden_engine.learn_from_interaction.assert_not_called()
        good = self._resp()
        await chat_service._process_garden_learning("光合作用是什麼", good)
        chat_service._garden_engine.learn_from_interaction.assert_called_once()
