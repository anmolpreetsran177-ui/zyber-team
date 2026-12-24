"""Quality Bot: rubric review that can send work back for a retry."""

from __future__ import annotations

import json
import re

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Task

BANNED_CLAIMS = (
    "guaranteed income",
    "guaranteed profit",
    "guaranteed revenue",
    "get rich quick",
    "risk-free",
    "risk free",
    "100% profit",
    "no risk",
    "cure cancer",
)


class QualityAgent(Agent):
    role = "quality"
    instructions = (
        "You are the Quality Bot. Review other bots against accuracy, citations, banned claims, "
        "and completeness. Reply with a short verdict."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        context = sibling_results(self.memory, task)
        verdict = review_output(goal, context)
        llm_note = self.ask(
            "TASK: QUALITY_REVIEW\n"
            f"GOAL: {goal}\n"
            "OUTPUT:\n"
            f"{context or 'No output was available.'}\n"
            f"DETERMINISTIC_VERDICT: {verdict['verdict']}\n"
            "Comment on accuracy, citations, banned claims, and completeness."
        )
        body = (
            f"Quality verdict: {verdict['verdict']}\n"
            f"Score: {verdict['score']}\n"
            f"Retry assignee: {verdict['retry_assignee'] or 'none'}\n"
            "Issues:\n"
            + ("\n".join(f"- {item}" for item in verdict["issues"]) or "- none")
            + "\n\n"
            + llm_note
        )
        self.memory.kv_set(f"quality:{task.id}:verdict", verdict)
        self.memory.kv_set("latest_quality", body)
        self.bus.complete(task.id, self.role, body, notify="manager")
        return AgentResult(ok=verdict["verdict"] == "pass", summary=body, data=verdict)


def review_output(goal: str, output: str) -> dict:
    issues: list[str] = []
    retry_assignee = None
    text = output or ""
    lowered = text.lower()

    if len(text.strip()) < 40:
        issues.append("Completeness: pipeline output is missing or too short.")
        retry_assignee = retry_assignee or "research"

    for claim in BANNED_CLAIMS:
        if claim in lowered:
            issues.append(f"Banned claim: '{claim}'.")
            retry_assignee = retry_assignee or _guess_assignee(text, claim)

    if "[research" in lowered and "citations:" not in lowered and "http" not in lowered:
        issues.append("Citations: research output has no citations or URLs.")
        retry_assignee = "research"

    if "[sales" in lowered and "not sent" not in lowered:
        issues.append("Sales drafts must say they were not sent.")
        retry_assignee = "sales"

    if "[content" in lowered and "draft" not in lowered:
        issues.append("Completeness: content output should be marked as a draft.")
        retry_assignee = retry_assignee or "content"

    score = max(0, 100 - 20 * len(issues))
    verdict = "pass" if not issues else "fail"
    return {
        "verdict": verdict,
        "score": score,
        "issues": issues,
        "retry_assignee": retry_assignee,
        "goal": goal,
    }


def parse_quality_result(text: str) -> dict:
    verdict = "fail" if "quality verdict: fail" in text.lower() else "pass"
    retry = None
    match = re.search(r"Retry assignee:\s*(\w+)", text)
    if match and match.group(1).lower() != "none":
        retry = match.group(1).lower()
    return {"verdict": verdict, "retry_assignee": retry}


def _guess_assignee(text: str, claim: str) -> str:
    lowered = text.lower()
    idx = lowered.find(claim)
    window = lowered[max(0, idx - 400) : idx]
    for role in ("sales", "content", "marketing", "business", "research"):
        if f"[{role}" in window:
            return role
    return "research"


def verdict_json(verdict: dict) -> str:
    return json.dumps(verdict, ensure_ascii=True)
