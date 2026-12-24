"""Research Bot: free web tools plus an LLM summary with citations."""

from __future__ import annotations

from aico.agents.base import Agent
from aico.models import AgentResult, Source, Task
from aico.tools.research import ResearchTools


class ResearchAgent(Agent):
    role = "research"
    instructions = (
        "You are the Research Bot. Summarize only from the provided sources. "
        "Cite sources as [n]. If evidence is thin, say so. Do not invent URLs."
    )

    def __init__(self, memory, bus, llm, tools: ResearchTools) -> None:
        super().__init__(memory, bus, llm)
        self.tools = tools

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        sources = self.tools.enrich(self.tools.gather(task.description))
        prompt = _prompt(task.description, sources)
        summary = self.ask(prompt)
        if "Citations:" not in summary and sources:
            summary += "\n\nCitations:\n" + "\n".join(
                f"[{i}] {src.title} — {src.url}" for i, src in enumerate(sources, start=1)
            )
        self.memory.kv_set(
            f"research:{task.id}:sources",
            [{"title": s.title, "url": s.url, "origin": s.origin} for s in sources],
        )
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(
            ok=True,
            summary=summary,
            data={"sources": [s.url for s in sources]},
        )


def _prompt(goal: str, sources: list[Source]) -> str:
    lines = ["TASK: RESEARCH_SUMMARY", f"GOAL: {goal}", "SOURCES:"]
    for i, source in enumerate(sources, start=1):
        snippet = " ".join((source.snippet or source.title).split())
        lines.append(f"[{i}] {source.title} | {source.url} | {snippet}")
    lines.append(
        "Write a concise research brief. Include 3 concrete findings when the sources support them. "
        "End with a Citations section listing [n] title — url."
    )
    return "\n".join(lines)
