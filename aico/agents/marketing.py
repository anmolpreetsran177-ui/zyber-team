"""Marketing Bot: campaign plans and posting calendars."""

from __future__ import annotations

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Task


class MarketingAgent(Agent):
    role = "marketing"
    instructions = (
        "You are the Marketing Bot. Plan campaigns and posting calendars. "
        "Do not publish posts. Do not promise reach or revenue."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        context = sibling_results(self.memory, task)
        summary = self.ask(
            "TASK: MARKETING_PLAN\n"
            f"GOAL: {goal}\n"
            "CONTEXT:\n"
            f"{context or 'No earlier bot output was available.'}\n"
            "Return a 7-day posting calendar, channels, offer angle, and checks. "
            "The owner posts manually."
        )
        self.memory.kv_set("latest_marketing", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary)
