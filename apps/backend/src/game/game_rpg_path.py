# -*- coding: utf-8 -*-
"""單一 Game-RPG 根路徑 resolver（Unified backend 唯一錨點）。

解析順序：
1. 環境變數 ``GAME_RPG_ROOT``（最優先；只要該變數存在，即使空白或指向
   不存在/無效根，也明確 unavailable、不回退 sibling，方便測試與部署關閉整合）。
2. 僅在該變數**未設定**時，嘗試本機 sibling ``../遊戲BOX/Game-RPG``
   或 ``../GameBOX/Game-RPG``。

absent 時回 None / ``require_game_rpg_root()`` 拋 ``GameRpgUnavailableError``；
絕不複製卡片或程式碼，也不假設遊戲位於 Unified repo 的子目錄，一律由外部根解析。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_VAR = "GAME_RPG_ROOT"
_REPO_ROOT = Path(__file__).resolve().parents[4]
_SIBLING_CANDIDATES = (
    _REPO_ROOT.parent / "遊戲BOX" / "Game-RPG",
    _REPO_ROOT.parent / "GameBOX" / "Game-RPG",
)
_CARDS_REL = Path("data") / "game_cards.json"


class GameRpgUnavailableError(RuntimeError):
    """Game-RPG 缺席或卡片資料不可用（後端應明確回報 503 / degraded）。"""


@dataclass(frozen=True)
class GameRpgRoot:
    path: Path
    source: str  # "env" | "sibling"

    @property
    def cards_path(self) -> Path:
        return self.path / _CARDS_REL

    @property
    def data_dir(self) -> Path:
        return self.path / "data"

    @property
    def axis_system_path(self) -> Path:
        return self.path / "axis_system.py"

    @property
    def run_game_path(self) -> Path:
        return self.path / "run_game.py"

    def file(self, *parts: str) -> Path | None:
        candidate = self.path.joinpath(*parts)
        return candidate if candidate.is_file() else None


def _is_valid_root(path: Path) -> bool:
    return path.is_dir() and (path / _CARDS_REL).is_file()


def resolve_game_rpg_root() -> GameRpgRoot | None:
    """回傳可用的 ``GameRpgRoot``；缺席時回 None（不 import 崩潰）。"""
    env = os.environ.get(ENV_VAR)
    if env is not None:
        value = env.strip()
        if value:
            candidate = Path(value).expanduser().resolve()
            if _is_valid_root(candidate):
                return GameRpgRoot(candidate, source="env")
        # 變數存在（空值/空白/無效路徑）即明確關閉整合，不回退 sibling
        return None
    for candidate in _SIBLING_CANDIDATES:
        if _is_valid_root(candidate):
            return GameRpgRoot(candidate.resolve(), source="sibling")
    return None


def require_game_rpg_root() -> GameRpgRoot:
    """與 ``resolve_game_rpg_root()`` 相同，但缺席時拋明確 unavailable 錯誤。"""
    root = resolve_game_rpg_root()
    if root is None:
        raise GameRpgUnavailableError(
            f"Game-RPG is unavailable; set {ENV_VAR} to a Game-RPG root containing "
            f"{_CARDS_REL.as_posix()}"
        )
    return root


def get_cards_path() -> Path | None:
    root = resolve_game_rpg_root()
    return root.cards_path if root is not None else None


__all__ = [
    "ENV_VAR",
    "GameRpgRoot",
    "GameRpgUnavailableError",
    "resolve_game_rpg_root",
    "require_game_rpg_root",
    "get_cards_path",
]
