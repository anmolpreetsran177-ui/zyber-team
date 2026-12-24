"""Research Bot: free web tools plus an LLM summary with citations."""

from __future__ import annotations

from aico.agents.base import Agent
from aico.agents.context import parent_goal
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
        goal = parent_goal(self.memory, task)
        # Search with the user goal: the Manager paraphrase can drift (e.g. "high-CPM topics").
        query = goal.strip() or task.description
        sources = self.tools.enrich(self.tools.gather(query), query=query)
        note_fn = getattr(self.tools, "grounded_note", None)
        grounded = note_fn(query) if callable(note_fn) else ""
        prompt = _prompt(query, sources, grounded)
        summary = self.ask(prompt)
        citable = [s for s in sources if s.url]
        if "Citations:" not in summary and citable:
            summary += "\n\nCitations:\n" + "\n".join(
                f"[{i}] {src.title} — {src.url}" for i, src in enumerate(citable, start=1)
            )
        origins = sorted({s.origin for s in sources})
        summary += "\n\nSearch sources used: " + ", ".join(origins)
        self.memory.kv_set(
            f"research:{task.id}:sources",
            [{"title": s.title, "url": s.url, "origin": s.origin} for s in sources],
        )
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(
            ok=True,
            summary=summary,
            data={"sources": [s.url for s in citable], "origins": origins},
        )


def _prompt(goal: str, sources: list[Source], grounded: str = "") -> str:
    lines = ["TASK: RESEARCH_SUMMARY", f"GOAL: {goal}"]
    if grounded:
        lines.append("GOOGLE_SEARCH_GROUNDED_NOTES (from Gemini search grounding):")
        lines.append(grounded[:3000])
    lines.append("SOURCES:")
    n = 0
    for source in sources:
        snippet = " ".join((source.snippet or source.title).split())
        if not source.url:
            lines.append(f"(note) {snippet}")
            continue
        n += 1
        lines.append(f"[{n}] {source.title} | {source.url} | {snippet[:3200]}")
    lines.append(
        "Write a concise research brief that answers the GOAL directly. "
        "If the goal asks for items (for example 3 niches or ideas), name that many concrete items, "
        "each with a one-sentence reason taken from the sources and a citation [n]. "
        "Only use facts found in the sources. "
        "End with a Citations section listing [n] title — url."
    )
    return "\n".join(lines)
