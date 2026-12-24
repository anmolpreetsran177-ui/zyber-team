"""Sales Bot: public prospect research and outreach drafts. Never sends messages."""

from __future__ import annotations

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Source, Task
from aico.tools.research import ResearchTools

DRAFT_BANNER = "DRAFT — NOT SENT. The owner must review and send any message personally."


class SalesAgent(Agent):
    role = "sales"
    instructions = (
        "You are the Sales Bot. Find public prospect types from the provided sources and draft outreach. "
        "Never send messages. Never invent private contact details. Label every message as a draft."
    )

    def __init__(self, memory, bus, llm, tools: ResearchTools) -> None:
        super().__init__(memory, bus, llm)
        self.tools = tools

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        context = sibling_results(self.memory, task)
        query = f"public businesses OR communities related to {goal}"
        sources = self.tools.gather(query)[:6]
        summary = self.ask(_prompt(goal, context, sources))
        if "DRAFT" not in summary.upper():
            summary = DRAFT_BANNER + "\n\n" + summary
        if "NOT SENT" not in summary.upper():
            summary = DRAFT_BANNER + "\n\n" + summary
        self.memory.kv_set(
            f"sales:{task.id}:sources",
            [{"title": s.title, "url": s.url} for s in sources],
        )
        self.memory.kv_set("latest_sales_drafts", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary, data={"sent": False, "sources": [s.url for s in sources]})


def _prompt(goal: str, context: str, sources: list[Source]) -> str:
    lines = [
        "TASK: SALES_DRAFTS",
        f"GOAL: {goal}",
        DRAFT_BANNER,
        "CONTEXT:",
        context or "No earlier bot output was available.",
        "SOURCES:",
    ]
    for i, source in enumerate(sources, start=1):
        lines.append(f"[{i}] {source.title} | {source.url} | {source.snippet}")
    lines.append(
        "List prospect types from these public sources. Write 2 outreach drafts. "
        "Do not include private emails or phone numbers. End with: DRAFT — NOT SENT."
    )
    return "\n".join(lines)
