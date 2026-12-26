"""Research Bot: free web tools plus an LLM summary with citations."""

from __future__ import annotations

import json

from aico.agents.base import Agent
from aico.prospecting import gather_prospects, is_prospect_goal, prospects_block, requested_count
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
        if is_prospect_goal(query):
            return self._prospects(task, query)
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

    def _prospects(self, task: Task, goal: str) -> AgentResult:
        goal_id = task.parent_id or task.id
        broaden = (task.retries or 0) > 0 or "quality requested a retry" in (task.error or "")
        prospects = gather_prospects(goal, self.memory, goal_id, timeout=self.tools.timeout, broaden=broaden)
        want = requested_count(goal)
        block = prospects_block(prospects)
        if prospects:
            summary = self.ask(
                "TASK: PROSPECT_LIST\n"
                f"GOAL: {goal}\n"
                f"REAL PROSPECTS FOUND BY PUBLIC SEARCH ({len(prospects)} of {want} requested):\n{block}\n"
                "For each prospect, write one short line: number. name — url — why short-form video editing "
                "(Shorts/Reels) could help them, based only on the details given. Do not add, rename, or invent "
                "any prospect, URL, or contact detail. If fewer than requested were found, say so."
            )
            # Always append the verified list so names and URLs are exactly as found.
            summary = summary.strip() + "\n\nVerified prospects (from public search results):\n" + block
        else:
            summary = (
                "No real named prospects were found by public search for this goal. "
                "No names or URLs are reported, because inventing them is not allowed."
            )
        self.memory.kv_set(f"prospects:{goal_id}", json.dumps([p.to_dict() for p in prospects]))
        self.memory.kv_set(
            f"research:{task.id}:sources",
            [{"title": p.name, "url": p.url, "origin": p.kind} for p in prospects],
        )
        self.memory.kv_set("latest_research", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=bool(prospects), summary=summary, data={"prospects": [p.url for p in prospects]})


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
