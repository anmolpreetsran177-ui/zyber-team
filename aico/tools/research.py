"""Research tools used by the Research Bot."""

from __future__ import annotations

from aico.logutil import get_logger
from aico.models import Source
from aico.security import ValidationError
from aico.tools.extract import extract_text
from aico.tools.http import get_text
from aico.tools.news import google_news_search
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


class ResearchTools:
    def __init__(self, *, live: bool, timeout: float = 20.0) -> None:
        self.live = live
        self.timeout = timeout

    def gather(self, query: str) -> list[Source]:
        if not self.live:
            return list(OFFLINE_SOURCES)
        collected: list[Source] = []
        errors: list[str] = []
        for name, fn in (
            ("duckduckgo", lambda: duckduckgo_search(query, limit=5, timeout=self.timeout)),
            ("wikipedia", lambda: wikipedia_search(query, limit=3, timeout=self.timeout)),
            ("google-news", lambda: google_news_search(query, limit=4, timeout=self.timeout)),
        ):
            try:
                collected.extend(fn())
            except Exception as exc:  # noqa: BLE001 - tool failures should not abort the whole gather
                errors.append(f"{name}: {exc}")
                log.warning("research tool failed: %s", exc)
        unique: list[Source] = []
        seen: set[str] = set()
        for source in collected:
            if source.url in seen:
                continue
            seen.add(source.url)
            unique.append(source)
        if not unique:
            log.warning("live search returned no sources; using offline fixtures. errors=%s", errors)
            return list(OFFLINE_SOURCES)
        if errors:
            log.warning("some research tools failed: %s", errors)
        return unique[:10]

    def enrich(self, sources: list[Source], *, max_pages: int = 3) -> list[Source]:
        if not self.live:
            return sources
        enriched: list[Source] = []
        fetched = 0
        for source in sources:
            snippet = source.snippet
            if fetched < max_pages and source.origin == "duckduckgo" and len(snippet) < 80:
                try:
                    html = get_text(source.url, timeout=self.timeout)
                    _title, text = extract_text(html, limit=800)
                    if text:
                        snippet = text[:400]
                        fetched += 1
                except (ValidationError, Exception) as exc:  # noqa: BLE001
                    log.warning("page fetch skipped for %s: %s", source.url, exc)
            enriched.append(
                Source(title=source.title, url=source.url, snippet=snippet or source.title, origin=source.origin)
            )
        return enriched
