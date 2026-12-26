"""Prospect goals: find real named businesses/creators and build a readable final report."""

from __future__ import annotations

import json
import re

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.models import Task
from aico.tools.prospects import Prospect, audience_size, find_prospects

log = get_logger("aico.prospecting")

_PROSPECT_WORDS = (
    "prospect", "potential customer", "potential client", "leads", "businesses or content creators",
    "small businesses", "content creators who", "who could benefit", "find customers", "find clients",
)

_CATEGORY_QUERIES: list[tuple[tuple[str, ...], list[str]]] = [
    (("bakery", "baker", "cake"), ["bakery", "home bakery"]),
    (("restaurant", "food", "cafe"), ["family restaurant", "cafe"]),
    (("gym", "fitness"), ["gym fitness studio", "personal trainer"]),
    (("salon", "beauty"), ["beauty salon", "makeup artist"]),
    (("podcast",), ["podcast"]),
    (("real estate",), ["real estate agent"]),
    (("photograph",), ["photographer"]),
]

_DEFAULT_QUERIES = [
    "bakery",
    "family restaurant",
    "cafe",
    "gym fitness studio",
    "beauty salon",
    "small business podcast",
    "podcast",
]

_STOP_NAMES = {"bakery", "family restaurant", "cafe", "restaurant", "podcast"}


def is_prospect_goal(goal: str) -> bool:
    text = goal.lower()
    return any(word in text for word in _PROSPECT_WORDS)


def requested_count(goal: str, default: int = 10) -> int:
    match = re.search(r"\b(\d{1,2})\s+(?:small\s+|local\s+)?(?:businesses|creators|prospects|customers|clients|leads|podcasts|channels)", goal.lower())
    if match:
        return max(1, min(20, int(match.group(1))))
    return default


def prospect_queries(goal: str) -> list[str]:
    text = goal.lower()
    queries: list[str] = []
    for words, qs in _CATEGORY_QUERIES:
        if any(w in text for w in words):
            queries.extend(q for q in qs if q not in queries)
    if len(queries) < 3:
        queries.extend(q for q in _DEFAULT_QUERIES if q not in queries)
    return queries[:7]


def _query_terms(query: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2 and w not in {"small", "family", "studio", "business"}]


def select_prospects(candidates: list[Prospect], want: int) -> list[Prospect]:
    """Prefer real, active small channels: relevant name/description, 30 to 150K subscribers."""
    scored: list[tuple[float, int, Prospect]] = []
    for i, p in enumerate(candidates):
        name_l = p.name.lower().strip()
        if name_l in _STOP_NAMES or len(name_l) < 4:
            continue
        hay = (p.name + " " + p.description).lower()
        terms = _query_terms(p.query)
        relevance = sum(1 for t in terms if t in hay)
        if terms and relevance == 0:
            continue
        score = float(relevance)
        size = audience_size(p.audience)
        if p.kind == "youtube-channel":
            if size is None:
                score -= 1.0
            elif size < 30:
                score -= 2.0
            elif size <= 150_000:
                score += 2.0
            else:
                score -= 1.0
        else:
            score += 0.5
        if p.description:
            score += 0.5
        scored.append((score, i, p))
    scored.sort(key=lambda item: (-item[0], item[1]))
    # Keep a mix: at most 3 per search query so the list is not all bakeries.
    chosen: list[Prospect] = []
    per_query: dict[str, int] = {}
    cap = max(2, (want + 2) // 3)
    for _score, _i, p in scored:
        if per_query.get(p.query, 0) >= cap:
            continue
        chosen.append(p)
        per_query[p.query] = per_query.get(p.query, 0) + 1
        if len(chosen) >= want:
            break
    if len(chosen) < want:
        for _score, _i, p in scored:
            if p not in chosen:
                chosen.append(p)
            if len(chosen) >= want:
                break
    return chosen


def gather_prospects(goal: str, memory: MemoryStore, goal_id: int, *, timeout: float = 20.0, broaden: bool = False) -> list[Prospect]:
    want = requested_count(goal)
    queries = prospect_queries(goal)
    if broaden:
        queries = queries + [q + " vlog" for q in queries[:3]]
    candidates, errors = find_prospects(queries, want=want, timeout=timeout)
    chosen = select_prospects(candidates, want)
    memory.kv_set(
        f"prospects:{goal_id}:search",
        json.dumps({"queries": queries, "candidates": len(candidates), "errors": errors, "chosen": len(chosen)}),
    )
    log.info("prospect search: %s candidates, %s chosen, errors=%s", len(candidates), len(chosen), errors)
    return chosen


def prospects_block(prospects: list[Prospect]) -> str:
    lines = []
    for i, p in enumerate(prospects, start=1):
        extra = "; ".join(x for x in (p.audience, p.description) if x)
        lines.append(f"{i}. {p.name} ({p.kind}) — {p.url}" + (f" — {extra}" if extra else ""))
    return "\n".join(lines)


def load_prospects(memory: MemoryStore, goal_id: int) -> list[dict]:
    raw = memory.kv_get(f"prospects:{goal_id}")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _excerpt(text: str, limit: int) -> str:
    text = (text or "").strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    nl = cut.rfind("\n")
    if nl > limit * 0.6:
        cut = cut[:nl]
    return cut.rstrip() + " …"


def _quality_header(result: str) -> str:
    lines = [line.strip() for line in (result or "").splitlines()]
    verdict = next((l for l in lines if l.lower().startswith("quality verdict:")), "Quality verdict: unknown")
    score = next((l for l in lines if l.lower().startswith("score:")), "")
    return verdict + (f" | {score}" if score else "")


def build_final_report(memory: MemoryStore, parent: Task, children: list[Task], *, retries: int = 0) -> str:
    by_role: dict[str, Task] = {}
    for child in children:
        if child.assignee:
            by_role[child.assignee] = child
    prospects = load_prospects(memory, parent.id)
    want = requested_count(parent.description)
    lines = [f"Final report — Goal #{parent.id}", "Goal: " + _excerpt(parent.description.splitlines()[0], 160), ""]
    roles = [c.assignee for c in children]
    lines.append(
        f"Manager: assigned {', '.join(r for r in roles if r)}; "
        + (f"ran {retries} retry round(s) after Quality review." if retries else "no retries were needed.")
    )
    lines.append("")
    if "research" in by_role:
        if prospects:
            lines.append(f"Research: found {len(prospects)} real named prospects (asked for {want}), each from public search results:")
            for i, p in enumerate(prospects, start=1):
                aud = f" ({p.get('audience')})" if p.get("audience") else ""
                lines.append(f"{i}. {p.get('name')}{aud} — {p.get('url')}")
        else:
            lines.append("Research: " + _excerpt(by_role["research"].result or "no result", 300))
        lines.append("")
    if "business" in by_role:
        lines.append("Business: evaluation of their needs:")
        lines.append(_excerpt(by_role["business"].result or "no result", 1800))
        lines.append("")
    if "content" in by_role:
        lines.append("Content: sample video concept (draft):")
        lines.append(_excerpt(by_role["content"].result or "no result", 1200))
        lines.append("")
    if "sales" in by_role:
        lines.append("Sales: outreach drafts (DRAFTS — NOT SENT):")
        lines.append(_excerpt(by_role["sales"].result or "no result", 2600))
        lines.append("")
    for role in ("marketing", "automation", "finance"):
        if role in by_role:
            lines.append(f"{role.capitalize()}: " + _excerpt(by_role[role].result or "no result", 200))
            lines.append("")
    if "quality" in by_role:
        lines.append("Quality: " + _quality_header(by_role["quality"].result or ""))
        lines.append("")
    lines.append(f"Saved in shared memory: prospects:{parent.id}, report:{parent.id}, and each bot's latest_* entry.")
    lines.append("Nothing was sent to anyone and no money was spent.")
    return "\n".join(lines).strip()
