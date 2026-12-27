#!/usr/bin/env python3
"""
Angela AI - Complete Autonomous Agent
Single executable integrating L0-L4 architecture for fully autonomous behavior.
"""

import asyncio
import json
import logging
import os
import signal
import sys
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np

# Add project paths（__file__ 相對解析，任何 clone 位置/使用者皆可）
# .../apps/backend/src/ai/autonomous/angela_agent.py → parents[2] = apps/backend/src
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ai.multimodal.foveated_sampler import FoveatedSampler, SamplingConfig, SamplingStrategy
from ai.multimodal.game_behaviors import BEHAVIORS, BehaviorFeedback, expand_behavior
from ai.multimodal.game_memory_bridge import GameMemoryBridge
from ai.multimodal.game_planner import (
    GamePlanner,
    GoalManager,
    GoalType,
    PlannerConfig,
    PlanningContext,
)
from ai.multimodal.game_policy import GamePolicy, PolicyConfig, PolicyOutput
from ai.multimodal.game_strategy import GameStrategy, StrategyConfig, StrategyWeights
from ai.multimodal.game_structs import (
    GAME_SKILLS,
    GameState,
    PlanDAG,
    Proprioception,
    SkillContext,
    SkillID,
    SkillParams,
    SkillResult,
    SkillSpec,
    SkillTrigger,
    StrategyDirective,
    Subgoal,
    TaskProgress,
    VisualObservation,
    check_preconditions,
    get_available_skills,
)
from ai.multimodal.game_task_executor import (
    ActiveSubgoal,
    ExecutorConfig,
    ExecutorState,
    GameTaskExecutor,
    SkillContext,
    SkillResult,
    Subgoal,
    SubgoalStatus,
)
from ai.multimodal.game_vision import GameVision
from ai.multimodal.llm_game_interface import LLMConfig, LLMGameInterface, RuleBasedFallback
from ai.multimodal.skill_selector import SelectorConfig, SkillSelector
from integrations.luanti_connector import GameSnapshot, LuantiConfig, LuantiConnector
from integrations.luanti_polling_bridge import PollingBridge

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class AngelaConfig:
    """Complete configuration for Angela autonomous agent"""

    # Luanti connection (bridge binds 0.0.0.0; host field kept for parity
    # with multimodal.game_agent and future direct-connector use)
    luanti_host: str = "localhost"
    luanti_port: int = 30000
    bridge_port: int = 30003
    target_player: str = "AngelaBot"

    # L0 Reflex
    vision_budget: int = 83000
    vision_fovea_ratio: float = 0.7
    policy_latent_dim: int = 128
    policy_continuous_dim: int = 16
    policy_discrete_dim: int = 8

    # L1 Skill
    skill_temperature: float = 1.0
    skill_cooldown: float = 2.0

    # L2 Task
    stuck_threshold: float = 30.0  # seconds
    max_retries: int = 3

    # L3 Planner
    planner_depth: int = 10
    use_llm: bool = True
    llm_timeout: float = 5.0

    # L4 Strategy
    strategy_update_interval: float = 30.0

    # Vision (pyautogui 截窗視覺；找不到遊戲窗口時自動降級為 None)
    vision_enabled: bool = True
    vision_interval_sec: float = 1.0  # 截窗編碼節流（10Hz tick 每秒編一幀）

    # L0 Policy 行為克隆訓練（R74：Xavier 隨機 → 真實訓練）
    policy_training_enabled: bool = True
    policy_train_interval_sec: float = 900.0  # 每 15 分鐘嘗試一輪
    policy_min_samples: int = 50  # 樣本不足不訓練
    policy_epochs: int = 15
    policy_lr: float = 1e-3

    # Memory
    memory_path: str = "data/angela_memory"

    # Agent
    target_player_name: str = "AngelaBot"
    tick_interval: float = 0.1  # 10Hz main loop
    max_ticks: int = 0  # 0 = infinite


class AngelaAutonomousAgent:
    """
    Angela AI - Complete Autonomous Agent
    Integrates L0-L4 architecture for fully autonomous behavior in Luanti.
    """

    def __init__(self, config: Optional[AngelaConfig] = None):
        self.config = config or AngelaConfig()
        self.running = False
        self.tick_count = 0
        self.start_time = time.time()

        # 空間記憶持久化路徑（initialize 時設定；cleanup/週期存檔用）
        self._spatial_path: Optional[str] = None

        # L0 Policy 行為克隆狀態（R74）
        self._bc_enabled: bool = self.config.policy_training_enabled
        self._bc_buffer: Deque[Dict[str, Any]] = deque(maxlen=2000)
        self._last_train_time: float = 0.0
        self._policy_trained: bool = False
        self._policy_weights_path: Optional[str] = None
        self._last_policy_confidence: float = 0.0
        self._bc_last_done_id: Optional[str] = None

        # Components (initialized in start(); bridge 由測試可預先注入，故保持 Optional)
        self.bridge: Optional[PollingBridge] = None
        # self.connector removed - using polling bridge instead
        self.sampler: FoveatedSampler = None  # type: ignore[assignment]
        self.visual_encoder: Optional[Any] = None
        self.policy: GamePolicy = None  # type: ignore[assignment]
        self.selector: SkillSelector = None  # type: ignore[assignment]
        self.executor: GameTaskExecutor = None  # type: ignore[assignment]
        self.planner: GamePlanner = None  # type: ignore[assignment]
        self.memory: GameMemoryBridge = None  # type: ignore[assignment]
        self.strategy: Optional[GameStrategy] = None  # 保留：無指派點，歷史欄位
        self.llm: LLMGameInterface = None  # type: ignore[assignment]
        self.planner_wrapper: Optional[GamePlanner] = None
        self.goal_manager: GoalManager = None  # type: ignore[assignment]
        self.strategy_engine: GameStrategy = None  # type: ignore[assignment]
        self.emotion: Optional[Any] = None
        self.lifecycle: Optional[Any] = None
        self._last_completed = 0
        self._last_failed = 0
        self._last_inventory: Dict[str, Any] = {}
        # Dialogue + behavior-runner state (in-game interaction loop)
        self._pending_chats: List[Dict[str, Any]] = []
        self._chat_history: Deque[str] = deque(maxlen=12)
        self._active_behavior: Optional[Dict[str, Any]] = None
        self._last_behavior_feed_tick: int = 0
        self._behavior_followup: Optional[Dict[str, Any]] = None
        # Reflex monitor state (library-owned triggers, evaluated per tick)
        self._last_reflex: Dict[str, int] = {}
        self._last_loco: Optional[Dict[str, Any]] = None  # {tick, pos}
        self._recent_actions: Deque[str] = deque(maxlen=10)
        self._death_count: int = 0
        self._prev_hp: Optional[int] = None
        self._strategy_llm_counter: int = 0
        self._last_diag_tick: int = -10000
        self._affect_mode: str = "neutral"
        self._total_pickups: int = 0
        self._anomaly_count: int = 0
        # Cooperative action slot: the runner's feed sets a hold so the
        # 10Hz executor doesn't overwrite it before the 0.5Hz poll drains
        # it (observed: 4 consecutive vision actions died in queue).
        # Auto-expires after 30 ticks so a stuck runner can't mute plans.
        self._behavior_hold_tick: int = -1000
        self._last_goto: Optional[Dict[str, Any]] = None
        self._last_scan: Optional[Dict[str, Any]] = None
        self._last_vision: Optional[Dict[str, Any]] = None
        # 好奇探索狀態（自主性）：巡訪記憶中久未造訪的資源點
        self._last_explore_tick: int = -10000
        self._explore_cooldown_ticks: int = 600  # ~60s @10Hz
        # 觀察記憶節流（識別→記憶閉環）
        self._last_obs_store_tick: int = 0
        self._obs_signatures: set = set()  # 觀察去重（同點同物不重複寫 HAM）
        # 截窗視覺（識別）；GameVision 在 initialize() 懶建，主迴圈節流取幀
        self._last_frame_tick: int = 0

        # State
        self.running = False
        self.tick_count = 0
        self.current_state: Optional[GameState] = None
        self.last_poll = 0
        self.agent_player_name = "AngelaBot"

        # Autonomous behavior state
        self.autonomous_mode = True
        self.current_goal: Optional[GoalType] = None
        self.current_plan: Optional[Any] = None
        self.last_strategy_update = 0.0
        self.last_replan_tick = -1000

    async def _init_memory_bridge(self) -> None:
        """Memory directory + HAM bridge (fallback: local-only) + spatial persistence."""
        Path(self.config.memory_path).mkdir(parents=True, exist_ok=True)

        self.memory = GameMemoryBridge()
        try:
            from ai.memory.ham_memory.ham_manager import HAMMemoryManager

            ham = HAMMemoryManager(
                memory_file=str(Path(self.config.memory_path) / "ham_game_memory.json"),
            )
            await self.memory.initialize(ham)
            logger.info("Memory bridge initialized with real HAM backend")
        except Exception as e:
            logger.warning(f"Real HAM unavailable, memory stays local-only: {e}")
            await self.memory.initialize(None)

        # 空間記憶持久化：重啟後記得去過哪、哪裡有樹/石頭
        try:
            spatial_path = str(Path(self.config.memory_path) / "spatial_memory.json")
            n_loaded = self.memory.load_spatial(spatial_path)
            self._spatial_path = spatial_path
            if n_loaded:
                logger.info(f"Spatial memory restored: {n_loaded} locations")
        except Exception as e:
            logger.warning(f"Spatial memory load skipped: {e}")

    def _load_policy_weights_if_enabled(self) -> None:
        """L0 Policy：載入已訓練權重（行為克隆產物）。Xavier 隨機只是出廠
        狀態；有訓練檔就用訓練檔——訓練/推論接線閉環（R74）。
        """
        if not self._bc_enabled:
            return
        try:
            weights_path = str(Path(self.config.memory_path) / "policy_weights.json")
            self._policy_weights_path = weights_path
            if self.policy.load_weights(weights_path):
                self._policy_trained = True
        except Exception as e:
            logger.warning(f"Policy weights load skipped: {e}")

    def _init_screen_vision(self) -> None:
        """截窗視覺（識別）：OS 級 pyautogui 截 Luanti 窗口。找不到窗口/
        無顯示環境時保持 None，主迴圈自動降級——不影響 poller 資料路徑。
        """
        self._screen_vision: Optional[GameVision] = None
        if not self.config.vision_enabled:
            return
        try:
            self._screen_vision = GameVision()
            rect = self._screen_vision.locate_game_window()
            if rect:
                logger.info(f"Screen vision ready (game window {rect})")
            else:
                logger.info("Screen vision armed (no game window yet; will retry)")
        except Exception as e:
            logger.warning(f"Screen vision unavailable: {e}")
            self._screen_vision = None

    def _init_visual_encoder(self) -> None:
        """Real VisualEncoder for the frames.

        Two frame sources exist: the screen-capture path
        (``_capture_screen_vision``, which fills ``current_state.visual``
        today) and the poller's ``/api/frame`` (not implemented — the game
        side does not expose it yet). The encoder is therefore wired for the
        screen path; the poller path would reuse the same encoder.
        """
        try:
            from ai.multimodal.visual_encoder import VisualEncoder

            self.visual_encoder = VisualEncoder()
            logger.info("VisualEncoder wired (awaiting frame source)")
        except Exception as e:
            logger.warning(f"VisualEncoder unavailable: {e}")
            self.visual_encoder = None

    def _init_emotion_lifecycle(self) -> None:
        """Emotion + Lifecycle: wire the REAL project systems so game
        outcomes feed the same loops the chat pipeline uses.
        """
        try:
            from ai.alignment.emotion_system import EmotionSystem

            self.emotion = EmotionSystem(system_id="angela_game_agent")
            logger.info("EmotionSystem wired into game agent")
        except Exception as e:
            logger.warning(f"EmotionSystem unavailable, game affect disabled: {e}")
            self.emotion = None
        try:
            from core.life.autonomous_life_cycle import AutonomousLifeCycle

            self.lifecycle = AutonomousLifeCycle()
            logger.info("AutonomousLifeCycle wired into game agent")
        except Exception as e:
            logger.warning(f"AutonomousLifeCycle unavailable: {e}")
            self.lifecycle = None

    async def initialize(self) -> bool:
        """Initialize all components"""
        logger.info("Initializing Angela Autonomous Agent...")

        # Memory directory + HAM bridge + spatial persistence
        await self._init_memory_bridge()

        # L0 policy weights (pre-injected policy honored; load happens
        # before the GamePolicy rebuild below — original order preserved)
        self._load_policy_weights_if_enabled()

        # 截窗視覺（識別）
        self._init_screen_vision()

        # Initialize LLM interface: local llama.cpp server (fully offline).
        # Falls back to rules per-call when the model is unreachable.
        llm_config = LLMConfig(
            enabled=True,
            provider="llamacpp",
            base_url="http://127.0.0.1:8080/v1",
            model="gemma-4-E2B-it",
            timeout_sec=60.0,
            max_tokens=512,
            temperature=0.4,
        )
        self.llm = LLMGameInterface(llm_config)
        logger.info("LLM interface initialized (local llama.cpp)")

        # Initialize polling bridge (only if not already set)
        if not hasattr(self, "bridge") or self.bridge is None:
            self.bridge = PollingBridge(http_port=30003)
        await self.bridge.start()
        logger.info("Polling bridge started on port 30003")

        # Initialize Luanti connector
        logger.info("Luanti connection skipped - using polling bridge instead")

        # Initialize perception (L0)
        self.sampler = FoveatedSampler(
            SamplingConfig(
                budget_pixels=83000,
                fovea_ratio=0.7,
                output_size=(64, 64),
                strategy=SamplingStrategy.LOG_POLAR,
            )
        )

        self._init_visual_encoder()

        self.policy = GamePolicy(
            PolicyConfig(latent_dim=128, continuous_dim=16, discrete_dim=8, use_diffusion=True)
        )

        # L1 Skill Selector
        self.selector = SkillSelector(
            SelectorConfig(temperature=1.0, skill_embedding_dim=32, latent_dim=128)
        )

        # L2 Task Executor
        self.executor = GameTaskExecutor(
            ExecutorConfig(
                stuck_threshold_ticks=int(self.config.stuck_threshold * 10),
                max_subgoal_retries=self.config.max_retries,
            )
        )

        # L3 Planner
        self.planner = GamePlanner(
            PlannerConfig(
                max_plan_depth=self.config.planner_depth,
                use_llm_for_complex=self.config.use_llm,
                llm_timeout_sec=self.config.llm_timeout,
            )
        )
        self.planner.set_memory(self.memory)
        self.planner.set_llm(self.llm)

        # Goal manager
        self.goal_manager = GoalManager(self.planner)

        # Add initial autonomous goals
        self.goal_manager.add_goal(GoalType.SURVIVAL, priority=1.0)
        self.goal_manager.add_goal(GoalType.TOOL, priority=0.8)
        self.goal_manager.add_goal(GoalType.RESOURCE, priority=0.7)
        self.goal_manager.add_goal(GoalType.BUILD, priority=0.5)
        self.goal_manager.add_goal(GoalType.EXPLORE, priority=0.3)

        # L4 Strategy
        self.strategy_engine = GameStrategy(
            StrategyConfig(update_interval_sec=self.config.strategy_update_interval)
        )

        # Emotion + Lifecycle wiring
        self._init_emotion_lifecycle()

        logger.info("All components initialized successfully")
        return True

    async def start(self):
        """Start the autonomous agent main loop"""
        if not await self.initialize():
            logger.error("Failed to initialize agent")
            return

        self.running = True
        logger.info("Starting Angela Autonomous Agent main loop...")

        # Register signal handlers
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(self.stop()))

        try:
            await self._main_loop()
        except asyncio.CancelledError:
            logger.info("Main loop cancelled")
        except Exception as e:
            logger.error(f"Main loop error: {e}", exc_info=True)
        finally:
            await self.cleanup()

    async def _tick_goal_and_replan(self) -> None:
        """Select the initial goal when unset, then replan (L3) if needed."""
        if self.current_goal is None:
            goal = self.goal_manager.get_highest_priority()
            if goal:
                self.current_goal, _ = goal
                logger.info(f"Selected initial goal: {self.current_goal.value}")
        if self._should_replan() and self.current_state is not None:
            await self._replan()

    def _dispatch_pending_chats(self) -> None:
        """In-game dialogue: one reply task per overheard chat."""
        if self._pending_chats:
            chats, self._pending_chats = self._pending_chats, []
            for ev in chats:
                asyncio.create_task(self._handle_chat_event(ev))

    def _tick_periodic_behavior(self) -> None:
        """Periodic eyes + curiosity exploration (15s cadence, idle only)."""
        # 4d. Periodic eyes: look around every ~15s when idle, so
        # aiming and water-flinch run without chat prompts.
        if not self._active_behavior and self.current_state and self.tick_count % 150 == 0:
            self._start_behavior("look_vision", {"range": 24}, "periodic-eyes")

        # 4e. Curiosity: visit stale-known spots on foot so their
        # surroundings re-enter spatial memory. Never preempts an
        # active behavior. Checks on the 15s cadence, fires at most
        # once per cooldown.
        if (
            not self._active_behavior
            and self.current_state
            and self.tick_count % 150 == 0
            and self.tick_count - self._last_explore_tick >= self._explore_cooldown_ticks
        ):
            self._maybe_start_curiosity_exploration()

    async def _tick_observation_memory(self) -> None:
        """6b. Periodic episodic snapshot of what was just seen (scan/vision),
        so HAM recall works on places even without a task event.
        """
        if self.tick_count - self._last_obs_store_tick < 300:
            return
        if self._last_scan or self._last_vision:
            self._last_obs_store_tick = self.tick_count
            await self._store_observation_memory()

    def _tick_spatial_saving(self) -> None:
        """6c/6d. Periodic crash-safe spatial snapshot + lifecycle state sync."""
        # 6c. Periodic spatial snapshot: crash-safe (cleanup-only
        # save loses everything on hard exit). Cheap JSON write.
        if self._spatial_path and self.tick_count % 600 == 0:
            try:
                self.memory.save_spatial(self._spatial_path)
            except Exception as e:
                logger.debug(f"Periodic spatial save failed: {e}")

        # 6d. Lifecycle state sync: agent is a separate process from
        # the main server; both share the lifecycle JSON so game and
        # chat Angelas share one life phase (save_state was previously
        # dead code — loaded by nobody's writes).
        if self.lifecycle is not None and self.tick_count % 600 == 0:
            try:
                if getattr(self.lifecycle, "_persist_path", None):
                    self.lifecycle.save_state(self.lifecycle._persist_path)
            except Exception as e:
                logger.debug(f"Lifecycle state save failed: {e}")

    async def _tick_policy_training(self) -> None:
        """6e. L0 policy 行為克隆：週期訓練（hold-out 門；R74）."""
        if not self._bc_enabled:
            return
        if self.config.policy_train_interval_sec <= 0:
            return
        if time.time() - self._last_train_time < self.config.policy_train_interval_sec:
            return
        self._last_train_time = time.time()
        await self._train_policy_periodic()

    async def _main_loop(self):
        """Main autonomous agent loop - runs at configured tick rate"""
        while self.running:
            loop_start = time.time()
            self.tick_count += 1

            try:
                # 1. Perceive - get game state
                await self._perceive()

                # 1b. Screen vision (throttled): pixel features for the
                # policy stack; captures only, never moves the camera.
                self._capture_screen_vision()

                # 2. Update strategy (L4) - periodically
                if (
                    self.tick_count
                    % int(self.config.strategy_update_interval / self.config.tick_interval)
                    == 0
                ):
                    await self._update_strategy()

                # 3. Goal selection + replan (L3)
                await self._tick_goal_and_replan()

                # 3b. Reflexes (library triggers + bump detector). Surface
                # preempts anything; bump turns only when idle.
                self._check_reflexes()

                # 4. Execute tasks (L2)
                await self._execute_tasks()

                # 4b. In-game dialogue
                self._dispatch_pending_chats()

                # 4c. Behavior runner: feed LLM-composed behavior actions
                await self._tick_behavior()

                # 4d/4e. Periodic eyes + curiosity exploration
                self._tick_periodic_behavior()

                # 5. Skill selection (L1) - if no active subgoal
                if not self.executor._current:
                    await self._select_skill()

                # 6. Reflex execution (L0) - continuous
                await self._execute_reflex()

                # 6. Memory consolidation
                if self.tick_count % 100 == 0:
                    await self._consolidate_memory()

                # 6b. Observation memory snapshot
                await self._tick_observation_memory()

                # 6c/6d. Spatial + lifecycle persistence
                self._tick_spatial_saving()

                # 6e. Periodic policy training
                await self._tick_policy_training()

            except Exception as e:
                logger.error(f"Tick error: {e}", exc_info=True)

            # Tick rate control
            elapsed = time.time() - loop_start
            sleep_time = max(0, self.config.tick_interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

            # Log progress periodically
            if self.tick_count % 100 == 0:
                self._log_status()

    @staticmethod
    def _normalize_position(pos) -> Tuple[float, float, float]:
        """Bridge sends dict {x,y,z}; policy stack needs a tuple."""
        if isinstance(pos, dict):
            return (
                float(pos.get("x", 0.0)),
                float(pos.get("y", 0.0)),
                float(pos.get("z", 0.0)),
            )
        try:
            return (float(pos[0]), float(pos[1]), float(pos[2]))
        except Exception:
            return (0.0, 0.0, 0.0)

    def _encode_bridge_frame(self, state: Dict[str, Any]) -> None:
        """Encode a frame when the bridge provides one.

        The poller does not expose ``/api/frame`` yet, so this stays a no-op
        and the *screen* path (``_capture_screen_vision``) is what fills
        ``current_state.visual``. When the bridge gains a frame endpoint this
        becomes the second source.
        """
        frame = state.get("frame")
        if frame is None or self.visual_encoder is None or self.current_state is None:
            return
        try:
            import io as _io

            import numpy as _np
            from PIL import Image as _Image

            if isinstance(frame, (bytes, bytearray)):
                img = _Image.open(_io.BytesIO(bytes(frame))).convert("RGB")
            else:
                img = _Image.fromarray(_np.asarray(frame, dtype=_np.uint8))
            feats = self.visual_encoder.encode_from_pil(img)
            self.current_state.visual = VisualObservation(
                frame_id=self.tick_count,
                timestamp=time.time(),
                features=_np.asarray(feats, dtype=_np.float32),
                fovea_xy=(320, 240),
                inverse_map=None,
                raw_frame_shape=img.size[::-1],
            )
        except Exception as e:
            logger.debug(f"Frame encode failed: {e}")

    def _drain_chat_events(self) -> None:
        """Drain overheard player chat (in-process bridge, no HTTP).

        The inner bridge-None check mirrors the original code; it is
        unreachable dead-defensive code (no awaits between the top-of-
        _perceive check and here) — preserved for exact parity.
        """
        try:
            if self.bridge is None:
                return
            fresh = self.bridge.take_chat_events()
            if fresh:
                self._pending_chats.extend(fresh)
        except Exception as e:
            logger.debug(f"Chat drain failed: {e}")

    def _observe_world_vision(
        self, state: Optional[Dict[str, Any]], vision: Dict[str, Any]
    ) -> None:
        """識別→記憶閉環：射線命中帶世界座標，直接入空間記憶"""
        if not vision or not self.memory:
            return
        try:
            self.memory.observe_world(
                (
                    self._normalize_position(state.get("position", (0, 0, 0)))
                    if state
                    else (0, 0, 0)
                ),
                vision.get("rays") or [],
                source="vision",
            )
        except Exception as e:
            logger.debug(f"Vision->spatial memory failed: {e}")

    def _observe_world_scan(self, state: Optional[Dict[str, Any]], scan: Dict[str, Any]) -> None:
        """同上：掃描結果也進空間記憶（比視線範圍廣）"""
        if not scan or not self.memory:
            return
        try:
            self.memory.observe_world(
                (
                    self._normalize_position(state.get("position", (0, 0, 0)))
                    if state
                    else (0, 0, 0)
                ),
                scan.get("nodes") or [],
                source="scan",
            )
        except Exception as e:
            logger.debug(f"Scan->spatial memory failed: {e}")

    def _observe_world_from_sensors(self, state: Optional[Dict[str, Any]]) -> None:
        """Coordinate-walk + survey + vision status + memory closure."""
        try:
            self._last_goto = state.get("goto_") if state else None
            scan = state.get("scan") if state else None
            if scan:
                self._last_scan = scan
            vision = state.get("vision") if state else None
            if vision:
                self._last_vision = vision
                self._observe_world_vision(state, vision)
            if scan:
                self._observe_world_scan(state, scan)
        except Exception as e:
            logger.debug(f"Goto/scan/vision perception failed: {e}")

    def _track_death_edge(self, state: Optional[Dict[str, Any]]) -> None:
        """Death rising edge (strategy context + honesty about dying)."""
        try:
            hp = state.get("hp", 20) if state else 20
            if hp is not None and self._prev_hp is not None:
                if self._prev_hp > 0 and int(hp) <= 0:
                    self._death_count += 1
                    logger.warning(f"Angela died in game (death #{self._death_count})")
            self._prev_hp = int(hp) if hp is not None else self._prev_hp
        except Exception as e:
            logger.debug(f"Death tracking failed: {e}")

    async def _perceive(self):
        """L0: Perception - get game state from polling bridge"""
        try:
            # Get state from polling bridge
            if self.bridge is None:
                return
            state = self.bridge.player_state
            if state:
                self.current_state = GameState(
                    tick=self.tick_count,
                    timestamp=time.time(),
                    proprioception=Proprioception(
                        health=float(state.get("hp", 20)),
                        max_health=float(state.get("max_hp", 20)),
                        hunger=float(state.get("hunger", 20)),
                        max_hunger=float(state.get("max_hunger", 20)),
                        breath=float(state.get("breath", 10)),
                        position=self._normalize_position(state.get("position", (0, 0, 0))),
                        yaw=float(state.get("yaw", 0.0)),
                        pitch=float(state.get("pitch", 0.0)),
                        inventory=state.get("inventory") or {},
                        wielded_item=state.get("wielded", ""),
                        is_on_ground=state.get("on_ground", True),
                        is_in_water=bool(state.get("in_water", False)),
                        is_in_lava=bool(state.get("in_lava", False)),
                    ),
                    visual=None,  # Filled below when a frame is present
                )

                # Encode a frame when the bridge provides one; otherwise
                # visual stays None and the policy runs on proprioception.
                self._encode_bridge_frame(state)

            # Drain overheard player chat (in-process bridge, no HTTP)
            self._drain_chat_events()

            # Coordinate-walk + survey + vision status
            self._observe_world_from_sensors(state)

            # Death rising edge (strategy context + honesty about dying)
            self._track_death_edge(state)

        except Exception as e:
            logger.error(f"Perception error: {e}")

    def _capture_screen_vision(self):
        """截窗視覺（識別）：節流截幀→encoder→current_state.visual。

        與 poller 的 raycast 視覺互補：這是像素級特徵（給 policy/encoder），
        那是世界語義（給記憶/規劃）。只截圖不動滑鼠/鏡頭；失敗一律
        靜默降級為 None，不影響 poller 資料路徑。
        """
        if self._screen_vision is None or self.current_state is None:
            return
        frame_every = max(int(self.config.vision_interval_sec / self.config.tick_interval), 1)
        if self.tick_count - self._last_frame_tick < frame_every:
            return
        self._last_frame_tick = self.tick_count
        try:
            # 自動退回：無遊戲窗時 select_source 切整屏（帶冷卻防抖），
            # 否則 capture(GAME_WINDOW) 永遠 None。
            self._screen_vision.select_source()
            frame = self._screen_vision.capture()  # 有遊戲窗截遊戲，否則整屏
            if frame is None:
                return
            recognition = self._screen_vision.recognize(frame)
            if recognition is None:
                return
            self.current_state.visual = VisualObservation(
                frame_id=self.tick_count,
                timestamp=frame.timestamp,
                features=np.asarray(recognition.features, dtype=np.float32),
                fovea_xy=recognition.focus_xy,
                inverse_map=recognition.inverse_map,
                raw_frame_shape=frame.image.size[::-1],
            )
        except Exception as e:
            logger.debug(f"Screen vision capture failed: {e}")

    def _maybe_start_curiosity_exploration(self):
        """好奇探索（自主性）：空間記憶裡最久沒訪的資源點，走過去重看。

        走到後 idle 週期的 periodic-eyes 會自然張望，新的 scan/vision
        結果再進空間記憶——巡訪本身就是記憶刷新。永不搶佔進行中的
        行為或規劃佇列。
        """
        try:
            prop = self.current_state.proprioception if self.current_state else None
            if prop is None or self.memory is None:
                return
            pos = self._normalize_position(prop.position)
            target = self.memory.find_unexplored(pos)
            if target is None:
                return
            self._last_explore_tick = self.tick_count
            tpos = target.position
            self._start_behavior(
                "goto",
                {
                    "pos": {
                        "x": round(tpos[0], 1),
                        "y": round(tpos[1], 1),
                        "z": round(tpos[2], 1),
                    }
                },
                "curiosity:stale-spot",
            )
            age = int(time.time() - target.last_visited)
            logger.info(
                f"Curiosity: walking to stale spot {target.location_id} "
                f"({target.notes or target.node_type}, age {age}s)"
            )
        except Exception as e:
            logger.debug(f"Curiosity exploration failed: {e}")

    async def _update_strategy(self):
        """L4: Update strategy weights based on performance"""
        try:
            self.strategy_engine.update(self.current_state)
            self.last_strategy_update = float(time.time())

            # Get directive for planner
            directive = self.strategy_engine.get_directive()
            logger.debug(f"Strategy update: {directive}")
        except Exception as e:
            logger.error(f"Strategy update error: {e}")
        self._strategy_llm_counter += 1
        if self._strategy_llm_counter % 4 == 0:
            asyncio.create_task(self._llm_evaluate())

    def _read_affect_mode(self) -> str:
        """Read the dominant routing mode from emotion then lifecycle.

        Both systems were write-only (fed outcomes, never consulted); this
        reads their behavioral adjustment back. Unreadable adjustments
        fall back to the prior/neutral value (logged at debug).
        """
        mode = "neutral"
        if self.emotion is not None:
            try:
                mode = self.emotion.get_behavioral_adjustment().get("routing_mode", mode)
            except Exception:
                logger.debug(
                    "emotion behavioral adjustment unreadable; "
                    "routing mode falls back to neutral",
                    exc_info=True,
                )
        if self.lifecycle is not None and hasattr(self.lifecycle, "get_behavioral_adjustment"):
            try:
                lm = self.lifecycle.get_behavioral_adjustment().get("routing_mode")
                if lm and lm != "neutral":
                    mode = lm
            except Exception:
                logger.debug(
                    "lifecycle behavioral adjustment unreadable; " "routing mode keeps prior value",
                    exc_info=True,
                )
        return mode

    def _apply_affect(self):
        """Close the affect loop: emotion/lifecycle read back into decisions.

        They were write-only (fed outcomes, never consulted). Now the
        dominant routing mode sets selector temperature: exploratory
        samples wider, conservative sticks to the best skill.
        """
        try:
            mode = self._read_affect_mode()
            temps = {"exploratory": 1.25, "conservative": 0.7}
            new_temp = temps.get(mode, 1.0)
            if (
                self.selector is not None
                and abs(self.selector.config.temperature - new_temp) > 1e-9
            ):
                self.selector.config.temperature = new_temp
                logger.info(f"Affect mode -> {mode} (selector temperature {new_temp})")
            self._affect_mode = mode
        except Exception as e:
            logger.debug(f"Affect read failed: {e}")

    async def _llm_diagnose(self):
        """L2/L3: LLM diagnoses a terminal failure (was defined, never called)."""
        try:
            from ai.multimodal.llm_game_interface import AnomalyContext

            if not self.current_state:
                return
            self._anomaly_count = getattr(self, "_anomaly_count", 0) + 1
            cur = self.executor.get_current_subgoal() if self.executor else None
            prop = self.current_state.proprioception
            inv = dict((prop.inventory if prop else {}) or {})
            clean_inv = {}
            for k, v in inv.items():
                try:
                    clean_inv[str(k)] = int(v)
                except (TypeError, ValueError):
                    continue
            pos = tuple(prop.position or (0, 0, 0)) if prop else (0, 0, 0)
            ctx = AnomalyContext(
                stuck_reason="blocked",
                current_subgoal=cur.subgoal_id if cur else "unknown",
                recent_actions=list(self._recent_actions)[-10:],
                inventory=clean_inv,
                position={"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])},
                health=float(getattr(prop, "hp", 20) or 20),
                hunger=float(getattr(prop, "hunger", 20) or 20),
            )
            strat = await self.llm.adiagnose_anomaly(ctx)
            self._apply_recovery(strat)
        except Exception as e:
            logger.warning(f"LLM diagnose failed: {e}")

    def _apply_recovery(self, strat):
        """Apply an LLM recovery strategy to the live loop."""
        try:
            from ai.multimodal.game_structs import SkillID as _SkillID
            from ai.multimodal.game_task_executor import Subgoal as _Subgoal

            act = strat.immediate_action
            t = getattr(act, "type", "replan")
            if t == "replan" or (t == "fallback_subgoal" and not getattr(act, "subgoal", None)):
                logger.info("LLM recovery: replan")
                asyncio.create_task(self._replan())
            elif t == "fallback_subgoal" and getattr(act, "subgoal", None):
                psg = act.subgoal
                try:
                    sid = _SkillID(psg.skill)
                except Exception:
                    sid = _SkillID.MOVE
                sg = _Subgoal(
                    subgoal_id=f"llm_{psg.id}",
                    skill_id=sid,
                    params=dict(psg.params or {}),
                    preconditions=list(psg.preconditions or []),
                    success_criteria=psg.success_criteria or "completed",
                    timeout_ticks=int(psg.timeout or 300),
                )
                logger.info(f"LLM recovery: force subgoal {sg.subgoal_id}")
                self.executor.force_subgoal(sg)
                # force_subgoal doesn't leave REPLANNING: drive again.
                self.executor._state = ExecutorState.EXECUTING
            elif t == "explore":
                self._start_behavior("walk", {"steps": 5}, "llm-recovery")
            elif t == "wait":
                self._start_behavior("wait", {"ticks": 50}, "llm-recovery")
            elif t == "heal":
                logger.info("LLM recovery: heal (no food path, waiting)")
                self._start_behavior("wait", {"ticks": 50}, "llm-recovery")
        except Exception as e:
            logger.warning(f"Apply recovery failed: {e}")

    async def _llm_evaluate(self):
        """L4: LLM adjusts strategy weights (was defined, never called)."""
        try:
            from ai.multimodal.llm_game_interface import StrategyContext

            if not self.strategy_engine:
                return
            uptime_min = max(1.0, (time.time() - self.start_time) / 60.0)
            completed = list(getattr(self.executor, "_completed", []) or [])
            failed = list(getattr(self.executor, "_failed", []) or [])
            ctx = StrategyContext(
                session_duration_min=uptime_min,
                goals_completed=[getattr(s, "subgoal_id", "?") for s in completed[-10:]],
                goals_failed=[getattr(s, "subgoal_id", "?") for s in failed[-10:]],
                death_count=int(getattr(self, "_death_count", 0)),
                resource_collection_rate={
                    "gathered_per_min": float(getattr(self, "_total_pickups", 0)) / uptime_min
                },
                anomaly_count=int(getattr(self, "_anomaly_count", 0)),
                current_strategy=dict(self.strategy_engine.get_directive()),
            )
            adj = await self.llm.aevaluate_strategy(ctx)
            w = self.strategy_engine.weights
            w.exploration_weight = float(
                min(1.0, max(0.0, w.exploration_weight + adj.exploration_weight_delta))
            )
            w.risk_tolerance = float(
                min(1.0, max(0.0, w.risk_tolerance + adj.risk_tolerance_delta))
            )
            logger.info(
                f"LLM strategy adjust: explore {w.exploration_weight:.2f}, "
                f"risk {w.risk_tolerance:.2f} ({adj.reasoning[:80]})"
            )
        except Exception as e:
            logger.warning(f"LLM evaluate failed: {e}")

    def _should_replan(self) -> bool:
        """Determine if replanning is needed.

        Note: an empty _current with a non-empty _queue is NORMAL
        (executor pops the next subgoal on its next tick), not a
        reason to replan — replanning there caused a reload loop.
        """
        if self.executor._current and self.executor._current.status == SubgoalStatus.BLOCKED:
            # 冷卻：同一 plan 最多每 50 tick 重規劃一次，防止 BLOCKED 死循環洗版
            if self.tick_count - self.last_replan_tick >= 50:
                return True
            return False
        if self.executor._state.value in ("REPLANNING", "STUCK"):
            return True
        if self.current_goal and not self.current_plan and not self.executor._queue:
            return True
        return False

    async def _maybe_llm_diagnose_blocker(self) -> bool:
        """A terminal failure carries a blocker: let the LLM diagnose first.

        A fallback subgoal can resolve it without a full replan. Returns
        True when the diagnose path fired (caller should skip replan).
        """
        try:
            blocker = getattr(getattr(self.executor, "_task_progress", None), "blocker", "")
            if blocker and self.tick_count - self._last_diag_tick > 300:
                self._last_diag_tick = self.tick_count
                await self._llm_diagnose()
                return True
        except Exception as e:
            logger.debug(f"Diagnose-first failed: {e}")
        return False

    async def _replan(self):
        """L3: Replan based on current state and goals"""
        self._apply_affect()
        if await self._maybe_llm_diagnose_blocker():
            return
        if not self.current_goal:
            # Select highest priority goal
            goal = self.goal_manager.get_highest_priority()
            if goal:
                self.current_goal, params = goal
                logger.info(f"Selected goal: {self.current_goal.value}")
            else:
                return

        # Get relevant memories
        memories = []
        if self.memory:
            memories = await self.memory.recall_experience(self.current_goal.value, limit=10)

        # Build planning context (state 必須已由 _perceive 建立)
        if self.current_state is None:
            return
        ctx = PlanningContext(
            current_goal=self.current_goal,
            goal_params={},
            state=self.current_state,
            ham_memories=memories,
            strategy=(
                StrategyDirective(**self.strategy_engine.get_directive())
                if self.strategy_engine
                else StrategyDirective()
            ),
        )

        try:
            plan = await self.planner.propose_plan(ctx)
            if plan:
                self.current_plan = plan
                self.last_replan_tick = self.tick_count
                self.executor.load_plan(plan)
                logger.info(f"New plan: {plan.plan_id} with {len(plan.nodes)} subgoals")
        except Exception as e:
            logger.error(f"Replan error: {e}", exc_info=True)

    def _derive_skill_result(self) -> Optional[SkillResult]:
        """Derive a SkillResult from inventory diffs since the last tick.

        The poller reports no per-action results, so completion is inferred:
        if the active subgoal's success_criteria names an item that appeared
        or grew, report success with side_effects the executor understands.
        """
        try:
            from ai.multimodal.game_memory_bridge import ITEM_ALIASES, normalize_inventory

            active = self.executor._current if self.executor else None
            prop = self.current_state.proprioception if self.current_state else None
            inv = dict((prop.inventory or {}) if prop else {})
            prev = self._last_inventory
            self._last_inventory = inv
            if not active or not prev:
                return None
            criteria = active.subgoal.success_criteria or ""
            if not criteria.startswith("inventory_changed:"):
                return None
            # Both sides folded to short names: the game reports
            # default:pick_wood, criteria says wooden_pickaxe.
            norm = normalize_inventory(inv)
            norm_prev = normalize_inventory(prev)
            item = ITEM_ALIASES.get(criteria.split(":", 1)[1], criteria.split(":", 1)[1])
            if item in ("*", "craft_output"):
                grown = [k for k, v in norm.items() if v > norm_prev.get(k, 0)]
                if grown:
                    return SkillResult(
                        skill_id=active.subgoal.skill_id,
                        success=True,
                        side_effects=[f"inventory_changed:{g}" for g in grown],
                    )
                return None
            if norm.get(item, 0) > norm_prev.get(item, 0):
                return SkillResult(
                    skill_id=active.subgoal.skill_id,
                    success=True,
                    side_effects=[f"inventory_changed:{item}"],
                )
        except Exception as e:
            logger.debug(f"Derive skill result failed: {e}")
        return None

    async def _execute_tasks(self):
        """L2: Execute current subgoal"""
        if not self.current_state:
            return

        # Create a mock latent for skill selector
        latent = np.zeros(128, dtype=np.float32)
        if self.current_state.visual:
            latent = self.current_state.visual.features

        # Proprioception vector
        proprio = np.zeros(32, dtype=np.float32)
        if self.current_state.proprioception:
            prop = self.current_state.proprioception
            proprio[0] = prop.hp / prop.max_hp
            proprio[1] = prop.hunger / 20.0  # max_hunger is 20
            proprio[2] = prop.breath / 10.0
            proprio[3:6] = self._normalize_position(prop.position)
            proprio[6] = prop.yaw / np.pi
            proprio[7] = prop.pitch / (np.pi / 2)
            proprio[8] = 1.0 if prop.is_on_ground else 0.0
            for i, (item, count) in enumerate(list((prop.inventory or {}).items())[:20]):
                try:
                    proprio[9 + i] = min(float(count) / 64.0, 1.0)
                except (TypeError, ValueError):
                    continue

        full_latent = np.concatenate([latent[:96], proprio])

        # Execute task executor tick
        # Derive skill_result from inventory diffs: the poller reports no
        # explicit per-action results, so a subgoal whose success_criteria
        # names an item (inventory_changed:X) completes when X appears/grows.
        skill_result = self._derive_skill_result()
        skill_ctx = self.executor.tick(skill_result, self.current_state, full_latent)

        # 行為克隆資料收集（R74）：取最新完成子目標作為教師樣本（只收
        # 成功者——訓練目標是複製會成功的行為）。以 subgoal_id 判新，
        # 對 executor 內部清空 _completed 的情況安全。
        if self._bc_enabled and self.executor is not None and self.executor._completed:
            last_done = self.executor._completed[-1]
            if last_done.subgoal.subgoal_id != self._bc_last_done_id:
                self._bc_last_done_id = last_done.subgoal.subgoal_id
                bias = (last_done.subgoal.params or {}).get("continuous_bias")
                cb = (
                    np.asarray(bias, dtype=np.float32)
                    if bias is not None
                    else np.zeros(3, dtype=np.float32)
                )
                self._capture_bc_sample(last_done.subgoal.skill_id, cb, success=True)

        if skill_ctx:
            # Queue skill for execution
            self._queue_skill(skill_ctx)

    async def _select_skill(self):
        """L1: Select skill based on context"""
        if not self.current_state:
            return
        self._apply_affect()

        latent = np.zeros(128, dtype=np.float32)
        if self.current_state.visual:
            latent = self.current_state.visual.features

        skill_params = self.selector.select(latent, self.current_state)
        if skill_params:
            # L0 推論（若 policy 已訓練）：policy 在此狀態下的離散動作若與
            # L1 選擇一致，記錄信心度供可觀測性（目前不覆蓋 L1 決策）。
            if self._policy_trained and self.policy is not None:
                try:
                    proprio32 = np.zeros(32, dtype=np.float32)
                    if self.current_state.proprioception is not None:
                        prop0 = self.current_state.proprioception
                        proprio32[0] = prop0.hp / max(prop0.max_hp, 1.0)
                        proprio32[1] = prop0.hunger / 20.0
                        proprio32[3:6] = self._normalize_position(prop0.position)
                    pol_out = self.policy.forward(latent, proprio32)
                    self._last_policy_confidence = float(pol_out.confidence)
                except Exception:
                    logger.debug("policy.forward failed; confidence unchanged", exc_info=True)
            # No per-skill abstention hacks here: _queue_skill translates
            # every skill through the behavior library, which abstains
            # untranslatable intents (undirected place/build/eat,
            # uncraftable craft, no-op looks) by architecture.
            ctx = SkillContext(
                active_skill=skill_params.skill_id,
                params=skill_params.params,
                priority=skill_params.priority,
                interrupt_on=[],
            )
            # Must wrap in ActiveSubgoal: the executor invariant is
            # _current: ActiveSubgoal (raw Subgoal here crashed
            # get_current_subgoal/_derive_skill_result/_log_status).
            self.executor._current = ActiveSubgoal(
                subgoal=Subgoal(
                    subgoal_id=f"skill_{skill_params.skill_id.value}_{uuid.uuid4().hex[:8]}",
                    skill_id=skill_params.skill_id,
                    params=skill_params.params,
                    preconditions=[],
                    success_criteria="skill_complete",
                    timeout_ticks=300,
                ),
                status=SubgoalStatus.ACTIVE,
                started_tick=self.executor._tick,
                last_progress_tick=self.executor._tick,
            )
            # The plan is exhausted (IDLE) at this point; without forcing
            # EXECUTING the injected skill never drives, times out, or
            # completes — a live loop with a zombie subgoal and no actions.
            self.executor._state = ExecutorState.EXECUTING
            self.executor._current.skill_params = skill_params
            ctx.continuous_bias = skill_params.continuous_bias
            ctx.discrete_triggers = skill_params.discrete_triggers
            self._queue_skill(ctx)

    def _craftable_check(self, rid: str) -> bool:
        """Can she craft this right now (L1/translator gate)? Fail-open."""
        try:
            if not self.memory:
                return True
            from ai.multimodal.game_memory_bridge import normalize_inventory

            prop = self.current_state.proprioception if self.current_state else None
            inv = dict((prop.inventory if prop else {}) or {})
            if not rid or rid == "auto":
                return bool(self.memory.get_craftable_recipes(inv))
            rec = self.memory.get_recipe(rid)
            if not rec:
                return False
            norm = normalize_inventory(inv)
            return all(norm.get(ing, 0) >= cnt for ing, cnt in rec.ingredients.items())
        except Exception as exc:
            # fail-open 是 docstring 契约（保持不变）；但异常原因必须留痕，
            # 否则配方/库存桥的真 bug 会静默放行一切 craft
            logger.warning(
                "craftable check failed for %r, failing open: %s", rid, exc, exc_info=True
            )
            return True

    def _action_queue_full(self) -> bool:
        """背壓：poller 2s 取一次，agent 10Hz 生產會淹沒 queue；超過上限就丟棄"""
        try:
            if len(getattr(self.bridge, "pending_actions", [])) >= 3:
                return True
        except Exception:
            logger.debug("backpressure probe failed; assuming queue empty", exc_info=True)
        return False

    def _maybe_redirect_to_look(
        self, skill_id: str, params: Dict[str, Any]
    ) -> Tuple[str, Dict[str, Any]]:
        """Recovery spiral: a nonzero yaw becomes a real turn one tick in
        three (via the look path); the other two ticks walk. The yaw
        used to be silently dropped, so recovery never turned.
        """
        if skill_id not in ("move", "navigate"):
            return skill_id, params
        try:
            yaw_param = float(params.get("yaw", 0.0) or 0.0)
        except (TypeError, ValueError):
            yaw_param = 0.0
        if yaw_param != 0.0 and self.tick_count % 3 == 0:
            return "look", {"yaw": yaw_param}
        return skill_id, params

    # ------------------------------------------------------------------
    # M9: SkillContext → agent 軸群組（§6.4「L0 動作寫入戰鬥/空間軸」）
    # ------------------------------------------------------------------
    def _agent_writer(self) -> Any:
        """agent 軸群組寫入器（懶建例項）。

        engine 套件在 GAME_RPG_ROOT 根、不在後端 import 路徑——同 game_routes
        M5/M8 bootstrap 先例（已存在則跳過）；動態 importlib 解析、不靜態
        綁定（R85 跨檔 mock 汙染：測試可 patch `engine.agent_bridge.X`）。
        Game-RPG 缺席時回 None，不讓 agent 操作崩潰。
        """
        writer = getattr(self, "_agent_writer_cache", None)
        if writer is None:
            import importlib

            from game.game_rpg_path import resolve_game_rpg_root

            root = resolve_game_rpg_root()
            if root is None:
                return None
            root_str = str(root.path)
            if root_str not in sys.path:
                sys.path.insert(0, root_str)
            bridge_mod: Any = importlib.import_module("engine.agent_bridge")
            writer = bridge_mod.AgentAxisWriter()
            self._agent_writer_cache = writer
        return writer

    def get_agent_axis_snapshot(self) -> Dict[str, Any]:
        """agent 軸值快照（action/move_forward/move_yaw/combat/priority）。"""
        try:
            writer: Any = self._agent_writer()
            if writer is None:
                return {}
            snapshot: Dict[str, Any] = writer.snapshot()
            return snapshot
        except Exception as e:
            logger.debug("agent axis snapshot unavailable: %s", e, exc_info=True)
            return {}

    def _queue_skill(self, skill_ctx: SkillContext):
        """Queue skill for execution via the behavior library.

        The ONLY gateway from the old loop into the game: every skill is
        translated to behavior-library verbs first. Untranslatable intents
        (undirected place/build/eat, uncraftable craft, no-op looks)
        abstain here by architecture, not by patch.

        M9: 受理即把意圖寫入 agent 軸群組（戰鬥/空間軸）——寫入=閘道口
        受理時點，非「已送達 Luanti」；轉換失敗只記日誌不擋閘道。
        """
        try:
            self._agent_writer().write(skill_ctx)
        except Exception as e:
            logger.debug("agent axis write skipped: %s", e, exc_info=True)
        # Yield to a runner-fed behavior action: the executor's 10Hz writes
        # would otherwise overwrite it before the 0.5Hz poll drains it.
        if self.tick_count - self._behavior_hold_tick < 30:
            return
        # 背壓：超過上限就丟棄
        if self._action_queue_full():
            return
        from ai.multimodal.game_behaviors import expand_behavior, skill_to_behavior

        skill_id = skill_ctx.active_skill.value
        params = dict(skill_ctx.params or {})
        skill_id, params = self._maybe_redirect_to_look(skill_id, params)
        bid, bparams = skill_to_behavior(skill_id, params, craftable=self._craftable_check)
        if not bid:
            logger.debug(f"No behavior verb for skill {skill_id}, abstaining")
            return
        actions = expand_behavior(bid, bparams, self.current_state)
        if not actions:
            return
        try:
            if self.bridge is not None:
                self.bridge.queue_action(actions[0])
                self._note_feed(actions[0].get("type", ""))
        except Exception as e:
            logger.error(f"Queue skill failed: {e}")

    def _note_feed(self, action_type: str):
        """Record every action actually queued (diagnose context + bump)."""
        try:
            self._recent_actions.append(str(action_type))
        except Exception:
            logger.debug("recent-actions bookkeeping failed", exc_info=True)
        if action_type in ("step_ahead", "goto"):
            try:
                prop = self.current_state.proprioception if self.current_state else None
                pos = tuple(prop.position or (0, 0, 0)) if prop else (0, 0, 0)
            except Exception:
                pos = (0, 0, 0)
            self._last_loco = {"tick": self.tick_count, "pos": pos}

    def _check_library_reflexes(self) -> None:
        """Scan the behavior library for fired triggers (30-tick cooldown)."""
        try:
            for bid, b in BEHAVIORS.items():
                trigger = getattr(b, "trigger", None)
                if not trigger:
                    continue
                if self.tick_count - self._last_reflex.get(bid, -1000) < 30:
                    continue
                try:
                    fired = bool(trigger(self.current_state))
                except Exception:
                    logger.debug("Reflex trigger %s raised; skipping tick", bid, exc_info=True)
                    continue
                if fired:
                    self._last_reflex[bid] = self.tick_count
                    logger.warning(f"Reflex fired: {bid}")
                    self._start_behavior(bid, {}, f"reflex:{bid}")
                    return
        except Exception as e:
            logger.debug(f"Reflex check failed: {e}")

    def _check_bump_reflex(self) -> None:
        """Bump detector: locomotion fed but zero displacement -> turn."""
        try:
            if self.current_state is None:
                return
            if self._active_behavior or not self._last_loco:
                return
            age = self.tick_count - self._last_loco["tick"]
            if not 12 <= age < 40:
                return
            prop = self.current_state.proprioception
            pos = tuple(prop.position or (0, 0, 0)) if prop else (0, 0, 0)
            old = self._last_loco["pos"]
            dist = sum((a - b) ** 2 for a, b in zip(pos, old)) ** 0.5
            if dist < 0.4:
                logger.info("Bump detected (no displacement), turning")
                self._last_loco = None
                self._start_behavior("turn", {"degrees": 45}, "reflex:bump")
        except Exception as e:
            logger.debug(f"Bump check failed: {e}")

    def _check_reflexes(self):
        """Evaluate library-owned reflex triggers + bump detector.

        Surface (breath/lava) preempts anything; bump (locomotion fed but
        zero displacement) turns only when no behavior runs. Cooldowns stop
        flapping. Everything decided here lives in the behavior library —
        the poller only executes primitives.
        """
        if not self.current_state:
            return
        self._check_library_reflexes()
        self._check_bump_reflex()

    async def _execute_reflex(self):
        """L0: Execute reflex actions via bridge"""
        if not self.current_state or not self.current_state.proprioception:
            return

        # Get pending actions from bridge
        # This is handled by the polling bridge automatically
        pass

    # ------------------------------------------------------------------
    # L0 Policy 行為克隆（R74：資料收集 → hold-out 門訓練 → 權重持久化）
    # ------------------------------------------------------------------

    def _capture_bc_sample(
        self, skill_id: "SkillID", continuous_bias: np.ndarray, success: bool
    ) -> None:
        """把一次技能選擇記為行為克隆樣本（成功者為教師訊號）。

        樣本 = (當下感知, 當下執行的動作)。只有 success=True 的樣本才
        進 buffer——訓練目標是「複製會成功的行為」，失敗動作不示範。
        """
        try:
            state = self.current_state
            if state is None:
                return
            visual_latent = (
                np.zeros(self.config.policy_latent_dim, dtype=np.float32)
                if state.visual is None
                else np.asarray(state.visual.features, dtype=np.float32)[
                    : self.config.policy_latent_dim
                ]
            )
            proprio = np.zeros(32, dtype=np.float32)
            prop = state.proprioception
            if prop is not None:
                proprio[0] = prop.hp / max(prop.max_hp, 1.0)
                proprio[1] = prop.hunger / 20.0
                proprio[2] = prop.breath / 10.0
                proprio[3:6] = self._normalize_position(prop.position)
                proprio[6] = prop.yaw / np.pi
                proprio[7] = prop.pitch / (np.pi / 2)
                proprio[8] = 1.0 if prop.is_on_ground else 0.0
            skill_idx = list(SkillID).index(skill_id)
            continuous = np.zeros(self.config.policy_continuous_dim, dtype=np.float32)
            continuous[0] = continuous_bias[0] if len(continuous_bias) > 0 else 0.0
            continuous[1] = continuous_bias[1] if len(continuous_bias) > 1 else 0.0
            continuous[2] = continuous_bias[2] if len(continuous_bias) > 2 else 0.0
            self._bc_buffer.append(
                {
                    "visual_latent": visual_latent,
                    "proprioception": proprio,
                    "continuous": continuous,
                    "discrete": skill_idx,
                }
            )
        except Exception as e:
            logger.debug(f"BC capture failed: {e}")

    async def _train_policy_periodic(self) -> None:
        """週期行為克隆訓練：hold-out 學習門過了才保存權重（R74）。

        沒有學習門過門＝一切如舊（Xavier/上次訓練的權重），如實記錄，
        不把擬合雜訊當成果（RELEASE_CRITERIA 第 4 維）。
        """
        if not self._bc_enabled or self.policy is None:
            return
        if len(self._bc_buffer) < self.config.policy_min_samples:
            return
        try:
            dataset = list(self._bc_buffer)
            result = self.policy.train_behavior_cloning(
                dataset,
                epochs=self.config.policy_epochs,
                lr=self.config.policy_lr,
            )
            if result.get("learned"):
                self._policy_trained = True
                self._last_train_time = time.time()
                if self._policy_weights_path:
                    self.policy.save_weights(self._policy_weights_path)
                imp = result.get("improvement", {})
                logger.info(
                    f"Policy BC trained: mae+{imp.get('mae')} acc+{imp.get('acc')} "
                    f"(n={result.get('train_samples')}/{result.get('val_samples')})"
                )
            else:
                logger.info(f"Policy BC skipped: {result.get('reason')}")
        except Exception as e:
            logger.warning(f"Policy BC training failed: {e}")

    async def _store_observation_memory(self):
        """把「剛剛看到了什麼」寫成 HAM episodic（識別→記憶閉環）。

        scan 給世界語義（附近有什麼節點），vision 給射線視角。每 30s
        一筆，記住「在什麼位置看到了什麼」——HAM recall 時可回「我
        之前在東邊看過一棵樹」。
        """
        try:
            if not self.memory or not self.current_state:
                return
            from ai.multimodal.game_memory_bridge import GameExperience, MemoryType

            prop = self.current_state.proprioception
            pos = self._normalize_position(getattr(prop, "position", (0, 0, 0)))
            scan = self._last_scan or {}
            vision = self._last_vision or {}
            scan_nodes = [n.get("node", "") for n in (scan.get("nodes") or [])][:10]
            seen = [n for n in scan_nodes if n and n != "air"]
            if not seen:
                rays = vision.get("rays") or []
                seen = [str(r.get("node")) for r in rays if r.get("node", "air") != "air"]
            if not seen:
                return  # 沒看到值得記的東西，不產生垃圾記憶
            # 去重：同一地點同一批節點只寫一次 HAM（每 30s 重複觀察是噪音）
            sig = (f"{pos[0]:.0f}_{pos[1]:.0f}_{pos[2]:.0f}", tuple(sorted(seen)))
            if sig in self._obs_signatures:
                return
            self._obs_signatures.add(sig)
            if len(self._obs_signatures) > 200:
                self._obs_signatures.clear()  # 簡單重置，避免無界成長
            await self.memory.store_experience(
                GameExperience(
                    exp_id=f"obs_{self.tick_count}",
                    memory_type=MemoryType.EPISODIC,
                    timestamp=time.time(),
                    position=pos,
                    action="observe",
                    context={
                        "seen_nodes": seen[:10],
                        "sources": [s for s, d in (("scan", scan), ("vision", vision)) if d],
                    },
                    outcome={"seen_count": len(seen)},
                    reward=0.0,
                    tags=["observation"],
                )
            )
        except Exception as e:
            logger.debug(f"Observation memory store failed: {e}")

    def _state_summary(self) -> str:
        """One-paragraph snapshot for LLM prompts (dialogue/compose)."""
        try:
            prop = self.current_state.proprioception if self.current_state else None
            pos = getattr(prop, "position", (0, 0, 0)) if prop else (0, 0, 0)
            inv = dict(getattr(prop, "inventory", {}) or {}) if prop else {}
            hp = f"{getattr(prop, 'hp', '?')}/{getattr(prop, 'max_hp', 20)}" if prop else "?"
            goal = self.current_goal.value if self.current_goal else "none"
            cur = self.executor.get_current_subgoal() if self.executor else None
            sg = cur.subgoal_id if cur else "none"
            # 記得的附近地點（讓對話能引用空間記憶）
            near = ""
            try:
                if self.memory is not None:
                    spots = self.memory.find_unexplored(pos, max_dist=40, min_age_sec=60)
                    if spots:
                        near = f"，附近記得有 {spots.notes or spots.node_type} @({spots.position[0]:.0f},{spots.position[1]:.0f},{spots.position[2]:.0f})"
            except Exception:
                near = ""
            bc = ""
            if self._policy_trained:
                bc = f"；L0 已訓練（{len(self._bc_buffer)} 樣本，信心 {self._last_policy_confidence:.2f}）"
            return (
                f"位置 {pos}，背包 {inv or '空'}，血量 {hp}，當前目標 {goal}，子目標 {sg}{near}{bc}"
            )
        except Exception:
            return "狀態未知"

    @staticmethod
    def _is_chat_echo(say: str, message: str) -> bool:
        """Echo guard: small models sometimes parrot the input as the reply."""
        return bool(
            say
            and message
            and (
                say.strip() == message.strip()
                or message.strip() in say
                and len(say) < len(message) + 8
            )
        )

    def _queue_chat_say(self, say: str) -> None:
        """Queue one in-game chat line to the polling bridge."""
        try:
            if self.bridge is not None:
                self.bridge.queue_action({"type": "chat", "message": say})
        except Exception as e:
            logger.error(f"Queue chat failed: {e}")

    async def _store_chat_memory(self, player: str, message: str, say: str, bid: str) -> None:
        """Store the overheard chat + reply as one HAM episodic memory."""
        try:
            if self.memory:
                from ai.multimodal.game_memory_bridge import GameExperience, MemoryType

                prop = self.current_state.proprioception if self.current_state else None
                pos = tuple(getattr(prop, "position", (0, 0, 0)) or (0, 0, 0))
                await self.memory.store_experience(
                    GameExperience(
                        exp_id=f"chat_{int(time.time() * 1000)}",
                        memory_type=MemoryType.EPISODIC,
                        timestamp=time.time(),
                        position=(float(pos[0]), float(pos[1]), float(pos[2])),
                        action="chat",
                        context={"player": player, "message": message},
                        outcome={"say": say, "behavior": bid},
                        reward=0.5,
                        tags=["chat", player],
                    )
                )
        except Exception as e:
            logger.debug(f"Chat memory store failed: {e}")

    async def _handle_chat_event(self, ev: Dict[str, Any]):
        """Overheard a player: LLM decides what to say + do (with fallback)."""
        player = str(ev.get("player", "?"))
        message = str(ev.get("message", "")).strip()
        if not message or player == "Angela" or message.startswith("[Angela]"):
            return
        logger.info(f"Overheard chat from {player}: {message}")

        summary = self._state_summary()
        history = list(self._chat_history)
        say, bid = "", ""
        bparams: Dict[str, Any] = {}
        try:
            dec = await self.llm.adecide_chat(player, message, summary, history)
            say = (dec.say or "").strip()
            bid = dec.behavior_id or ""
            bparams = dec.params or {}
        except Exception as e:
            logger.warning(f"LLM chat decision failed, keyword fallback: {e}")
            say, bid, bparams = self._fallback_chat(player, message)

        say = say[:300]
        if self._is_chat_echo(say, message):
            logger.warning("LLM echoed chat, using fallback line instead")
            say, bid, bparams = self._fallback_chat(player, message)
            say = say[:300]
        logger.info(f"Angela replies to {player}: {say}")
        if say:
            self._chat_history.append(f"{player}: {message}")
            self._chat_history.append(f"Angela: {say}")
            self._queue_chat_say(say)
        if bid and bid in BEHAVIORS:
            self._start_behavior(bid, bparams, f"chat:{player}")

        await self._store_chat_memory(player, message, say, bid)

    @staticmethod
    def _fallback_chat(player: str, message: str):
        """Keyword intent fallback when the LLM is unreachable."""
        if any(k in message for k in ("砍", "樹", "tree", "chop")):
            return "好，我去找棵樹砍！", "scout", {"node": "default:tree"}
        if any(k in message for k in ("挖", "dig", "採")):
            return "收到，我來挖！", "dig_burst", {"n": 5}
        if any(k in message for k in ("來", "過來", "come", "follow", "跟")):
            return "我來了！", "walk", {"steps": 3}
        if any(k in message for k in ("停", "等", "wait", "stop")):
            return "好，我待一下。", "wait", {"ticks": 30}
        if any(k in message for k in ("轉", "看", "turn", "look")):
            return "我看看四周。", "look_scan", {}
        return "我在呢，我聽到了！", "", {}

    def _start_behavior(self, bid: str, params: Dict[str, Any], reason: str):
        b = BEHAVIORS.get(bid)
        if not b:
            return
        ok, missing = b.preconditions(self.current_state)
        merged = b.with_defaults(params)
        basis = self._last_vision if b.wait_for == "vision" else self._last_scan
        basis_seq = basis.get("seq", 0) if isinstance(basis, dict) else 0
        self._active_behavior = {
            "id": bid,
            "params": merged,
            "reason": reason,
            "actions": expand_behavior(bid, merged, self.current_state) if ok else [],
            "idx": 0,
            "started": self.tick_count,
            "inv_start": dict(self._last_inventory or {}),
            "retries": 0,
            "blocked": not ok,
            "missing": missing,
            "wait_for": b.wait_for,
            "scan_seq": basis_seq,
            "goto_basis": self._last_goto,
        }
        logger.info(f"Behavior started: {bid} ({reason}) blocked={not ok} {missing}")

    async def _ground_wait_survey(self, ab: Dict[str, Any]) -> None:
        """Two-phase grounding for scout/vision: wait for the fresh survey
        record, then finish (or time out if the survey never landed).
        """
        wait_for = ab.get("wait_for", "")
        store = self._last_scan if wait_for == "scan" else self._last_vision
        store = store if isinstance(store, dict) else None
        if store and store.get("seq", 0) != ab.get("scan_seq", 0):
            if wait_for == "scan":
                await self._finish_scout(ab, store)
            else:
                await self._finish_vision(ab, store)
            return
        if self.tick_count - ab["started"] > 120:
            await self._settle_behavior(False, f"{wait_for}_timeout")

    async def _ground_arrival(self, ab: Dict[str, Any]) -> None:
        """Goto grounding: judge arrival from the freshest goto report."""
        # Freshness: ignore reports predating this behavior, or a
        # previous walk's failure settles the new one instantly.
        cur = self._last_goto if isinstance(self._last_goto, dict) else None
        if cur is not None and cur is not ab.get("goto_basis"):
            status = cur.get("status")
            if status == "arrived":
                await self._settle_behavior(True, "")
                return
            if status in ("failed", "aborted"):
                await self._settle_behavior(False, f"goto_{cur.get('reason', 'unknown')}")
                return

    async def _ground_any_pickup(self, ab: Dict[str, Any], b, pickups: Dict[str, int]) -> None:
        """No-pickup grounding: grace window, one adjust retry, then fail."""
        # Give the last fed action a full poll cycle to land before
        # calling it a miss (observed: dig_at judged 0.1s after feed).
        if (self.tick_count - self._last_behavior_feed_tick) < 25:
            return
        if b.adjust and ab["retries"] < 1:
            ab["params"] = b.adjust(
                ab["params"],
                BehaviorFeedback(
                    behavior_id=ab["id"],
                    params=ab["params"],
                    ticks_used=self.tick_count - ab["started"],
                    pickups=pickups,
                    completed=False,
                    fail_reason="no_pickup",
                ),
            )
            ab["actions"] = b.expand(ab["params"], self.current_state)
            ab["idx"] = 0
            ab["started"] = self.tick_count
            ab["retries"] += 1
            logger.info(f"Behavior adjusted: {ab['id']} -> {ab['params']}")
            return
        await self._settle_behavior(False, "no_pickup")

    async def _ground_steps_done(self, ab: Dict[str, Any]) -> None:
        """steps_done: settle only after the queue demonstrably drained
        (slot-hold mutes the executor, so empty really means consumed).
        """
        try:
            drained = len(getattr(self.bridge, "pending_actions", [])) == 0
        except Exception:
            drained = False
        if drained and (self.tick_count - self._last_behavior_feed_tick) >= 15:
            await self._settle_behavior(True, "")

    async def _tick_behavior_grounding(self, ab: Dict[str, Any], b) -> None:
        """Exhausted-actions grounding phase (always terminal for the tick)."""
        wait_for = ab.get("wait_for", "")
        if wait_for in ("scan", "vision"):
            await self._ground_wait_survey(ab)
            return
        if b.success_criteria == "arrived":
            await self._ground_arrival(ab)
            return
        pickups = self._behavior_pickups(ab)
        if b.success_criteria == "any_pickup" and not pickups:
            await self._ground_any_pickup(ab, b, pickups)
            return
        await self._ground_steps_done(ab)

    def _tick_behavior_feed(self, ab: Dict[str, Any]) -> None:
        """Feed the next action when the queue is drained (or 2s stale)."""
        try:
            pending = len(getattr(self.bridge, "pending_actions", []))
        except Exception:
            pending = 0
        if pending == 0 or (self.tick_count - self._last_behavior_feed_tick) >= 20:
            nxt = ab["actions"][ab["idx"]]
            ab["idx"] += 1
            self._last_behavior_feed_tick = self.tick_count
            self._behavior_hold_tick = self.tick_count
            try:
                if self.bridge is not None:
                    self.bridge.queue_action(nxt)
                    self._note_feed(nxt.get("type", ""))
            except Exception as e:
                logger.error(f"Queue behavior action failed: {e}")

    async def _tick_behavior(self):
        """Feed one behavior action per drain; settle on done/timeout."""
        ab = self._active_behavior
        if not ab:
            return
        b = BEHAVIORS.get(ab["id"])
        if not b:
            self._active_behavior = None
            return

        if ab.get("blocked"):
            await self._settle_behavior(False, f"blocked:{','.join(ab.get('missing', []))}")
            return

        actions = ab["actions"]
        if not actions:
            # wait counts ticks; anything else expanding to nothing means
            # bad params (e.g. LLM goto without pos) — fail, don't fake success.
            if ab["id"] != "wait":
                await self._settle_behavior(False, "empty_expand")
                return
            target = int(ab["params"].get("ticks", 20))
            if self.tick_count - ab["started"] >= max(target, 1):
                await self._settle_behavior(True, "")
            return

        if ab["idx"] >= len(actions):
            # Two-phase grounding: scout/vision wait for their survey, then
            # either flinch (rule) or the LLM picks a coordinate and chains
            # the next behavior. Timeouts guard lost surveys.
            await self._tick_behavior_grounding(ab, b)
            return

        self._tick_behavior_feed(ab)

        limit = 600 if b.success_criteria == "arrived" else 60 + 25 * len(actions)
        if self.tick_count - ab["started"] > limit:
            await self._settle_behavior(False, "timeout")

    def _behavior_pickups(self, ab: Dict[str, Any]) -> Dict[str, int]:
        try:
            prop = self.current_state.proprioception if self.current_state else None
            cur = dict((prop.inventory if prop else {}) or {})
        except Exception:
            cur = {}
        start = ab.get("inv_start", {}) or {}
        out = {}
        for k, v in cur.items():
            try:
                grown = int(v) - int(start.get(k, 0))
            except (TypeError, ValueError):
                continue
            if grown > 0:
                out[str(k)] = grown
        return out

    def _mark_goto_visited(self, ab: Dict[str, Any]) -> None:
        """到場標記：goto 成功＝親訪，刷新附近地點 last_visited/visit_count
        （好奇心語意基準：看過≠去過）。
        """
        try:
            prop = self.current_state.proprioception if self.current_state else None
            if prop is not None:
                self.memory.mark_visited(self._normalize_position(prop.position))
        except Exception as e:
            logger.debug(f"mark_visited failed: {e}")

    def _run_behavior_followup(self) -> None:
        """Follow-up chain (e.g. scout -> goto -> dig_at the tree): the
        finished behavior leaves the next link, run only on success.
        """
        follow = getattr(self, "_behavior_followup", None)
        self._behavior_followup = None
        if follow and follow.get("behavior_id") in BEHAVIORS:
            logger.info(f"Behavior follow-up: {follow['behavior_id']}")
            self._start_behavior(follow["behavior_id"], follow.get("params", {}), "follow-up")

    async def _store_behavior_memory(
        self, ab: Dict[str, Any], completed: bool, reason: str, pickups: Dict[str, int]
    ) -> None:
        """Store the settled behavior as one HAM procedural memory."""
        try:
            if self.memory:
                from ai.multimodal.game_memory_bridge import GameExperience, MemoryType

                prop = self.current_state.proprioception if self.current_state else None
                pos = tuple(getattr(prop, "position", (0, 0, 0)) or (0, 0, 0))
                await self.memory.store_experience(
                    GameExperience(
                        exp_id=f"behavior_{int(time.time() * 1000)}",
                        memory_type=MemoryType.PROCEDURAL,
                        timestamp=time.time(),
                        position=(float(pos[0]), float(pos[1]), float(pos[2])),
                        action=ab["id"],
                        context={"params": ab["params"], "reason": ab.get("reason", "")},
                        outcome={"completed": completed, "reason": reason, "pickups": pickups},
                        reward=1.0 if completed else -0.2,
                        tags=["behavior", ab["id"]],
                    )
                )
        except Exception as e:
            logger.debug(f"Behavior memory store failed: {e}")

    async def _settle_behavior(self, completed: bool, reason: str):
        ab = self._active_behavior
        self._active_behavior = None
        if not ab:
            return
        pickups = self._behavior_pickups(ab)
        try:
            self._total_pickups = int(getattr(self, "_total_pickups", 0)) + sum(
                int(v) for v in pickups.values()
            )
        except Exception:
            logger.debug("total-pickups counter update failed", exc_info=True)
        logger.info(
            f"Behavior settled: {ab['id']} completed={completed} "
            f"reason={reason} pickups={pickups}"
        )
        if completed and ab.get("id") == "goto" and self.memory and self.current_state:
            self._mark_goto_visited(ab)
        if completed:
            self._run_behavior_followup()
        await self._store_behavior_memory(ab, completed, reason, pickups)

    async def _finish_scout(self, ab: Dict[str, Any], scan: Dict[str, Any]):
        """Scout phase two: LLM turns surveyed nodes into a goto coordinate."""
        nodes = scan.get("nodes", []) or []
        node_lines = "\n".join(
            f"- {n.get('node')} at ({n.get('x')},{n.get('y')},{n.get('z')})" for n in nodes[:12]
        )
        await self._settle_behavior(True, "scan_done")
        if not nodes:
            logger.info("Scout found nothing")
            return
        task = (
            f"從掃描結果選一個地點走過去（{ab['params'].get('node', '')}，"
            f"原因是: {ab.get('reason', '')}）。偏好最近的，目的地站在目標旁邊 "
            f"2 米（y 取目標 y）。\n掃描結果:\n{node_lines}"
        )
        picked_pos = None
        picked_walked = False
        try:
            from ai.multimodal.game_behaviors import AIM_BEHAVIORS

            order = await self.llm.acompose_behavior(
                task, self._state_summary(), [], only_behaviors=AIM_BEHAVIORS, max_tokens=128
            )
            if order.behavior_id in ("goto", "look_at", "dig_at") and order.params.get("pos"):
                picked_pos = order.params["pos"]
                picked_walked = order.behavior_id == "goto"
                self._start_behavior(order.behavior_id, order.params, f"scout-pick:{ab['id']}")
            else:
                logger.warning(f"Scout pick rejected (no pos): {order.behavior_id}")
        except Exception as e:
            logger.warning(f"Scout pick LLM failed, nearest fallback: {e}")
        if picked_pos is None:
            if not nodes:
                return
            n0 = nodes[0]
            picked_pos = {"x": n0["x"], "y": n0["y"], "z": n0["z"]}
            picked_walked = True
            self._start_behavior("goto", {"pos": picked_pos}, "scout-fallback")
        # After walking to a scouted resource, dig it: scout -> goto ->
        # dig_at completes "go chop that tree" as one intent. Only when
        # she actually walked there (dig_at reaches 6.5m).
        if picked_walked:
            self._behavior_followup = {"behavior_id": "dig_at", "params": {"pos": picked_pos}}

    async def _finish_vision(self, ab: Dict[str, Any], vision: Dict[str, Any]):
        """Vision phase two: aim at interest (LLM).

        Water avoidance is NOT here: it lives in the poller as a per-poll
        forward-ray reflex. A 15s-cadence runner branch is a decision, and
        calling it a reflex was a layering mistake.
        """
        rays = vision.get("rays", []) or []
        await self._settle_behavior(True, "vision_done")
        if not rays:
            return
        boring = {"air", "default:dirt", "default:sand", "default:dirt_with_grass"}
        if all(str(r.get("node", "air")) in boring for r in rays):
            logger.debug("Vision: nothing interesting")
            return
        ray_lines = "\n".join(
            f"- {r.get('node')} {r.get('dist')}m (yaw {r.get('yaw_off')})" for r in rays
        )
        task = (
            "你剛睜眼看了四周。選一個最值得注意的東西（優先樹/煤/石頭，忽略空氣；"
            "全是土和沙就選個近的）：3 米內用 look_at 面對它或 dig_at 挖它，"
            "3 米外用 goto 走過去。只做一步。\n"
            f"視線:\n{ray_lines}"
        )
        try:
            from ai.multimodal.game_behaviors import AIM_BEHAVIORS

            order = await self.llm.acompose_behavior(
                task, self._state_summary(), [], only_behaviors=AIM_BEHAVIORS, max_tokens=128
            )
            if order.behavior_id in ("look_at", "goto", "dig_at") and order.params.get("pos"):
                self._start_behavior(order.behavior_id, order.params, "vision-aim")
                return
            logger.info(f"Vision aim stood down: {order.behavior_id}")
        except Exception as e:
            logger.warning(f"Vision aim LLM failed: {e}")

    async def _consolidate_memory(self):
        """Consolidate experiences into long-term memory"""
        if not self.memory or not self.current_state:
            return

        # Store recent experience
        exp: Dict[str, Any] = {
            "tick": self.tick_count,
            "position": (
                self.current_state.proprioception.position
                if self.current_state.proprioception
                else (0, 0, 0)
            ),
            "action": "autonomous",
            "context": {
                "goal": self.current_goal.value if self.current_goal else None,
                "subgoal": (
                    self.executor._current.subgoal.subgoal_id if self.executor._current else None
                ),
            },
            "outcome": {"position_change": True},
            "reward": 0.1,  # Small positive reward for surviving
            "tags": ["autonomous", "tick_" + str(self.tick_count)],
        }

        from ai.multimodal.game_memory_bridge import GameExperience, MemoryType

        exp_obj = GameExperience(
            exp_id=f"exp_{self.tick_count}",
            memory_type=MemoryType.EPISODIC,
            timestamp=time.time(),
            position=(
                self.current_state.proprioception.position
                if self.current_state.proprioception
                else (0, 0, 0)
            ),
            action="autonomous_tick",
            context=exp["context"],
            outcome=exp["outcome"],
            reward=exp["reward"],
            tags=exp["tags"],
        )
        await self.memory.store_experience(exp_obj)

        # Feed task outcomes into the shared affect/lifecycle loops so the
        # game agent and the chat pipeline react to the same history
        try:
            completed = len(getattr(self.executor, "_completed", []) or [])
            failed = len(getattr(self.executor, "_failed", []) or [])
            d_done = completed - self._last_completed
            d_fail = failed - self._last_failed
            self._last_completed, self._last_failed = completed, failed
            if d_done or d_fail:
                total = max(1, d_done + d_fail)
                # 定義（非事實）：task_success_ratio := (1+完成數)/(1+總任務數)。
                # 此值經歷史參數名 engagement_ratio 傳入情緒/生命週期迴圈，
                # 與 chat 管線的「回應長度比」proxy 共用同一參數名但語意不同
                # （任務完成率 vs 字元長度比），兩者皆非使用者投入度的量測。
                task_success_ratio = (1.0 + d_done) / (1.0 + total)
                # 定義（非事實）：success := 完成數 >= 失敗數（本批次）。
                success = d_done >= d_fail
                if self.emotion is not None:
                    self.emotion.process_interaction_feedback(
                        engagement_ratio=task_success_ratio,
                        had_error=not success,
                        response_success=success,
                    )
                if self.lifecycle is not None and hasattr(
                    self.lifecycle, "feed_interaction_outcome"
                ):
                    self.lifecycle.feed_interaction_outcome(
                        engagement_ratio=task_success_ratio, success=success
                    )
        except Exception as e:
            logger.debug(f"Affect feedback failed: {e}")

    def _log_status(self):
        """Log agent status"""
        uptime = time.time() - self.start_time
        directive = self.strategy_engine.get_directive() if self.strategy_engine else {}
        current_sub = self.executor.get_current_subgoal() if self.executor else None
        logger.info(
            f"Tick {self.tick_count} | Uptime: {uptime:.1f}s | "
            f"Goal: {self.current_goal.value if self.current_goal else 'None'} | "
            f"Subgoal: {current_sub.subgoal_id if current_sub else 'None'} | "
            f"Exploration: {directive.get('exploration_weight', 0):.2f} | "
            f"Risk: {directive.get('risk_tolerance', 0):.2f}"
        )

    async def _cleanup_memory_saving(self) -> None:
        """Final experience save + spatial persistence (memory-backed)."""
        # Final save - create a proper experience object
        try:
            from ai.multimodal.game_memory_bridge import GameExperience, MemoryType

            exp = GameExperience(
                exp_id=f"shutdown_{int(time.time())}",
                memory_type=MemoryType.EPISODIC,
                timestamp=time.time(),
                position=(0, 0, 0),
                action="shutdown",
                context={},
                outcome={},
                reward=0.0,
                tags=["shutdown"],
            )
            await self.memory.store_experience(exp)
        except Exception as e:
            logger.warning(f"Final memory save failed: {e}")

        # 空間記憶持久化：重啟後記得世界長什麼樣
        try:
            if self._spatial_path:
                if self.memory.save_spatial(self._spatial_path):
                    logger.info(f"Spatial memory saved to {self._spatial_path}")
        except Exception as e:
            logger.warning(f"Spatial memory save failed: {e}")

    async def _cleanup_lifecycle_save(self) -> None:
        """生命狀態最終同步：遊戲進程的成長（探索次數、成敗）寫回共享檔"""
        if self.lifecycle is None:
            return
        try:
            self.lifecycle.save_state(self.lifecycle._persist_path)
            logger.info("Lifecycle state saved (shared with main server)")
        except Exception as e:
            logger.warning(f"Lifecycle state save failed: {e}")

    async def cleanup(self):
        """Cleanup resources"""
        logger.info("Shutting down Angela...")
        self.running = False

        if self.bridge:
            await self.bridge.stop()
        if self.llm:
            await self.llm.close()
        if self.memory:
            await self._cleanup_memory_saving()

        # 生命狀態最終同步
        if self.lifecycle is not None and getattr(self.lifecycle, "_persist_path", None):
            await self._cleanup_lifecycle_save()

        logger.info("Angela shutdown complete")

    async def stop(self):
        """Stop the agent"""
        self.running = False


async def main():
    """Main entry point"""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

    config = AngelaConfig()
    agent = AngelaAutonomousAgent(config)

    # Setup signal handlers
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(agent.stop()))

    try:
        await agent.start()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
    finally:
        await agent.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
