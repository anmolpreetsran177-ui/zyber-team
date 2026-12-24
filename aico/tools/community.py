"""Keyless search sources: Hacker News (Algolia) and Reddit search JSON.

Neither needs an API key or payment details. Both may refuse datacenter IPs;
failures are raised so the caller can move on to the next source.
"""

from __future__ import annotations

import html
import re

import httpx
from urllib.parse import quote_plus

from aico.models import Source
from aico.tools.http import BROWSER_UA, USER_AGENT

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return " ".join(_TAG_RE.sub(" ", html.unescape(text or "")).split())


def hackernews_search(query: str, *, limit: int = 5, timeout: float = 20.0) -> list[Source]:
    url = (
        "https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage="
        + str(max(limit * 2, limit))
        + "&query="
        + quote_plus(query)
    )
    with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
        response = client.get(url)
        response.raise_for_status()
        data = response.json()
    sources: list[Source] = []
    for hit in data.get("hits", []) if isinstance(data, dict) else []:
        title = _clean(str(hit.get("title") or ""))
        if not title:
            continue
        link = str(hit.get("url") or "") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        snippet = _clean(str(hit.get("story_text") or ""))[:400] or title
        sources.append(Source(title=title[:200], url=link, snippet=snippet, origin="hackernews"))
        if len(sources) >= limit:
            break
    return sources


def reddit_search(query: str, *, limit: int = 5, timeout: float = 20.0) -> list[Source]:
    url = "https://www.reddit.com/search.json?sort=relevance&t=year&limit=" + str(limit) + "&q=" + quote_plus(query)
    with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
        response = client.get(url)
        response.raise_for_status()
        data = response.json()
    children = ((data.get("data") or {}).get("children") or []) if isinstance(data, dict) else []
    sources: list[Source] = []
    for child in children:
        post = child.get("data") or {}
        title = _clean(str(post.get("title") or ""))
        permalink = str(post.get("permalink") or "")
        if not title or not permalink:
            continue
        snippet = _clean(str(post.get("selftext") or ""))[:400] or title
        sources.append(
            Source(title=title[:200], url="https://www.reddit.com" + permalink, snippet=snippet, origin="reddit")
        )
        if len(sources) >= limit:
            break
    return sources
