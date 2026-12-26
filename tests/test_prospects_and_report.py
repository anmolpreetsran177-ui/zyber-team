import json

from aico.agents.quality import review_output
from aico.prospecting import (
    build_final_report,
    is_prospect_goal,
    prospect_queries,
    requested_count,
    select_prospects,
)
from aico.routing import route_goal
from aico.telegram_bot import split_message
from aico.tools.prospects import Prospect, audience_size

GOAL = "First test task: Research 10 small businesses or content creators who could benefit from short-form video editing (YouTube Shorts, Instagram Reels).\n\nAsk the Research bot to identify potential customers, the Business bot to evaluate their needs, the Content bot to create one sample video concept, and the Sales bot to prepare 3 personalized outreach message drafts.\n\nRequirements: Use free tools only. Do not contact anyone. Do not spend money. Save findings in shared memory. Give me a short final report showing what each bot completed."


def _p(name, subs, query="bakery", desc="small bakery"):
    return Prospect(name=name, url=f"https://www.youtube.com/@{name.replace(' ', '')}", kind="youtube-channel",
                    audience=f"{subs} subscribers", description=desc, query=query)


def test_prospect_goal_detection_and_count():
    assert is_prospect_goal(GOAL)
    assert requested_count(GOAL) == 10
    assert not is_prospect_goal("Find 3 trending faceless YouTube niches")
    assert len(prospect_queries(GOAL)) >= 3


def test_do_not_spend_money_does_not_route_to_finance():
    assert "finance" not in route_goal(GOAL)
    assert "finance" in route_goal("Show my finance ledger and expenses")


def test_audience_parsing_and_selection_prefers_small_active_channels():
    assert audience_size("1.35K subscribers, handle @x") == 1350
    assert audience_size("2.19M subscribers") == 2_190_000
    chosen = select_prospects(
        [_p("Huge Bakery", "2.19M"), _p("Tiny Bakery", "2"), _p("Good Bakery", "1.2K"), _p("Bakery", "500")],
        want=1,
    )
    assert [p.name for p in chosen] == ["Good Bakery"]


def test_quality_flags_too_few_verified_prospects():
    output = (
        "[research #2]\nVerified prospects (from public search results):\n"
        "1. A — https://www.youtube.com/@a\n2. B — https://www.youtube.com/@b\n"
    )
    verdict = review_output(GOAL, output)
    assert verdict["verdict"] == "fail"
    assert verdict["retry_assignee"] == "research"
    full = "[research #2]\nVerified prospects (from public search results):\n" + "\n".join(
        f"{i}. P{i} — https://www.youtube.com/@p{i}" for i in range(1, 11)
    )
    assert review_output(GOAL, full)["verdict"] == "pass"


def test_negated_banned_phrase_is_not_a_violation():
    text = "[business #3]\nAvoid promises such as guaranteed revenue. Draft only. https://example.com"
    assert review_output("goal", text)["verdict"] == "pass"


def test_split_message_respects_telegram_limit():
    text = "\n".join(f"line {i} " + "x" * 80 for i in range(200))
    parts = split_message(text)
    assert len(parts) > 1
    assert all(len(p) <= 4096 for p in parts)
    assert parts[0].startswith("(1/")


def test_prospect_goal_report_lists_each_bot(company, monkeypatch):
    research = company.workers["research"]

    def fake_prospects(goal, memory, goal_id, timeout=20.0, broaden=False):
        from aico.tools.prospects import Prospect

        return [
            Prospect(name=f"Bakery {i}", url=f"https://www.youtube.com/@bakery{i}", kind="youtube-channel",
                     audience="1K subscribers", description="small bakery", query="bakery")
            for i in range(1, 11)
        ]

    monkeypatch.setattr("aico.agents.research.gather_prospects", fake_prospects)
    report = company.run_goal(GOAL)
    assert report.summary.startswith(f"Final report — Goal #{report.goal_task.id}")
    for label in ("Manager:", "Research:", "Business:", "Content:", "Sales:", "Quality:"):
        assert label in report.summary
    assert "10. Bakery 10" in report.summary
    assert "NOT SENT" in report.summary
    saved = company.memory.kv_get(f"prospects:{report.goal_task.id}")
    assert saved and len(json.loads(saved)) == 10
    assert company.memory.kv_get(f"report:{report.goal_task.id}")
