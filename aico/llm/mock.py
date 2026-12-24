"""Deterministic offline provider so tests and demos run without API keys."""

from __future__ import annotations

import json
import re

from aico.llm.base import ChatMessage, LLMClient
from aico.routing import plan_from_goal


class MockLLM(LLMClient):
    name = "mock"
    model = "mock"

    def complete(self, messages: list[ChatMessage], *, temperature: float = 0.2) -> str:
        blob = "\n".join(m.content for m in messages)
        if "TASK: MANAGER_PLAN" in blob:
            return json.dumps({"subtasks": plan_from_goal(_goal_line(blob))})
        if "TASK: RESEARCH_SUMMARY" in blob:
            return _research_summary(blob)
        if "TASK: BUSINESS_STRATEGY" in blob:
            return _business(blob)
        if "TASK: CONTENT_PACK" in blob:
            return _content(blob)
        if "TASK: MARKETING_PLAN" in blob:
            return _marketing(blob)
        if "TASK: SALES_DRAFTS" in blob:
            return _sales(blob)
        if "TASK: AUTOMATION_PLAN" in blob:
            return _automation(blob)
        if "TASK: FINANCE_SUMMARY" in blob:
            return _finance(blob)
        if "TASK: QUALITY_REVIEW" in blob:
            verdict = "fail" if "DETERMINISTIC_VERDICT: fail" in blob else "pass"
            return f"Quality notes: deterministic verdict is {verdict}. Checked accuracy, citations, banned claims, and completeness."
        if "TASK: MANAGER_REVIEW" in blob:
            pipeline = _extract_after(blob, "PIPELINE_RESULT:") or _extract_after(blob, "RESEARCH_RESULT:")
            goal = _goal_line(blob)
            return (
                "Manager review\n"
                f"Goal: {goal}\n"
                "The selected bots finished and Quality reviewed the work before delivery.\n\n"
                f"{pipeline.strip()}"
            )
        return "MOCK: " + blob[:400]


def _goal_line(blob: str) -> str:
    idx = blob.find("GOAL:")
    if idx < 0:
        return blob.strip().splitlines()[0].strip() if blob.strip() else ""
    rest = blob[idx + len("GOAL:") :].lstrip()
    return rest.splitlines()[0].strip()


def _extract_after(blob: str, marker: str) -> str:
    idx = blob.find(marker)
    if idx < 0:
        return ""
    rest = blob[idx + len(marker) :].strip()
    for stop in ("\nTASK:", "\nSOURCES:", "\nRESEARCH_RESULT:", "\nPIPELINE_RESULT:", "\nGOAL:", "\nCONTEXT:", "\nLEDGER:", "\nOUTPUT:"):
        cut = rest.find(stop)
        if cut >= 0:
            rest = rest[:cut]
    return rest.strip()


def _research_summary(blob: str) -> str:
    goal = _goal_line(blob)
    sources_block = blob.split("SOURCES:", 1)[1] if "SOURCES:" in blob else ""
    lines = [ln.strip() for ln in sources_block.splitlines() if ln.strip()]
    citations: list[str] = []
    bullets: list[str] = []
    for line in lines:
        match = re.match(r"\[(\d+)\]\s+(.*?)\s+\|\s+(\S+)\s+\|\s+(.*)", line)
        if not match:
            continue
        num, title, url, snippet = match.groups()
        citations.append(f"[{num}] {title} — {url}")
        bullets.append(f"- {title}: {snippet[:220]} [{num}]")
        if len(bullets) >= 5:
            break
    if not bullets:
        bullets = ["- No live sources were available; this is an offline mock summary."]
        citations = ["[0] offline fixture"]
    niche_hint = ""
    if "youtube" in goal.lower() or "niche" in goal.lower():
        niche_hint = (
            "\nCandidate faceless formats suggested by the retrieved titles and snippets "
            "(verify demand before producing videos):\n"
            "1. Explainers built from public tutorials and news.\n"
            "2. Trend roundups that cite the original articles.\n"
            "3. Niche how-to channels in a narrow topic with recurring search interest.\n"
        )
    return (
        f"Research summary for: {goal}\n"
        + "\n".join(bullets)
        + niche_hint
        + "\nCitations:\n"
        + "\n".join(citations)
    )


def _business(blob: str) -> str:
    goal = _goal_line(blob)
    return (
        f"Business strategy for: {goal}\n"
        "Idea 1: a cited explainer channel or newsletter in the researched niche.\n"
        "Idea 2: a small digital product that packages the same research into checklists.\n"
        "Idea 3: a service that turns public sources into weekly briefs for a narrow audience.\n"
        "Recommended offer: start with one free brief, then a paid checklist only after demand is checked.\n"
        "Audience: beginners who want a narrow topic explained with sources.\n"
        "First 7 days: pick one niche, publish 3 draft outlines, and record questions from public comments.\n"
        "Risks: weak demand, platform policy changes, and unsupported income claims.\n"
        "No revenue is guaranteed."
    )


def _content(blob: str) -> str:
    goal = _goal_line(blob)
    return (
        f"Content draft pack for: {goal}\n"
        "Status: draft, not published.\n"
        "Hook: Most faceless channels fail because they copy trends without checking sources.\n"
        "Titles:\n"
        "- 3 faceless YouTube formats worth testing\n"
        "- A source-checked niche brief\n"
        "YouTube script: Open with the hook, cite one public source, explain one format, and end with a question.\n"
        "Shorts script: 30 seconds, one claim, one citation, one next step.\n"
        "Thumbnail concepts: large title text, one simple icon, no fake income numbers.\n"
        "Instagram caption: Draft notes from this week's research. Sources in the comments.\n"
        "TikTok caption: One niche, one source, no hype.\n"
        "These are drafts for the owner to edit."
    )


def _marketing(blob: str) -> str:
    goal = _goal_line(blob)
    days = "\n".join(
        f"Day {i}: draft one post for the chosen channel and log what was published manually."
        for i in range(1, 8)
    )
    return (
        f"Marketing campaign plan for: {goal}\n"
        "Channels: YouTube Shorts, Instagram, and a simple landing note.\n"
        "Offer angle: a useful free brief, not an income promise.\n"
        f"{days}\n"
        "The owner posts manually. No ads are purchased."
    )


def _sales(blob: str) -> str:
    goal = _goal_line(blob)
    sources = []
    if "SOURCES:" in blob:
        for line in blob.split("SOURCES:", 1)[1].splitlines():
            if line.startswith("["):
                sources.append(line.strip())
    listed = "\n".join(sources[:4]) or "- public communities related to the goal"
    return (
        f"Sales prospect notes for: {goal}\n"
        "DRAFT — NOT SENT.\n"
        "Public prospect types from search:\n"
        f"{listed}\n"
        "Draft 1: Hello, I publish source-checked notes on this topic. If useful, I can share a short brief. No obligation.\n"
        "Draft 2: I saw your public page about this niche. Would a one-page research summary be helpful?\n"
        "No private emails or phone numbers were collected.\n"
        "DRAFT — NOT SENT."
    )


def _automation(blob: str) -> str:
    goal = _goal_line(blob)
    name = ""
    cadence = "every day"
    for line in blob.splitlines():
        if line.startswith("SCHEDULE_NAME:"):
            name = line.split(":", 1)[1].strip()
        if line.startswith("CADENCE:"):
            cadence = line.split(":", 1)[1].strip()
    return (
        f"Automation plan for: {goal}\n"
        f"Saved schedule '{name}' to run {cadence}.\n"
        "The scheduler stores the recurring goal in SQLite. GitHub Actions or a PC process can tick it later."
    )


def _finance(blob: str) -> str:
    ledger = _extract_after(blob, "LEDGER:") or blob
    return ledger.strip() + "\nNote: totals come only from ledger rows entered by the owner."
