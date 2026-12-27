"""Tests for Phase 3: 13-role Zyber commercial agency workforce and approval gates."""

from __future__ import annotations

from pathlib import Path

import pytest

from aico.agents.registry import AGENCY_13_ROLES, agency_roles, build_agent
from aico.approvals import (
    ApprovalRequiredError,
    list_approvals,
    request_approval,
    require_approved,
    resolve_approval,
)
from aico.bus import TaskBus
from aico.llm.mock import MockLLM
from aico.memory import MemoryStore
from aico.routing import route_goal
from aico.tools.research import ResearchTools


def test_all_13_agency_roles_instantiate_and_handle(tmp_path: Path):
    mem = MemoryStore(tmp_path / "agency.db")
    bus = TaskBus(mem)
    llm = MockLLM()
    tools = ResearchTools(live=False)

    assert len(agency_roles()) == 13
    assert set(agency_roles()) == set(AGENCY_13_ROLES)

    for role in AGENCY_13_ROLES:
        agent = build_agent(role, mem, bus, llm, tools, output_dir=tmp_path / "out")
        assert agent.role == role
        task = mem.create_task(
            title=f"Test {role}",
            description="Produce a 40s historical documentary Short about the 1872 Mary Celeste with views=1250 ctr=6.4%",
            created_by="test",
            assignee=role,
        )
        res = agent.handle(task)
        if role == "quality":
            assert "Quality verdict" in res.summary
        else:
            assert res.ok is True
        assert res.summary.strip()

    # Publisher and Client Manager MUST have created pending approval gates (never auto-acted)
    pending = list_approvals(mem, status="pending")
    cats = {a.category for a in pending}
    assert "publishing" in cats
    assert "external_communication" in cats
    mem.close()


def test_approval_gates_block_until_explicit_owner_approval(tmp_path: Path):
    mem = MemoryStore(tmp_path / "gates.db")
    req = request_approval(
        mem,
        category="money",
        action_type="send_invoice",
        summary="Send $49 invoice to Demo Brand",
        requested_by="finance",
        payload={"amount_usd": 49},
    )
    assert req.status == "pending"

    with pytest.raises(ApprovalRequiredError):
        require_approved(mem, req.id)

    approved = resolve_approval(mem, req.id, decision="approved", decided_by="Anmolpreet")
    assert approved.status == "approved"
    assert require_approved(mem, req.id).id == req.id

    req2 = request_approval(
        mem,
        category="publishing",
        action_type="upload_youtube",
        summary="Upload Short to YouTube",
        requested_by="publisher",
    )
    resolve_approval(mem, req2.id, decision="rejected", decided_by="Anmolpreet")
    with pytest.raises(ApprovalRequiredError):
        require_approved(mem, req2.id)
    mem.close()


def test_analytics_agent_never_fabricates_when_no_metrics_supplied(tmp_path: Path):
    mem = MemoryStore(tmp_path / "analytics.db")
    bus = TaskBus(mem)
    agent = build_agent("analytics", mem, bus, MockLLM(), ResearchTools(live=False))
    task = mem.create_task(
        title="Analyze campaign",
        description="Analyze our YouTube channel performance for this month",
        created_by="test",
        assignee="analytics",
    )
    res = agent.handle(task)
    assert res.ok is True
    assert res.data.get("metrics_provided") is False
    assert "never fabricates" in res.summary.lower()
    mem.close()


def test_agency_routing_picks_specialized_roles():
    roles = route_goal("Create a content strategy, documentary script, visual plan, and publish package for a client brief with analytics")
    for expected in ("research", "strategist", "scriptwriter", "visual_director", "publisher", "client_manager", "analytics", "quality"):
        assert expected in roles
