"""Decide which bots a goal needs, in pipeline order."""

from __future__ import annotations

PIPELINE_ORDER = (
    "research",
    "business",
    "content",
    "marketing",
    "sales",
    "automation",
    "finance",
    "quality",
)

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "research": ("research", "trend", "market", "niche", "opportunity", "youtube", "competitor"),
    "business": ("business", "idea", "strategy", "offer", "monetize", "monetise", "startup"),
    "content": ("script", "content", "shorts", "short", "tiktok", "instagram", "caption", "thumbnail", "hook", "video"),
    "marketing": ("marketing", "campaign", "calendar", "posting"),
    "sales": ("sales", "customer", "lead", "outreach", "prospect", "client"),
    "automation": ("automate", "automation", "schedule", "recurring", "workflow", "every day", "every week"),
    "finance": ("finance", "expense", "income", "budget", "revenue", "ledger", "spend"),
}


def route_goal(goal: str) -> list[str]:
    text = goal.lower()
    chosen: list[str] = []
    for role, words in _KEYWORDS.items():
        if any(word in text for word in words):
            chosen.append(role)
    needs_research = any(role in chosen for role in ("business", "content", "marketing", "sales"))
    if needs_research and "research" not in chosen:
        chosen.append("research")
    if not chosen:
        chosen.append("research")
    chosen.append("quality")
    return [role for role in PIPELINE_ORDER if role in chosen]


def plan_from_goal(goal: str) -> list[dict[str, str]]:
    titles = {
        "research": "Research the goal",
        "business": "Turn findings into business ideas and a strategy",
        "content": "Draft scripts, hooks, titles, thumbnails, and captions",
        "marketing": "Plan a campaign and posting calendar",
        "sales": "Find public prospects and draft outreach",
        "automation": "Create a recurring schedule or workflow",
        "finance": "Update or summarize the income and expense ledger",
        "quality": "Review the pipeline output before delivery",
    }
    return [
        {"assignee": role, "title": titles[role], "description": goal}
        for role in route_goal(goal)
    ]
