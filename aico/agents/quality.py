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
        "and completeness. Judge whether the output actually answers the GOAL: if the goal asks for "
        "specific items (for example 3 niches) and the output does not deliver them, the verdict is FAIL. "
        "Begin your reply with exactly two lines: 'VERDICT: PASS' or 'VERDICT: FAIL', then "
        "'SCORE: <0-100>'. Then give a short explanation."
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
            "Comment on accuracy, citations, banned claims, and completeness. "
            "First line: 'VERDICT: PASS' or 'VERDICT: FAIL'. Second line: 'SCORE: <0-100>'."
        )
        verdict = combine_with_model(verdict, llm_note)
        model_line = verdict["model_verdict"] or "no VERDICT line"
        if verdict["model_score"] is not None:
            model_line += f" (score {verdict['model_score']})"
        body = (
            f"Quality verdict: {verdict['verdict']}\n"
            f"Score: {verdict['score']}\n"
            f"Rule checks: {verdict['rule_verdict']} (score {verdict['rule_score']})\n"
            f"Model review: {model_line}\n"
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


_NEGATIONS = ("no", "not", "never", "avoid", "without", "don't", "do not", "cannot", "can't", "nor")


def _has_unnegated_claim(lowered: str, claim: str) -> bool:
    """True if the claim appears as a promise, not inside a warning like 'avoid guaranteed revenue'."""
    start = 0
    while True:
        idx = lowered.find(claim, start)
        if idx < 0:
            return False
        window = lowered[max(0, idx - 60) : idx]
        # Only look at the current sentence/clause.
        for sep in (".", "\n", ";", ":"):
            cut = window.rfind(sep)
            if cut >= 0:
                window = window[cut + 1 :]
        words = re.findall(r"[a-z']+", window)
        if not any(neg in words or neg in window for neg in _NEGATIONS):
            return True
        start = idx + len(claim)


def review_output(goal: str, output: str) -> dict:
    issues: list[str] = []
    retry_assignee = None
    text = output or ""
    lowered = text.lower()

    if len(text.strip()) < 40:
        issues.append("Completeness: pipeline output is missing or too short.")
        retry_assignee = retry_assignee or "research"

    for claim in BANNED_CLAIMS:
        if _has_unnegated_claim(lowered, claim):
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

    if "no relevant live sources found" in lowered or "search sources used: none" in lowered:
        issues.append("Sources: live search found no relevant sources.")
        retry_assignee = retry_assignee or "research"

    from aico.prospecting import is_prospect_goal, requested_count

    if is_prospect_goal(goal):
        want = requested_count(goal)
        section = lowered.split("verified prospects (from public search results):", 1)
        urls = set(re.findall(r"https?://[^\s)]+", section[1])) if len(section) == 2 else set()
        if len(section) < 2 or len(urls) < want:
            issues.append(
                f"Prospects: goal asks for {want} real named prospects, but research verified {len(urls)}."
            )
            retry_assignee = "research"
        if "[sales" in lowered and "not sent" not in lowered:
            issues.append("Sales drafts must say they were not sent.")
            retry_assignee = retry_assignee or "sales"

    score = max(0, 100 - 20 * len(issues))
    verdict = "pass" if not issues else "fail"
    return {
        "verdict": verdict,
        "score": score,
        "issues": issues,
        "retry_assignee": retry_assignee,
        "goal": goal,
    }


_MODEL_VERDICT_RE = re.compile(
    r"VERDICT\s*[:\-]\s*[*_\"'\x60]*\s*(PASS(?:ED)?|FAIL(?:ED)?|APPROVED|REJECTED)\b", re.IGNORECASE
)
_MODEL_SCORE_RE = re.compile(
    r"SCORE\s*[:\-]\s*[*_\"'\x60]*\s*(\d{1,3})(?:\.\d+)?\s*(?:/\s*(100|10))?", re.IGNORECASE
)


def parse_model_review(text: str) -> tuple[str | None, int | None]:
    """Read VERDICT: PASS/FAIL and SCORE: n from the model's review text."""
    verdict = None
    score = None
    match = _MODEL_VERDICT_RE.search(text or "")
    if match:
        word = match.group(1).lower()
        verdict = "pass" if word in {"pass", "passed", "approved"} else "fail"
    smatch = _MODEL_SCORE_RE.search(text or "")
    if smatch:
        value = int(smatch.group(1))
        if smatch.group(2) == "10":
            value *= 10
        score = max(0, min(100, value))
    return verdict, score


def combine_with_model(rule: dict, llm_note: str) -> dict:
    """Header verdict/score follow the model's review, and never hide a rule failure."""
    model_verdict, model_score = parse_model_review(llm_note)
    issues = list(rule["issues"])
    retry = rule["retry_assignee"]
    final = rule["verdict"]
    if model_verdict == "fail":
        final = "fail"
        issues.append("Model review: VERDICT FAIL.")
        retry = retry or "research"
    score = rule["score"]
    if model_score is not None:
        score = min(score, model_score) if rule["verdict"] == "fail" else model_score
    if final == "pass" and model_verdict is None and model_score is not None and model_score < 50:
        final = "fail"
        issues.append(f"Model review: low score {model_score}.")
        retry = retry or "research"
    if final == "fail" and score >= 100:
        score = 60
    return {
        **rule,
        "verdict": final,
        "score": score,
        "issues": issues,
        "retry_assignee": retry if final == "fail" else None,
        "rule_verdict": rule["verdict"],
        "rule_score": rule["score"],
        "model_verdict": model_verdict,
        "model_score": model_score,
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
