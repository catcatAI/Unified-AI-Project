"""game-rpg CLI 端到端整合冒煙：echo 指令序列餵 run_game.py 進程，斷言輸出關鍵幀。

路徑經單一 GAME_RPG_ROOT resolver（game.game_rpg_path）；缺席時 skip 而非
讀寫 Unified 內部舊路徑。執行於 tmp_path 隔離複本，絕不讀寫真實
data/save_game.json 或 data/world_clock.json。
"""

import os
import shutil
import subprocess
import sys

import pytest
from game.game_rpg_path import resolve_game_rpg_root

COMMAND_SEQUENCE = "\n".join(["", "", "1", "6", "q", "n"]) + "\n"

KEY_FRAMES = (
    "CLI 角色扮演模擬",
    "按 Enter 開始",
    "選擇開始時代",
    "選擇你的角色",
    "你選擇了: ",
    "CC-01",
    "自動接受主線任務: 鏡湖的秘密",
    "遊戲結束。謝謝遊玩!",
)


@pytest.fixture()
def isolated_game(tmp_path):
    root = resolve_game_rpg_root()
    if root is None:
        pytest.skip("Game-RPG unavailable; set GAME_RPG_ROOT")
    target = tmp_path / "game-rpg"
    shutil.copytree(
        root.path,
        target,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )
    return target


def test_run_game_echo_sequence_key_frames(isolated_game):
    proc = subprocess.run(
        [sys.executable, str(isolated_game / "run_game.py")],
        input=COMMAND_SEQUENCE,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(isolated_game),
        timeout=90,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"run_game.py exited {proc.returncode}:\n{output[-3000:]}"
    assert "Traceback" not in output, output[-3000:]
    for frame in KEY_FRAMES:
        assert frame in output, f"missing key frame {frame!r} in output:\n{output[-3000:]}"
