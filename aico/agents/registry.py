"""Agent registry. New bots plug in by adding a role here."""

from __future__ import annotations

from pathlib import Path

from aico.agents.automation import AutomationAgent
from aico.agents.base import Agent
from aico.agents.business import BusinessAgent
from aico.agents.content import ContentAgent
from aico.agents.finance import FinanceAgent
from aico.agents.manager import ManagerAgent
from aico.agents.marketing import MarketingAgent
from aico.agents.quality import QualityAgent
from aico.agents.research import ResearchAgent
from aico.agents.sales import SalesAgent
from aico.bus import TaskBus
from aico.llm.base import LLMClient
from aico.memory import MemoryStore
from aico.tools.research import ResearchTools

IMPLEMENTED = (
    "manager",
    "research",
    "business",
    "content",
    "marketing",
    "sales",
    "automation",
    "finance",
    "quality",
)

PLANNED = IMPLEMENTED

AGENT_REGISTRY = {
    "manager": ManagerAgent,
    "research": ResearchAgent,
    "business": BusinessAgent,
    "content": ContentAgent,
    "marketing": MarketingAgent,
    "sales": SalesAgent,
    "automation": AutomationAgent,
    "finance": FinanceAgent,
    "quality": QualityAgent,
}


def implemented_roles() -> tuple[str, ...]:
    return IMPLEMENTED


def build_agent(
    role: str,
    memory: MemoryStore,
    bus: TaskBus,
    llm: LLMClient,
    tools: ResearchTools,
    *,
    output_dir: Path | None = None,
    tts_enabled: bool = False,
) -> Agent:
    if role == "manager":
        return ManagerAgent(memory, bus, llm)
    if role == "research":
        return ResearchAgent(memory, bus, llm, tools)
    if role == "business":
        return BusinessAgent(memory, bus, llm)
    if role == "content":
        return ContentAgent(
            memory,
            bus,
            llm,
            output_dir=output_dir or Path("data/content"),
            tts_enabled=tts_enabled,
        )
    if role == "marketing":
        return MarketingAgent(memory, bus, llm)
    if role == "sales":
        return SalesAgent(memory, bus, llm, tools)
    if role == "automation":
        return AutomationAgent(memory, bus, llm)
    if role == "finance":
        return FinanceAgent(memory, bus, llm)
    if role == "quality":
        return QualityAgent(memory, bus, llm)
    raise KeyError(f"Unknown agent '{role}'.")
