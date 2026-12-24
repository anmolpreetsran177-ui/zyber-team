from aico.agents.quality import review_output
from aico.orchestrator import Company
from aico.routing import route_goal


def _assign(company: Company, role: str, goal: str):
    parent = company.bus.submit_goal(goal)
    task = company.bus.assign(
        from_agent="manager",
        to_agent=role,
        title=role,
        description=goal,
        parent_id=parent.id,
    )
    return parent, task


def test_route_goal_picks_pipeline() -> None:
    roles = route_goal("Find niches, propose a business strategy, and draft a Shorts script")
    assert roles[:3] == ["research", "business", "content"]
    assert roles[-1] == "quality"


def test_business_bot(company: Company) -> None:
    _parent, task = _assign(company, "business", "Propose a business strategy for a niche newsletter")
    result = company.workers["business"].handle(task)
    assert "Business strategy" in result.summary
    assert "guaranteed" in result.summary.lower()
    stored = company.memory.get_task(task.id)
    assert stored is not None and stored.status == "done"


def test_content_bot_writes_draft(company: Company) -> None:
    _parent, task = _assign(company, "content", "Draft a Shorts script and thumbnail concept")
    result = company.workers["content"].handle(task)
    assert "Shorts script" in result.summary
    assert "draft" in result.summary.lower()
    assert (company.settings.content_dir / f"task-{task.id}.md").is_file()
    assert "Voiceover skipped" in result.summary


def test_marketing_bot(company: Company) -> None:
    _parent, task = _assign(company, "marketing", "Plan a marketing campaign and posting calendar")
    result = company.workers["marketing"].handle(task)
    assert "Day 1" in result.summary
    assert "Day 7" in result.summary


def test_sales_bot_drafts_only(company: Company) -> None:
    _parent, task = _assign(company, "sales", "Find potential customers and draft outreach")
    result = company.workers["sales"].handle(task)
    assert result.data["sent"] is False
    assert "NOT SENT" in result.summary.upper()
    assert "DRAFT" in result.summary.upper()


def test_automation_bot_creates_schedule(company: Company) -> None:
    _parent, task = _assign(company, "automation", "Schedule a recurring weekly research workflow")
    result = company.workers["automation"].handle(task)
    names = [row["name"] for row in company.memory.list_schedules()]
    assert any(name.startswith("auto-") for name in names)
    assert "every week" in result.summary


def test_finance_bot_and_ledger(company: Company) -> None:
    company.memory.add_ledger_entry(kind="income", amount=1500, category="freelance", note="logo", occurred_on="2026-12-02")
    company.memory.add_ledger_entry(kind="expense", amount=200, category="software", note="domain", occurred_on="2026-12-03")
    summary = company.memory.monthly_summary("2026-12")
    assert summary["income"] == 1500
    assert summary["expense"] == 200
    assert summary["net"] == 1300
    _parent, task = _assign(company, "finance", "Summarize finance for 2026-12")
    result = company.workers["finance"].handle(task)
    assert "1300" in result.summary


def test_quality_rubric_flags_banned_claim() -> None:
    verdict = review_output(
        "goal",
        "[research #2]\nCitations:\n[1] Example — https://example.com\nThis offers guaranteed income.",
    )
    assert verdict["verdict"] == "fail"
    assert verdict["retry_assignee"] == "research"


def test_quality_runs_in_pipeline(company: Company) -> None:
    report = company.run_goal("Research current market trends")
    quality = next(item for item in report.children if item.assignee == "quality")
    assert quality.status == "done"
    assert quality.result and "Quality verdict: pass" in quality.result


def test_quality_sends_work_back_for_retry(company: Company, monkeypatch) -> None:
    research = company.workers["research"]
    original = research.handle
    calls = {"n": 0}

    def wrapped(task):
        calls["n"] += 1
        result = original(task)
        if calls["n"] == 1:
            bad = (result.summary or "") + "\nThis plan offers guaranteed income."
            company.memory.update_task(task.id, result=bad)
            result.summary = bad
        return result

    monkeypatch.setattr(research, "handle", wrapped)
    report = company.run_goal("Research a content niche")
    assert calls["n"] >= 2
    quality = next(item for item in report.children if item.assignee == "quality")
    assert quality.result and "Quality verdict: pass" in quality.result
    messages = company.memory.list_messages(limit=200)
    assert any(message.kind == "retry" for message in messages)


def test_multi_bot_pipeline(company: Company) -> None:
    report = company.run_goal(
        "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"
    )
    roles = [child.assignee for child in report.children]
    assert roles == ["research", "business", "content", "quality"]
    assert all(child.status == "done" for child in report.children)
    assert "Quality verdict: pass" in (report.children[-1].result or "")
    assert "Manager review" in report.summary
