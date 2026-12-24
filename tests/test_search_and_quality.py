from aico.agents.quality import combine_with_model, parse_model_review, parse_quality_result, review_output
from aico.models import Source
from aico.tools.grounding import parse_grounded_response
from aico.tools.outline import extract_outline
from aico.tools.relevance import filter_relevant, keywords, search_query
from aico.tools.research import NO_SOURCES, ResearchTools

GOAL = "Find 3 trending faceless YouTube niches"


def _src(title: str, origin: str = "wikipedia") -> Source:
    return Source(title=title, url="https://example.com/" + title.replace(" ", "_"), snippet=title, origin=origin)


def test_relevance_filter_drops_off_topic_pages() -> None:
    sources = [
        _src("Fake news"),
        _src("Pornography"),
        _src("Ku Klux Klan"),
        _src("15 NEW Faceless YouTube Niches With NO Competition", "google-news"),
        _src("Faceless YouTube Channel Guide", "google-news"),
    ]
    kept, dropped = filter_relevant(GOAL, sources)
    assert [s.title for s in dropped] == ["Fake news", "Pornography", "Ku Klux Klan"]
    assert len(kept) == 2


def test_keyword_query_and_stemming() -> None:
    assert keywords(GOAL) == ["faceless", "youtube", "niche"]
    assert search_query(GOAL) == "trending faceless youtube niches"


def test_grounding_parser_reads_chunks_and_snippets() -> None:
    data = {
        "candidates": [
            {
                "content": {"parts": [{"text": "Three niches are ..."}]},
                "groundingMetadata": {
                    "webSearchQueries": ["faceless youtube niches 2026"],
                    "groundingChunks": [
                        {"web": {"uri": "https://example.org/a", "title": "A"}},
                        {"web": {"uri": "https://example.org/b", "title": "B"}},
                    ],
                    "groundingSupports": [
                        {"segment": {"text": "Niche one is history."}, "groundingChunkIndices": [0]}
                    ],
                },
            }
        ]
    }
    result = parse_grounded_response(data, model="m")
    assert result.answer.startswith("Three niches")
    assert [s.url for s in result.sources] == ["https://example.org/a", "https://example.org/b"]
    assert result.sources[0].snippet == "Niche one is history."
    assert result.sources[0].origin == "gemini-grounding"


def test_live_gather_reports_no_sources_instead_of_off_topic(monkeypatch) -> None:
    import aico.tools.research as research

    monkeypatch.setattr(research, "google_news_search", lambda *a, **k: [])
    monkeypatch.setattr(research, "duckduckgo_search", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bot-check")))
    monkeypatch.setattr(research, "hackernews_search", lambda *a, **k: [])
    monkeypatch.setattr(research, "reddit_search", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("403")))
    monkeypatch.setattr(
        research, "wikipedia_search", lambda *a, **k: [_src("Fake news"), _src("Ku Klux Klan")]
    )
    tools = ResearchTools(live=True, gemini_api_key="")
    sources = tools.gather(GOAL)
    assert sources == [NO_SOURCES]


def test_live_gather_keeps_relevant_fallback_sources(monkeypatch) -> None:
    import aico.tools.research as research

    monkeypatch.setattr(
        research,
        "google_news_search",
        lambda *a, **k: [_src("Top 10 Faceless YouTube Niches in 2026", "google-news")],
    )
    monkeypatch.setattr(research, "duckduckgo_search", lambda *a, **k: [])
    monkeypatch.setattr(research, "hackernews_search", lambda *a, **k: [])
    monkeypatch.setattr(research, "reddit_search", lambda *a, **k: [])
    monkeypatch.setattr(research, "wikipedia_search", lambda *a, **k: [_src("Fake news")])
    tools = ResearchTools(live=True, gemini_api_key="")
    sources = tools.gather(GOAL)
    assert [s.title for s in sources] == ["Top 10 Faceless YouTube Niches in 2026"]


def test_outline_keeps_headings_and_list_items() -> None:
    html = (
        "<html><head><title>Niches</title></head><body><nav><a>Home</a></nav>"
        "<h2>Faceless YouTube Channel Ideas</h2><ul><li>True Horror Stories: narration</li>"
        "<li>Book Summaries: takeaways</li></ul><script>var x = 1;</script></body></html>"
    )
    title, outline = extract_outline(html)
    assert title == "Niches"
    assert "## Faceless YouTube Channel Ideas" in outline
    assert "- True Horror Stories: narration" in outline
    assert "var x" not in outline


def test_parse_model_review_variants() -> None:
    assert parse_model_review("**VERDICT: FAIL**\n**SCORE: 35/100**") == ("fail", 35)
    assert parse_model_review("verdict - pass\nscore: 90") == ("pass", 90)
    assert parse_model_review("Quality notes: looks fine.") == (None, None)


def test_quality_header_follows_model_fail() -> None:
    rule = review_output(GOAL, "[research #2]\nCitations:\n[1] A — https://example.com\nNo niches found.")
    assert rule["verdict"] == "pass"
    combined = combine_with_model(rule, "**VERDICT: FAIL**\nSCORE: 40\nThe goal was not answered.")
    assert combined["verdict"] == "fail"
    assert combined["score"] == 40
    assert combined["retry_assignee"] == "research"
    header = f"Quality verdict: {combined['verdict']}\nScore: {combined['score']}"
    assert parse_quality_result(header + "\nRetry assignee: research")["verdict"] == "fail"


def test_quality_fail_without_model_score_is_not_100() -> None:
    rule = review_output(GOAL, "[research #2]\nCitations:\n[1] A — https://example.com")
    combined = combine_with_model(rule, "VERDICT: FAIL\nSources were irrelevant.")
    assert combined["verdict"] == "fail"
    assert combined["score"] < 100


def test_quality_rule_failure_overrides_model_pass() -> None:
    rule = review_output(GOAL, "[research #2]\nCitations:\n[1] A — https://x.com\nThis offers guaranteed income.")
    combined = combine_with_model(rule, "VERDICT: PASS\nSCORE: 100")
    assert combined["verdict"] == "fail"
    assert combined["score"] <= 80


def test_quality_agent_header_matches_model(company, monkeypatch) -> None:
    quality = company.workers["quality"]
    monkeypatch.setattr(
        quality, "ask", lambda prompt: "VERDICT: FAIL\nSCORE: 30\nThe research did not name 3 niches."
    )
    report = company.run_goal("Research a content niche")
    result = next(item for item in report.children if item.assignee == "quality").result or ""
    assert result.startswith("Quality verdict: fail\nScore: 30")


def test_default_schedule_goal_keeps_location_and_filters_noise() -> None:
    goal = "Research 3 current market or content trends relevant to a small online business in India."
    q = search_query(goal)
    assert "india" in q.split()
    assert "or" not in q.split()
    assert "relevant" not in q.split()
    assert keywords(goal) == ["market", "content", "small", "online", "india"]

    sources = [
        _src("Wrangell, Alaska boat tour operator adopts online booking", "google-news"),
        _src("How India Shops Online 2026 - Bain & Company", "google-news"),
        _src("India's Content Economy: Growth, Trends & Global Outlook - IBEF", "google-news"),
        _src("10 pm is Indias busiest hour for online orders: Report", "google-news"),
    ]
    kept, dropped = filter_relevant(goal, sources)
    assert [s.title for s in dropped] == ["Wrangell, Alaska boat tour operator adopts online booking"]
    assert len(kept) == 3
