"""Decide which bots a goal needs, in pipeline order."""

from __future__ import annotations

PIPELINE_ORDER = (
    "research",
    "business",
    "strategist",
    "content",
    "scriptwriter",
    "visual_director",
    "video_producer",
    "editor",
    "marketing",
    "sales",
    "publisher",
    "client_manager",
    "analytics",
    "automation",
    "finance",
    "quality",
)

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "research": ("research", "trend", "market", "niche", "opportunity", "youtube", "competitor"),
    "business": ("business", "idea", "strategy", "offer", "monetize", "monetise", "startup"),
    "strategist": ("content strategy", "multi-platform", "reels strategy", "tiktok strategy", "pillars", "facebook strategy"),
    "content": ("script", "content", "shorts", "short", "tiktok", "instagram", "caption", "thumbnail", "hook", "video"),
    "scriptwriter": ("scriptwriter", "storytelling script", "scene script", "documentary script", "ad script"),
    "visual_director": ("visual director", "visual plan", "storyboard", "shot list", "historical visuals"),
    "video_producer": ("produce video", "video production", "render spec", "long-form video", "documentary video", "product promo"),
    "editor": ("edit video", "pacing review", "editorial pass", "subtitle review", "audio mix"),
    "marketing": ("marketing", "campaign", "calendar", "posting"),
    "sales": ("sales", "customer", "lead", "outreach", "prospect", "client"),
    "publisher": ("publish package", "upload package", "publishing schedule", "upload metadata"),
    "client_manager": ("client brief", "onboard client", "client revision", "delivery package", "client update"),
    "analytics": ("analytics", "performance report", "ctr", "retention", "watch time", "kpi"),
    "automation": ("automate", "automation", "schedule", "recurring", "workflow", "every day", "every week"),
    "finance": ("finance", "expense", "income", "budget", "revenue", "ledger"),
}


def route_goal(goal: str) -> list[str]:
    text = goal.lower()
    chosen: list[str] = []
    for role, words in _KEYWORDS.items():
        if any(word in text for word in words):
            chosen.append(role)
    needs_research = any(
        role in chosen
        for role in ("business", "strategist", "content", "scriptwriter", "marketing", "sales")
    )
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
        "strategist": "Build cross-platform content strategy and KPIs",
        "content": "Draft scripts, hooks, titles, thumbnails, and captions",
        "scriptwriter": "Write scene-by-scene storytelling script and hook",
        "visual_director": "Plan era-accurate, commercially licensed visuals per scene",
        "video_producer": "Prepare end-to-end video production spec and deliverables",
        "editor": "Review pacing, audio loudness, subtitles, and visual continuity",
        "marketing": "Plan a campaign and posting calendar",
        "sales": "Find public prospects and draft outreach",
        "publisher": "Prepare upload package and publishing schedule (approval-gated)",
        "client_manager": "Structure client brief, revision loop, and delivery update (approval-gated)",
        "analytics": "Analyze real performance metrics and recommend improvements",
        "automation": "Create a recurring schedule or workflow",
        "finance": "Update or summarize the income and expense ledger",
        "quality": "Review the pipeline output before delivery",
    }
    return [
        {"assignee": role, "title": titles[role], "description": goal}
        for role in route_goal(goal)
    ]
