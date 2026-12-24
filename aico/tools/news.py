"""Google News RSS search. No API key required."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import html as html_lib
import re

from aico.models import Source
from aico.tools.http import get_text

_TAG_RE = re.compile(r"<[^>]+>")


def google_news_search(query: str, *, limit: int = 5, timeout: float = 20.0) -> list[Source]:
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-IN&gl=IN&ceid=IN:en"
    )
    xml_text = get_text(url, timeout=timeout)
    root = ET.fromstring(xml_text)
    sources: list[Source] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = _TAG_RE.sub(" ", html_lib.unescape(item.findtext("description") or ""))
        desc = " ".join(desc.split())
        if not title or not link:
            continue
        sources.append(Source(title=title[:200], url=link, snippet=desc[:400], origin="google-news"))
        if len(sources) >= limit:
            break
    return sources
