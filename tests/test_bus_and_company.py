from aico.orchestrator import Company
from aico.security import ValidationError, validate_goal


def test_manager_assigns_research_and_reviews(company: Company) -> None:
    report = company.run_goal("Find 3 trending faceless YouTube niches")
    assert report.goal_task.status == "done"
    assert report.children
    child = next(item for item in report.children if item.assignee == "research")
    assert child.status == "done"
    assert child.result
    assert "Citations:" in child.result or "citations" in child.result.lower()
    assert any(item.assignee == "quality" and item.status == "done" for item in report.children)

    messages = company.memory.list_messages(limit=100)
    kinds = [(m.from_agent, m.to_agent, m.kind) for m in messages]
    assert ("human", "manager", "goal") in kinds
    assert ("manager", "research", "assign") in kinds
    assert ("research", "manager", "result") in kinds
    assert ("manager", "human", "result") in kinds
    assert "Manager review" in report.summary
    assert company.memory.kv_get("latest_summary")


def test_empty_goal_rejected() -> None:
    try:
        validate_goal("   ")
        assert False, "expected ValidationError"
    except ValidationError:
        pass


def test_research_report_is_stored_in_memory(company: Company) -> None:
    report = company.run_goal("Research Wikipedia")
    research = next(item for item in report.children if item.assignee == "research")
    sources = company.memory.kv_get(f"research:{research.id}:sources")
    assert sources
    assert "wikipedia.org" in sources or "offline" in sources or "YouTube" in sources
