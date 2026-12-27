"""Task bus: agents assign work to each other through shared memory."""

from __future__ import annotations

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.models import Task

log = get_logger("aico.bus")

KNOWN_AGENTS = {
    "manager",
    "research",
    "researcher",
    "business",
    "strategist",
    "content",
    "scriptwriter",
    "visual_director",
    "video_producer",
    "editor",
    "marketing",
    "sales",
    "publisher",
    "client_manager",
    "analytics",
    "automation",
    "finance",
    "quality",
    "quality_controller",
    "human",
    "scheduler",
    "telegram",
}


class TaskBus:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def submit_goal(self, goal: str, created_by: str = "human") -> Task:
        task = self.memory.create_task(
            title=goal[:120],
            description=goal,
            created_by=created_by,
            assignee="manager",
            status="assigned",
        )
        self.memory.add_message(
            from_agent=created_by,
            to_agent="manager",
            task_id=task.id,
            kind="goal",
            body=goal,
        )
        log.info("goal submitted", extra={"task_id": task.id, "event": "goal"})
        return task

    def assign(
        self,
        *,
        from_agent: str,
        to_agent: str,
        title: str,
        description: str,
        parent_id: int | None,
    ) -> Task:
        if to_agent not in KNOWN_AGENTS:
            raise ValueError(f"Unknown agent: {to_agent}")
        task = self.memory.create_task(
            title=title,
            description=description,
            created_by=from_agent,
            assignee=to_agent,
            parent_id=parent_id,
            status="assigned",
        )
        self.memory.add_message(
            from_agent=from_agent,
            to_agent=to_agent,
            task_id=task.id,
            kind="assign",
            body=description,
        )
        log.info(
            "assigned task",
            extra={"agent": from_agent, "task_id": task.id, "event": "assign"},
        )
        return task

    def start(self, task_id: int, agent: str) -> Task:
        task = self.memory.update_task(task_id, status="running")
        self.memory.add_message(
            from_agent=agent,
            to_agent=agent,
            task_id=task_id,
            kind="start",
            body=f"{agent} started task {task_id}",
        )
        return task

    def complete(self, task_id: int, agent: str, result: str, notify: str | None = None) -> Task:
        task = self.memory.update_task(task_id, status="done", result=result, error=None)
        target = notify or task.created_by
        self.memory.add_message(
            from_agent=agent,
            to_agent=target,
            task_id=task_id,
            kind="result",
            body=result,
        )
        log.info("task complete", extra={"agent": agent, "task_id": task_id, "event": "result"})
        return task

    def fail(self, task_id: int, agent: str, error: str, retry: bool = False) -> Task:
        current = self.memory.get_task(task_id)
        retries = 0 if current is None else current.retries + 1
        status = "assigned" if retry else "failed"
        task = self.memory.update_task(task_id, status=status, error=error, retries=retries)
        self.memory.add_message(
            from_agent=agent,
            to_agent=task.created_by,
            task_id=task_id,
            kind="error",
            body=error,
        )
        log.error("task failed", extra={"agent": agent, "task_id": task_id, "event": "error"})
        return task
