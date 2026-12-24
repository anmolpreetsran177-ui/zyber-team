"""Relevance filter: drop off-topic search results before they reach the LLM."""

from __future__ import annotations

import re

from aico.models import Source

STOPWORDS = {
    "find", "the", "and", "for", "with", "from", "that", "this", "what", "when", "your", "about",
    "give", "show", "list", "make", "create", "write", "tell", "please", "some", "any", "all",
    "are", "was", "were", "will", "can", "could", "should", "would", "how", "why", "who", "which",
    "into", "over", "under", "best", "top", "good", "new", "current", "latest", "trending", "trend",
    "trends", "popular", "three", "two", "five", "ten", "one", "analyze", "analyse", "analysis",
    "research", "report", "ideas", "idea", "potential", "high", "low", "growth", "competition",
    "search", "volumes", "volume", "monetization", "monetisation", "propose", "draft", "strategy",
    "business", "their", "them", "they", "have", "has", "had", "not", "but", "you", "our", "its",
    "more", "most", "very", "use", "using", "based", "also", "get", "out", "per", "via",
}

_WORD_RE = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def keywords(query: str) -> list[str]:
    words = _WORD_RE.findall(query.lower())
    out: list[str] = []
    for word in words:
        if word in STOPWORDS or word.isdigit() or len(word) < 3:
            continue
        stem = _stem(word)
        if stem not in out:
            out.append(stem)
    return out


def search_query(query: str) -> str:
    """Turn a goal sentence into a compact keyword query for search engines."""
    words = _WORD_RE.findall(query.lower())
    kept = [w for w in words if w not in STOPWORDS or w in {"trending", "best", "top"}]
    kept = [w for w in kept if not w.isdigit()]
    return " ".join(kept[:8]) or query


def relevance_score(query_keywords: list[str], source: Source) -> float:
    if not query_keywords:
        return 1.0
    title = set(_stem(w) for w in _WORD_RE.findall(source.title.lower()))
    body = set(_stem(w) for w in _WORD_RE.findall((source.snippet + " " + source.url).lower()))
    score = 0.0
    for kw in query_keywords:
        if kw in title:
            score += 1.0
        elif kw in body:
            score += 0.5
    return score / len(query_keywords)


def filter_relevant(
    query: str,
    sources: list[Source],
    *,
    min_score: float = 0.34,
) -> tuple[list[Source], list[Source]]:
    """Return (kept, dropped). Grounded Gemini sources are trusted and always kept."""
    kws = keywords(query)
    kept: list[tuple[float, int, Source]] = []
    dropped: list[Source] = []
    for i, source in enumerate(sources):
        score = 1.0 if source.origin == "gemini-grounding" else relevance_score(kws, source)
        if score >= min_score:
            kept.append((score, i, source))
        else:
            dropped.append(source)
    kept.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in kept], dropped
