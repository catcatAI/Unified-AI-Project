"""
ANGELA-MATRIX: [L3-L4] [β] [B] [L2]
TaskManagerHandler — manages a simple JSON-backed task list.
"""

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List

from core.i18n.i18n_manager import t
from core.utils import any_keyword

logger = logging.getLogger(__name__)

_TASKS_DIR = Path.home() / ".angela" / "tasks"
_TASKS_FILE = _TASKS_DIR / "tasks.json"


def _load_tasks() -> List[Dict[str, Any]]:
    if _TASKS_FILE.exists():
        try:
            data = json.loads(_TASKS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
            return []
        except (json.JSONDecodeError, ValueError):
            backup = _TASKS_DIR / "tasks.json.bak"
            if backup.exists():
                try:
                    data = json.loads(backup.read_text(encoding="utf-8"))
                    # 主路徑有 isinstance 守衛，備援路徑補齊（否則損毀的合法 JSON
                    # 非 list 會以外形污染呼叫方）。
                    return data if isinstance(data, list) else []
                except Exception as e:
                    logger.warning(f"Task backup read failed: {e}", exc_info=True)
    return []


def _save_tasks(tasks: List[Dict[str, Any]]) -> None:
    _TASKS_DIR.mkdir(parents=True, exist_ok=True)
    if _TASKS_FILE.exists():
        try:
            import shutil

            shutil.copy2(_TASKS_FILE, _TASKS_DIR / "tasks.json.bak")
        except Exception as e:
            logger.warning(f"Task backup copy failed: {e}", exc_info=True)
    _TASKS_FILE.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")


def _is_question(text: str) -> bool:
    """True when the text asks something instead of ordering something."""
    import re

    stripped = (text or "").strip()
    if not stripped:
        return True
    if stripped.endswith(("?", "？")):
        return True
    return bool(
        re.search(
            r"什麼|哪|誰|為什麼|怎麼|幾點|嗎\?|是不是|有沒有|what|who|where|when|why|how",
            stripped,
            re.IGNORECASE,
        )
    )


class TaskManagerHandler:
    """Manages tasks: create, list, complete, delete, update."""

    async def handle(self, text: str, intent: str = "task") -> str:
        action, payload = self._parse(text)
        if action == "none":
            # A question is not a task command: "我剛才說我在哪裡工作？" must
            # not create a task. An empty answer lets the router fall through.
            return ""
        if action == "plan":
            return await asyncio.to_thread(self._plan, payload)
        if action == "create":
            return await asyncio.to_thread(self._create, payload)
        elif action == "list":
            return await asyncio.to_thread(self._list)
        elif action == "complete":
            return await asyncio.to_thread(self._complete, payload)
        elif action == "delete":
            return await asyncio.to_thread(self._delete, payload)
        elif action == "update":
            return await asyncio.to_thread(self._update, payload)
        else:
            return t("task_ops.available_ops")

    def _parse(self, text: str) -> tuple:
        import re

        text = text.strip()
        if any_keyword(text, ("建立任務", "新增任務", "添加任務", "add task", "create task")):
            m = re.search(r"[：:]\s*(.+)", text)
            title = (
                m.group(1).strip()
                if m
                else re.sub(
                    r"建立任務|新增任務|添加任務|add task|create task",
                    "",
                    text,
                    flags=re.IGNORECASE,
                ).strip()
            )
            return "create", {"title": title}
        if any_keyword(text, ("任務列表", "待辦事項", "todo list", "task list", "list tasks")):
            return "list", {}
        if any_keyword(text, ("完成任務", "完成待辦", "complete task")):
            m = re.search(r"[#＃]?\s*(\d+)", text)
            return "complete", {"id": int(m.group(1))} if m else ("complete", {"title": text})
        if any_keyword(text, ("刪除任務", "移除任務", "delete task", "remove task")):
            m = re.search(r"[#＃]?\s*(\d+)", text)
            return "delete", {"id": int(m.group(1))} if m else ("delete", {"title": text})
        if any_keyword(text, ("更新任務", "修改任務", "update task")):
            m = re.search(r"[#＃]?\s*(\d+)\s*[：:]\s*(.+)", text)
            if m:
                return "update", {"id": int(m.group(1)), "title": m.group(2).strip()}
            return "update", {"title": text}
        if any_keyword(
            text, ("拆解任務", "拆分任務", "規劃任務", "拆成步驟", "怎麼拆", "plan task")
        ):
            return self._parse_plan(text)
        # If query mentions tasks but no specific action → show task list
        if any_keyword(text, ("任務", "task", "待辦", "todo")):
            return "list", {}
        # A question is not a command: creating a task out of a question is
        # the worst possible answer (it also loses the user's words).
        if _is_question(text):
            return "none", {}
        return "create", {"title": text}

    @staticmethod
    def _parse_plan(text: str) -> tuple:
        """Strip planning verbs and return the cleaned goal (plan branch of _parse)."""
        import re

        target = text
        for verb in ("拆解任務", "拆分任務", "規劃任務", "拆成步驟", "怎麼拆", "plan task"):
            target = re.sub(verb, "", target, flags=re.IGNORECASE)
        target = re.sub(r"^[：:，,、\s]+", "", target).strip()
        return "plan", {"goal": target or text}

    def _plan(self, payload: Dict[str, Any]) -> str:
        """Capability split of a task goal (TaskSplitter): pieces + mounts."""
        from services.task_splitter import TaskSplitter

        goal = str(payload.get("goal", "") or "").strip()
        if not goal:
            return "（規劃）請告訴我要拆解什麼任務。"
        plan = TaskSplitter().split(goal)
        if not plan.pieces:
            return "（規劃）任務為空，無法拆解。"
        lines = [f"（規劃）{goal} → {len(plan.pieces)} 步："]
        for piece in plan.pieces:
            lines.append(
                f"- {piece.piece_id} [{piece.kind}/{piece.capability}] " f"{piece.prompt[:60]}"
            )
        if plan.mounts_needed:
            lines.append(f"需掛載：{','.join(plan.mounts_needed)}")
        return "\n".join(lines)

    def _create(self, payload: Dict[str, Any]) -> str:
        title = payload.get("title", "").strip()
        if not title:
            return t("task_ops.specify_title")
        tasks = _load_tasks()
        task_id = max((tk.get("id", 0) for tk in tasks), default=0) + 1
        tasks.append(
            {
                "id": task_id,
                "title": title,
                "status": "pending",
                "created_at": time.time(),
            }
        )
        _save_tasks(tasks)
        return t("task_ops.task_created", id=task_id, title=title)

    def _list(self) -> str:
        tasks = _load_tasks()
        pending = [tk for tk in tasks if tk.get("status") == "pending"]
        done = [tk for tk in tasks if tk.get("status") == "completed"]
        if not tasks:
            return t("task_ops.no_tasks")
        lines = [t("task_ops.task_list")]
        if pending:
            lines.append("  " + t("task_ops.pending"))
            for tk in pending[:20]:
                lines.append(f"    #{tk['id']} {tk['title']}")
        if done:
            lines.append("  " + t("task_ops.completed"))
            for tk in done[-5:]:
                lines.append(f"    #{tk['id']} {tk['title']} ✓")
        return "\n".join(lines)

    def _complete(self, payload: Dict[str, Any]) -> str:
        tasks = _load_tasks()
        task_id = payload.get("id")
        title = payload.get("title", "")
        for task in tasks:
            if task_id and task.get("id") == task_id:
                task["status"] = "completed"
                _save_tasks(tasks)
                return t("task_ops.task_completed", id=task_id, title=task["title"])
            if title and task.get("title") == title and task.get("status") == "pending":
                task["status"] = "completed"
                _save_tasks(tasks)
                return t("task_ops.task_completed", id=task["id"], title=title)
        return t("task_ops.task_not_found")

    def _delete(self, payload: Dict[str, Any]) -> str:
        tasks = _load_tasks()
        task_id = payload.get("id")
        title = payload.get("title", "")
        original_len = len(tasks)
        tasks = [
            tk
            for tk in tasks
            if not (task_id and tk.get("id") == task_id)
            and not (title and tk.get("title") == title)
        ]
        if len(tasks) == original_len:
            return t("task_ops.task_not_found")
        _save_tasks(tasks)
        return t("task_ops.task_deleted")

    def _update(self, payload: Dict[str, Any]) -> str:
        tasks = _load_tasks()
        task_id = payload.get("id")
        new_title = payload.get("title", "")
        # 無編號時拒絕：曾把首個待辦任意改名為輸入全文（如「更新任務」），
        # 屬破壞性誤操作，必須指名編號（complete/delete 無 id 只會查無，不寫入）。
        if not task_id:
            return t("task_ops.specify_id")
        for task in tasks:
            if task.get("id") == task_id:
                old_title = task["title"]
                task["title"] = new_title
                _save_tasks(tasks)
                return t("task_ops.task_updated", id=task_id, old=old_title, new=new_title)
        return t("task_ops.task_not_found")


__all__ = ["TaskManagerHandler"]
