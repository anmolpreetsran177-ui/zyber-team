"""Wikipedia search via the public MediaWiki API."""

from __future__ import annotations

import html
import re
from urllib.parse import quote

from aico.models import Source
from aico.tools.http import get_json

_TAG_RE = re.compile(r"<[^>]+>")


def wikipedia_search(query: str, *, limit: int = 3, timeout: float = 20.0) -> list[Source]:
    stop = {"find", "the", "and", "for", "with", "from", "that", "this", "what", "when", "your", "about"}
    terms = [part for part in query.replace('"', " ").split() if len(part) > 3 and part.lower() not in stop][:8]
    search = " ".join(terms) or query
    url = (
        "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
        f"&srlimit={limit}&srsearch={quote(search)}"
    )
    data = get_json(url, timeout=timeout)
    if not isinstance(data, dict):
        return []
    rows = (((data.get("query") or {}).get("search")) or [])
    sources: list[Source] = []
    for row in rows:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        snippet = _TAG_RE.sub("", html.unescape(str(row.get("snippet") or title)))
        snippet = " ".join(snippet.split())
        sources.append(
            Source(
                title=title,
                url="https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_")),
                snippet=snippet or title,
                origin="wikipedia",
            )
        )
    return sources
