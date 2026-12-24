"""Relevance filter: drop off-topic search results before they reach the LLM."""

from __future__ import annotations

import re

from aico.models import Source

STOPWORDS = {
    "a", "an", "as", "at", "be", "by", "do", "go", "he", "if", "in", "is", "it", "me", "my",
    "no", "of", "on", "or", "so", "to", "up", "we",
    "find", "the", "and", "for", "with", "from", "that", "this", "what", "when", "your", "about",
    "give", "show", "list", "make", "create", "write", "tell", "please", "some", "any", "all",
    "are", "was", "were", "will", "can", "could", "should", "would", "how", "why", "who", "which",
    "into", "over", "under", "best", "top", "good", "new", "current", "latest", "trending", "trend",
    "trends", "popular", "three", "two", "five", "ten", "one", "analyze", "analyse", "analysis",
    "research", "report", "ideas", "idea", "potential", "high", "low", "growth", "competition",
    "search", "volumes", "volume", "monetization", "monetisation", "propose", "draft", "strategy",
    "business", "their", "them", "they", "have", "has", "had", "not", "but", "you", "our", "its",
    "more", "most", "very", "use", "using", "based", "also", "get", "out", "per", "via",
    "relevant", "related", "regarding", "specific", "useful", "helpful", "important",
    "around", "across", "between", "within", "without", "through",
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


_QUERY_KEEP = {"trending", "best", "top", "trends", "business"}


def search_query(query: str) -> str:
    """Turn a goal sentence into a compact keyword query for search engines."""
    words = _WORD_RE.findall(query.lower())
    kept: list[str] = []
    for w in words:
        if w.isdigit() or len(w) < 2:
            continue
        if w in STOPWORDS and w not in _QUERY_KEEP:
            continue
        if w not in kept:
            kept.append(w)
    return " ".join(kept[:8]) or query


def _matches(kw: str, words: set[str]) -> bool:
    if kw in words:
        return True
    if len(kw) >= 4:
        max_len = len(kw) + 4
        return any(w.startswith(kw) and len(w) <= max_len for w in words)
    return False


def relevance_score(query_keywords: list[str], source: Source) -> float:
    if not query_keywords:
        return 1.0
    title = set(_stem(w) for w in _WORD_RE.findall(source.title.lower()))
    body = set(_stem(w) for w in _WORD_RE.findall((source.snippet + " " + source.url).lower()))
    score = 0.0
    for kw in query_keywords:
        if _matches(kw, title):
            score += 1.0
        elif _matches(kw, body):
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
