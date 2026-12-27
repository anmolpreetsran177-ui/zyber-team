"""Agent registry. Complete 13-role Zyber commercial agency workforce + backwards-compatible roles."""

from __future__ import annotations

from pathlib import Path

from aico.agents.agency_roles import (
    AnalyticsAgent,
    ClientManagerAgent,
    EditorAgent,
    PublisherAgent,
    ScriptwriterAgent,
    StrategistAgent,
    VideoProducerAgent,
    VisualDirectorAgent,
)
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

# Canonical 13 commercial AI agency roles
AGENCY_13_ROLES = (
    "manager",
    "research",
    "strategist",
    "scriptwriter",
    "visual_director",
    "video_producer",
    "editor",
    "quality",
    "publisher",
    "marketing",
    "client_manager",
    "analytics",
    "finance",
)

# All implemented roles (13 agency roles + backwards-compatible legacy roles)
IMPLEMENTED = (
    "manager",
    "research",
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
)

PLANNED = IMPLEMENTED

ROLE_ALIASES = {
    "researcher": "research",
    "quality_controller": "quality",
}

AGENT_REGISTRY = {
    "manager": ManagerAgent,
    "research": ResearchAgent,
    "business": BusinessAgent,
    "strategist": StrategistAgent,
    "content": ContentAgent,
    "scriptwriter": ScriptwriterAgent,
    "visual_director": VisualDirectorAgent,
    "video_producer": VideoProducerAgent,
    "editor": EditorAgent,
    "marketing": MarketingAgent,
    "sales": SalesAgent,
    "publisher": PublisherAgent,
    "client_manager": ClientManagerAgent,
    "analytics": AnalyticsAgent,
    "automation": AutomationAgent,
    "finance": FinanceAgent,
    "quality": QualityAgent,
}


def implemented_roles() -> tuple[str, ...]:
    return IMPLEMENTED


def agency_roles() -> tuple[str, ...]:
    return AGENCY_13_ROLES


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
    canonical = ROLE_ALIASES.get(role, role)
    if canonical == "manager":
        return ManagerAgent(memory, bus, llm)
    if canonical == "research":
        return ResearchAgent(memory, bus, llm, tools)
    if canonical == "business":
        return BusinessAgent(memory, bus, llm)
    if canonical == "strategist":
        return StrategistAgent(memory, bus, llm)
    if canonical == "content":
        return ContentAgent(
            memory,
            bus,
            llm,
            output_dir=output_dir or Path("data/content"),
            tts_enabled=tts_enabled,
        )
    if canonical == "scriptwriter":
        return ScriptwriterAgent(memory, bus, llm)
    if canonical == "visual_director":
        return VisualDirectorAgent(memory, bus, llm)
    if canonical == "video_producer":
        return VideoProducerAgent(memory, bus, llm, output_dir=output_dir)
    if canonical == "editor":
        return EditorAgent(memory, bus, llm)
    if canonical == "marketing":
        return MarketingAgent(memory, bus, llm)
    if canonical == "sales":
        return SalesAgent(memory, bus, llm, tools)
    if canonical == "publisher":
        return PublisherAgent(memory, bus, llm)
    if canonical == "client_manager":
        return ClientManagerAgent(memory, bus, llm)
    if canonical == "analytics":
        return AnalyticsAgent(memory, bus, llm)
    if canonical == "automation":
        return AutomationAgent(memory, bus, llm)
    if canonical == "finance":
        return FinanceAgent(memory, bus, llm)
    if canonical == "quality":
        return QualityAgent(memory, bus, llm)
    raise KeyError(f"Unknown agent '{role}'.")
