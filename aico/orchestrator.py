"""Run a goal through the Manager-selected bot pipeline, then Quality."""

from __future__ import annotations

from dataclasses import dataclass

from aico.agents.manager import ManagerAgent
from aico.agents.quality import parse_quality_result
from aico.agents.registry import IMPLEMENTED, build_agent
from aico.bus import TaskBus
from aico.config import Settings, load_settings
from aico.llm.factory import build_llm
from aico.logutil import get_logger, setup_logging
from aico.memory import MemoryStore
from aico.models import Message, Task
from aico.prospecting import build_final_report, is_prospect_goal
from aico.retry import RetryError
from aico.security import validate_goal
from aico.tools.research import ResearchTools

log = get_logger("aico.orchestrator")


@dataclass
class RunReport:
    goal_task: Task
    summary: str
    messages: list[Message]
    children: list[Task]


class Company:
    def __init__(self, settings: Settings | None = None, memory: MemoryStore | None = None) -> None:
        self.settings = settings or load_settings()
        setup_logging(self.settings.log_level)
        self.memory = memory or MemoryStore(self.settings.db_path)
        self.bus = TaskBus(self.memory)
        self.llm = build_llm(self.settings)
        self.tools = ResearchTools(
            live=self.settings.live_search,
            timeout=self.settings.http_timeout,
            gemini_model=self.settings.llm_model if self.settings.llm_provider == "gemini" else None,
        )
        self.workers = {
            role: build_agent(
                role,
                self.memory,
                self.bus,
                self.llm,
                self.tools,
                output_dir=self.settings.content_dir,
                tts_enabled=self.settings.tts_enabled,
            )
            for role in IMPLEMENTED
        }
        self.manager = self.workers["manager"]
        self.research = self.workers["research"]

    def run_goal(self, goal: str, created_by: str = "human") -> RunReport:
        cleaned = validate_goal(goal, self.settings.max_goal_chars)
        parent = self.bus.submit_goal(cleaned, created_by=created_by)
        assert isinstance(self.manager, ManagerAgent)
        self.manager.handle(parent)
        self._run_specialists(parent)
        retries = self._run_quality_gate(parent)
        review = self.manager.review(parent)
        summary = review.summary
        if is_prospect_goal(cleaned):
            children = self.memory.child_tasks(parent.id)
            summary = build_final_report(self.memory, parent, children, retries=retries)
            self.memory.kv_set(f"report:{parent.id}", summary)
            self.memory.kv_set("latest_report", summary)
            self.memory.add_message(
                from_agent="manager", to_agent="human", task_id=parent.id, kind="report", body=summary
            )
        refreshed = self.memory.get_task(parent.id) or parent
        return RunReport(
            goal_task=refreshed,
            summary=summary,
            messages=self.memory.list_messages(limit=300, task_id=None),
            children=self.memory.child_tasks(parent.id),
        )

    def _run_specialists(self, parent: Task) -> None:
        for child in self.memory.child_tasks(parent.id):
            if child.assignee == "quality":
                continue
            self._run_child(child)

    def _run_quality_gate(self, parent: Task, max_rounds: int = 2) -> int:
        quality_tasks = [child for child in self.memory.child_tasks(parent.id) if child.assignee == "quality"]
        if not quality_tasks:
            return
        quality_task = quality_tasks[-1]
        self._run_child(quality_task)
        rounds = 0
        while rounds < max_rounds:
            quality_task = self.memory.get_task(quality_task.id) or quality_task
            verdict = parse_quality_result(quality_task.result or "")
            if verdict["verdict"] == "pass":
                break
            retry_role = verdict.get("retry_assignee")
            if not retry_role or retry_role == "quality":
                break
            children = self.memory.child_tasks(parent.id)
            target = next((child for child in children if child.assignee == retry_role), None)
            if target is None:
                break
            rounds += 1
            self.memory.add_message(
                from_agent="quality",
                to_agent=retry_role,
                task_id=target.id,
                kind="retry",
                body=f"Quality sent task {target.id} back to {retry_role} (retry round {rounds}).",
            )
            # Re-run the failed bot and every specialist that depends on its output.
            order = [c for c in children if c.assignee != "quality"]
            start = next(i for i, c in enumerate(order) if c.id == target.id)
            for child in order[start:]:
                self.memory.update_task(child.id, status="assigned", error="quality requested a retry")
                self._run_child(child)
            self.memory.update_task(quality_task.id, status="assigned")
            self._run_child(quality_task)
        return rounds

    def _run_child(self, child: Task) -> None:
        attempts = max(1, self.settings.max_retries)
        last_error = ""
        worker = self.workers.get(child.assignee or "")
        for attempt in range(1, attempts + 1):
            try:
                if worker is None:
                    raise RuntimeError(f"No worker for assignee {child.assignee}")
                worker.handle(child)
                return
            except (RetryError, Exception) as exc:  # noqa: BLE001
                last_error = str(exc)
                retry = attempt < attempts
                self.bus.fail(child.id, child.assignee or "manager", last_error, retry=retry)
                log.warning("child task %s failed attempt %s: %s", child.id, attempt, exc)
                refreshed = self.memory.get_task(child.id)
                if refreshed is not None:
                    child = refreshed
        self.memory.add_message(
            from_agent="manager",
            to_agent="human",
            task_id=child.id,
            kind="error",
            body=f"{child.assignee} failed after retries: {last_error}",
        )
