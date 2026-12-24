"""Research tools used by the Research Bot.

Live search order:
1. Gemini API "Grounding with Google Search" (free GEMINI_API_KEY). Tried first;
   on the free tier it currently answers 429 for Gemini 3+ models, so it is
   skipped after the first refusal.
2. Keyless fallbacks: Google News RSS, DuckDuckGo Lite/HTML, Hacker News
   (Algolia), Reddit search JSON, Wikipedia.
All results pass a relevance filter that drops off-topic pages before the LLM
sees them. If nothing relevant is found, the Research Bot is told so honestly
instead of being handed unrelated pages.
"""

from __future__ import annotations

import os

import httpx

from aico.logutil import get_logger
from aico.models import Source
from aico.security import assert_public_http_url
from aico.tools.community import hackernews_search, reddit_search
from aico.tools.grounding import gemini_grounded_search, grounding_enabled
from aico.tools.http import BROWSER_UA
from aico.tools.news import google_news_search, resolve_google_news_url
from aico.tools.outline import extract_outline
from aico.tools.relevance import filter_relevant, keywords, search_query
from aico.tools.search import duckduckgo_search
from aico.tools.wikipedia import wikipedia_search

log = get_logger("aico.tools")

OFFLINE_SOURCES = [
    Source(
        title="Faceless YouTube channel formats",
        url="https://en.wikipedia.org/wiki/YouTube",
        snippet="YouTube hosts educational, news, and how-to videos that can be produced without showing a presenter.",
        origin="offline-fixture",
    ),
    Source(
        title="Example trend: explainers and tutorials",
        url="https://en.wikipedia.org/wiki/Tutorial",
        snippet="Tutorial content is a common faceless format: screen recordings, narration, and cited sources.",
        origin="offline-fixture",
    ),
    Source(
        title="Example trend: news roundups",
        url="https://news.google.com/",
        snippet="News roundup channels summarize public reporting and link back to original articles.",
        origin="offline-fixture",
    ),
]

NO_SOURCES = Source(
    title="No relevant live sources found",
    url="",
    snippet=(
        "Live web search returned no sources relevant to this goal. Say clearly that no relevant "
        "sources were found and do not invent findings or URLs."
    ),
    origin="none",
)


class ResearchTools:
    def __init__(
        self,
        *,
        live: bool,
        timeout: float = 20.0,
        gemini_api_key: str | None = None,
        gemini_model: str | None = None,
    ) -> None:
        self.live = live
        self.timeout = timeout
        self.gemini_api_key = (
            gemini_api_key if gemini_api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        ).strip()
        self.gemini_model = (
            gemini_model or os.environ.get("AICO_GROUNDING_MODEL") or os.environ.get("AICO_LLM_MODEL") or "gemini-3.5-flash-lite"
        ).strip()
        self.grounded_notes: dict[str, str] = {}
        self.last_report: dict[str, object] = {}

    def gather(self, query: str) -> list[Source]:
        if not self.live:
            return list(OFFLINE_SOURCES)
        collected: list[Source] = []
        errors: list[str] = []
        used: list[str] = []
        compact = search_query(query)

        if self.gemini_api_key and grounding_enabled():
            try:
                grounded = gemini_grounded_search(
                    query, api_key=self.gemini_api_key, model=self.gemini_model, timeout=max(self.timeout, 45.0)
                )
                if grounded.sources:
                    collected.extend(grounded.sources)
                    used.append("gemini-grounding")
                if grounded.answer:
                    self.grounded_notes[query] = grounded.answer
                log.info(
                    "gemini grounding returned %s sources (queries=%s)", len(grounded.sources), grounded.queries
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"gemini-grounding: {exc}")
                log.warning("gemini search grounding unavailable: %s", exc)

        grounded_count = len(collected)
        if grounded_count < 3:
            for name, fn in (
                ("google-news", lambda: self._news(compact, query)),
                ("duckduckgo", lambda: duckduckgo_search(compact, limit=6, timeout=self.timeout)),
                ("hackernews", lambda: hackernews_search(compact, limit=5, timeout=self.timeout)),
                ("reddit", lambda: reddit_search(compact, limit=5, timeout=self.timeout)),
                ("wikipedia", lambda: wikipedia_search(compact, limit=4, timeout=self.timeout)),
            ):
                try:
                    found = fn()
                    if found:
                        used.append(name)
                    collected.extend(found)
                except Exception as exc:  # noqa: BLE001 - tool failures should not abort the whole gather
                    errors.append(f"{name}: {exc}")
                    log.warning("research tool %s failed: %s", name, exc)

        unique: list[Source] = []
        seen: set[str] = set()
        for source in collected:
            if source.url in seen:
                continue
            seen.add(source.url)
            unique.append(source)

        relevant, dropped = filter_relevant(query, unique)
        if dropped:
            log.info(
                "relevance filter dropped %s off-topic source(s): %s",
                len(dropped),
                [d.title for d in dropped][:8],
            )
        self.last_report = {
            "query": query,
            "search_query": compact,
            "sources_used": used,
            "errors": errors,
            "dropped": [d.title for d in dropped],
            "kept": len(relevant),
        }
        if not relevant:
            log.warning("live search found no relevant sources. errors=%s", errors)
            return [NO_SOURCES]
        # Prefer sources that match more keywords, but keep grounded ones first.
        grounded = [s for s in relevant if s.origin == "gemini-grounding"]
        others = [s for s in relevant if s.origin != "gemini-grounding"]
        return (grounded + others)[:10]

    def _news(self, compact: str, query: str) -> list[Source]:
        queries: list[str] = []
        kws = keywords(query)
        core = " ".join(kws if len(kws) <= 5 else (kws[:3] + kws[-2:]))
        compact_words = compact.split()
        tail = " ".join(compact_words[-5:]) if len(compact_words) > 5 else ""
        for q in (core, tail, compact):
            if q and q not in queries:
                queries.append(q)
        batches: list[list[Source]] = []
        for idx, q in enumerate(queries):
            try:
                batches.append(google_news_search(q, limit=8, timeout=self.timeout))
            except Exception as exc:  # noqa: BLE001
                if idx == 0 and len(queries) == 1:
                    raise
                log.warning("google-news query %r failed: %s", q, exc)
                batches.append([])
        # Interleave so focused core/tail hits are not buried behind broader queries.
        merged: list[Source] = []
        max_len = max((len(b) for b in batches), default=0)
        for i in range(max_len):
            for batch in batches:
                if i < len(batch):
                    merged.append(batch[i])
        return merged

    def grounded_note(self, query: str) -> str:
        return self.grounded_notes.get(query, "")

    def enrich(self, sources: list[Source], *, max_pages: int = 5, query: str = "") -> list[Source]:
        if not self.live:
            return sources
        enriched: list[Source] = []
        fetched = 0
        for source in sources:
            url = source.url
            snippet = source.snippet
            if source.origin == "google-news" and url:
                resolved = resolve_google_news_url(url, timeout=min(self.timeout, 15.0))
                if resolved != url and "t.co/" not in resolved:
                    url = resolved
            can_fetch = (
                fetched < max_pages
                and url.startswith("http")
                and source.origin in {"google-news", "duckduckgo", "hackernews", "reddit"}
                and "news.google.com" not in url
            )
            if can_fetch:
                try:
                    assert_public_http_url(url)
                    with httpx.Client(
                        timeout=min(self.timeout, 15.0), follow_redirects=True, headers={"User-Agent": BROWSER_UA}
                    ) as client:
                        response = client.get(url)
                    if response.status_code < 400 and "html" in response.headers.get("content-type", "html"):
                        focus = keywords(query) if query else keywords(source.title)
                        _title, outline = extract_outline(response.text, limit=3200, focus=focus)
                        if len(outline) > 200:
                            snippet = outline
                            fetched += 1
                except Exception as exc:  # noqa: BLE001
                    log.warning("page fetch skipped for %s: %s", url, exc)
            enriched.append(
                Source(title=source.title, url=url, snippet=snippet or source.title, origin=source.origin)
            )
        return enriched


__all__ = ["ResearchTools", "OFFLINE_SOURCES", "NO_SOURCES", "keywords"]
