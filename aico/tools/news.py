"""Google News RSS search. No API key required.

Google News RSS links are redirect pages (news.google.com/rss/articles/...).
resolve_google_news_url() asks Google News for the publisher URL so citations
point at the real article. If that fails, the Google News link is kept.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import html as html_lib
import json
import re

import httpx

from aico.models import Source
from aico.security import assert_public_http_url
from aico.tools.http import BROWSER_UA, get_text

_TAG_RE = re.compile(r"<[^>]+>")


def google_news_search(query: str, *, limit: int = 5, timeout: float = 20.0) -> list[Source]:
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )
    xml_text = get_text(url, timeout=timeout)
    root = ET.fromstring(xml_text)
    sources: list[Source] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = _TAG_RE.sub(" ", html_lib.unescape(item.findtext("description") or ""))
        desc = " ".join(desc.split())
        publisher = item.find("source")
        publisher_site = (publisher.get("url") or "").strip() if publisher is not None else ""
        if not title or not link:
            continue
        snippet = desc[:400]
        if publisher_site:
            snippet = f"{snippet} (publisher: {publisher_site})".strip()
        sources.append(Source(title=title[:200], url=link, snippet=snippet, origin="google-news"))
        if len(sources) >= limit:
            break
    return sources


def resolve_google_news_url(link: str, *, timeout: float = 15.0, attempts: int = 2) -> str:
    """Return the publisher URL behind a news.google.com article link, or the link itself."""
    if "news.google.com" not in link or "/articles/" not in link:
        return link
    for _ in range(max(1, attempts)):
        resolved = _resolve_once(link, timeout=timeout)
        if resolved != link:
            return resolved
    return link


def _resolve_once(link: str, *, timeout: float = 15.0) -> str:
    article_id = link.split("/articles/")[1].split("?")[0]
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
            page = client.get(f"https://news.google.com/articles/{article_id}")
            page.raise_for_status()
            sig = re.search(r'data-n-a-sg="([^"]+)"', page.text)
            ts = re.search(r'data-n-a-ts="([^"]+)"', page.text)
            if not sig or not ts:
                return link
            payload = [
                "Fbv4je",
                '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
                f'"X","X",1,[1,1,1],1,1,null,0,0,null,0],"{article_id}",{ts.group(1)},"{sig.group(1)}"]',
            ]
            resp = client.post(
                "https://news.google.com/_/DotsSplashUi/data/batchexecute",
                data={"f.req": json.dumps([[payload]])},
                headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            )
            resp.raise_for_status()
        match = re.search(r'garturlres\\",\\"(.*?)\\"', resp.text)
        if not match:
            return link
        target = match.group(1).replace("\\u003d", "=").replace("\\u0026", "&")
        if not target.startswith("http"):
            return link
        assert_public_http_url(target)
        return target
    except Exception:  # noqa: BLE001 - resolution is best effort
        return link
