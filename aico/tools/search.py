"""DuckDuckGo search. No API key required.

The HTML endpoint often returns a bot-check page from datacenter IPs.
DuckDuckGo Lite is tried first, then the HTML endpoint.
"""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import time

from aico.models import Source
from aico.tools.http import BROWSER_UA, get_text


class _LiteParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._in_link = False
        self._in_snippet = False
        self._href = ""
        self._title = ""
        self._snippet = ""
        self._current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: (v or "") for k, v in attrs}
        classes = attr.get("class", "")
        if tag == "a" and "result-link" in classes:
            self._in_link = True
            self._href = attr.get("href", "")
            self._title = ""
        elif tag == "td" and "result-snippet" in classes:
            self._in_snippet = True
            self._snippet = ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_link:
            self._in_link = False
            self._current = {"title": self._title.strip(), "url": _unwrap(self._href), "snippet": ""}
            self.results.append(self._current)
        if tag == "td" and self._in_snippet:
            self._in_snippet = False
            if self._current is not None:
                self._current["snippet"] = " ".join(self._snippet.split())

    def handle_data(self, data: str) -> None:
        if self._in_link:
            self._title += data
        elif self._in_snippet:
            self._snippet += data


class _DDGParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._in_link = False
        self._in_snippet = False
        self._href = ""
        self._title = ""
        self._snippet = ""
        self._current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: (v or "") for k, v in attrs}
        classes = attr.get("class", "")
        if tag == "a" and "result__a" in classes:
            self._in_link = True
            self._href = attr.get("href", "")
            self._title = ""
        elif "result__snippet" in classes:
            self._in_snippet = True
            self._snippet = ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_link:
            self._in_link = False
            self._current = {"title": self._title.strip(), "url": _unwrap(self._href), "snippet": ""}
            self.results.append(self._current)
        if self._in_snippet and tag in {"a", "td", "div"}:
            self._in_snippet = False
            if self._current is not None and not self._current.get("snippet"):
                self._current["snippet"] = self._snippet.strip()

    def handle_data(self, data: str) -> None:
        if self._in_link:
            self._title += data
        elif self._in_snippet:
            self._snippet += data


def _unwrap(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.netloc or "") and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        if target:
            return unquote(target)
    return href


def _blocked(html: str) -> bool:
    lowered = html.lower()
    return "anomaly" in lowered and "result-link" not in lowered and "result__a" not in lowered


def duckduckgo_search(query: str, *, limit: int = 5, timeout: float = 20.0) -> list[Source]:
    attempts = (
        ("https://lite.duckduckgo.com/lite/?q=" + quote_plus(query), _LiteParser),
        ("https://html.duckduckgo.com/html/?q=" + quote_plus(query), _DDGParser),
    )
    last_error: Exception | None = None
    for url, parser_cls in attempts:
        try:
            html = get_text(url, timeout=min(timeout, 8.0), user_agent=BROWSER_UA)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if "SSL" in str(exc) or "Connect" in type(exc).__name__:
                # Connection-level block: the other endpoint fails the same way, so stop early.
                break
            continue
        if _blocked(html):
            time.sleep(2)
            try:
                html = get_text(url, timeout=timeout, user_agent=BROWSER_UA)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        if _blocked(html):
            last_error = RuntimeError("DuckDuckGo returned a bot-check page")
            continue
        parser = parser_cls()
        parser.feed(html)
        sources = _to_sources(parser.results, limit)
        if sources:
            return sources
    if last_error:
        raise last_error
    return []


def _to_sources(results: list[dict[str, str]], limit: int) -> list[Source]:
    sources: list[Source] = []
    seen: set[str] = set()
    for item in results:
        link = item.get("url") or ""
        title = item.get("title") or link
        if not link.startswith("http") or link in seen:
            continue
        seen.add(link)
        sources.append(
            Source(
                title=title[:200],
                url=link,
                snippet=(item.get("snippet") or "")[:400],
                origin="duckduckgo",
            )
        )
        if len(sources) >= limit:
            break
    return sources
