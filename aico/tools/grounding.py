"""Gemini API 'Grounding with Google Search' (the google_search tool).

Uses the free GEMINI_API_KEY. Live tests on 2026-12-24 showed that a free-tier
key gets HTTP 429 RESOURCE_EXHAUSTED for grounded requests on Gemini 3 and newer
models (plain text requests with the same key succeed), i.e. search grounding has
no free-tier allowance there. The code still tries it first so it starts working
automatically if Google enables it, and falls back to keyless sources otherwise.
After a 429/403 it is skipped for the rest of the process.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import httpx

from aico.logutil import get_logger
from aico.models import Source

log = get_logger("aico.tools")

_DISABLED_REASON: str | None = None


@dataclass
class GroundedResult:
    answer: str = ""
    sources: list[Source] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    model: str = ""


class GroundingUnavailable(RuntimeError):
    pass


def grounding_enabled() -> bool:
    flag = os.environ.get("AICO_GEMINI_GROUNDING", "1").strip().lower()
    return flag not in {"0", "false", "no", "off"} and _DISABLED_REASON is None


def grounding_disabled_reason() -> str | None:
    return _DISABLED_REASON


def _disable(reason: str) -> None:
    global _DISABLED_REASON
    _DISABLED_REASON = reason


def reset_grounding_state() -> None:
    global _DISABLED_REASON
    _DISABLED_REASON = None


def parse_grounded_response(data: dict, *, model: str = "", limit: int = 8) -> GroundedResult:
    result = GroundedResult(model=model)
    candidates = data.get("candidates") or []
    if not candidates:
        return result
    cand = candidates[0] or {}
    parts = ((cand.get("content") or {}).get("parts")) or []
    result.answer = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    meta = cand.get("groundingMetadata") or {}
    result.queries = [str(q) for q in meta.get("webSearchQueries") or []]
    supports = meta.get("groundingSupports") or []
    snippets: dict[int, list[str]] = {}
    for support in supports:
        text = ((support.get("segment") or {}).get("text") or "").strip()
        for idx in support.get("groundingChunkIndices") or []:
            if text:
                snippets.setdefault(int(idx), []).append(text)
    seen: set[str] = set()
    for idx, chunk in enumerate(meta.get("groundingChunks") or []):
        web = (chunk or {}).get("web") or {}
        uri = str(web.get("uri") or "").strip()
        if not uri.startswith("http") or uri in seen:
            continue
        seen.add(uri)
        title = str(web.get("title") or uri).strip()
        snippet = " ".join(snippets.get(idx, []))[:500] or title
        result.sources.append(Source(title=title[:200], url=uri, snippet=snippet, origin="gemini-grounding"))
        if len(result.sources) >= limit:
            break
    return result


def gemini_grounded_search(
    query: str,
    *,
    api_key: str,
    model: str,
    limit: int = 8,
    timeout: float = 45.0,
) -> GroundedResult:
    if not api_key:
        raise GroundingUnavailable("no GEMINI_API_KEY")
    if not grounding_enabled():
        raise GroundingUnavailable(_DISABLED_REASON or "grounding disabled")
    prompt = (
        "Use Google Search to research this request and answer it with concrete, current findings. "
        "Prefer recent sources.\n\nREQUEST: " + query
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
    except httpx.HTTPError as exc:
        raise GroundingUnavailable(f"network error: {type(exc).__name__}") from exc
    if response.status_code in {403, 429}:
        _disable(f"HTTP {response.status_code} (search grounding not available on this key/tier)")
        raise GroundingUnavailable(_DISABLED_REASON or "")
    if response.status_code >= 400:
        raise GroundingUnavailable(f"HTTP {response.status_code}")
    return parse_grounded_response(response.json(), model=model, limit=limit)
