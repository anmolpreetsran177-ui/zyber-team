"""Automation Bot: turn a request into a scheduled recurring goal."""

from __future__ import annotations

import re

from aico.agents.base import Agent
from aico.agents.context import parent_goal
from aico.models import AgentResult, Task
from aico.scheduler import add_schedule


class AutomationAgent(Agent):
    role = "automation"
    instructions = (
        "You are the Automation Bot. Convert a request into a recurring schedule. "
        "Do not run paid services. Describe the schedule clearly."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        interval, label = _interval(goal)
        name = _schedule_name(goal)
        add_schedule(self.memory, name, goal, interval)
        summary = self.ask(
            "TASK: AUTOMATION_PLAN\n"
            f"GOAL: {goal}\n"
            f"SCHEDULE_NAME: {name}\n"
            f"INTERVAL_SECONDS: {interval}\n"
            f"CADENCE: {label}\n"
            "Confirm the recurring goal that was saved. The scheduler will run it later."
        )
        if name not in summary:
            summary += f"\nSaved schedule '{name}' to run {label}."
        self.memory.kv_set("latest_automation", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary, data={"schedule": name, "interval_seconds": interval})


def _interval(goal: str) -> tuple[int, str]:
    text = goal.lower()
    if "hour" in text:
        return 3600, "every hour"
    if "week" in text:
        return 7 * 24 * 3600, "every week"
    return 24 * 3600, "every day"


def _schedule_name(goal: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", goal.lower()).strip("-")
    slug = slug[:40] or "recurring-goal"
    return f"auto-{slug}"
