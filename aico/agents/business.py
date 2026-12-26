"""Business Bot: ideas and strategy from research output."""

from __future__ import annotations

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Task


class BusinessAgent(Agent):
    role = "business"
    instructions = (
        "You are the Business Bot. Propose practical business ideas and a simple strategy "
        "from the research brief. Do not promise income. Cite the research when you rely on it."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        context = sibling_results(self.memory, task)
        summary = self.ask(
            "TASK: BUSINESS_STRATEGY\n"
            f"GOAL: {goal}\n"
            "CONTEXT:\n"
            f"{context or 'No earlier bot output was available.'}\n"
            "If the context lists named prospects (businesses, creators, podcasts), evaluate those "
            "specific prospects: for each, their likely short-form video need and how an editing service "
            "could help, in one line each, then a short overall summary and a suggested offer. "
            "Otherwise return: 3 ideas, a recommended offer, audience, first 7-day steps, and risks. "
            "Do not invent prospect names. Do not claim guaranteed revenue."
        )
        self.memory.kv_set("latest_business", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary)
