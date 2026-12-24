"""Manager Bot: chooses bots, assigns work, and reviews the pipeline."""

from __future__ import annotations

import json

from aico.agents.base import Agent
from aico.logutil import get_logger
from aico.models import AgentResult, Task
from aico.routing import PIPELINE_ORDER, plan_from_goal

log = get_logger("aico.manager")


class ManagerAgent(Agent):
    role = "manager"
    instructions = (
        "You are the Manager Bot of Zyber Team. "
        "Choose which specialist bots a goal needs and keep the pipeline in order: "
        "research, business, content, marketing, sales, automation, finance, quality. "
        "Reply with JSON only when asked to plan."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        plan = self._plan(task.description)
        children: list[Task] = []
        for item in plan:
            child = self.bus.assign(
                from_agent=self.role,
                to_agent=item["assignee"],
                title=item["title"][:120],
                description=item["description"],
                parent_id=task.id,
            )
            children.append(child)
        self.memory.kv_set(
            f"goal:{task.id}:plan",
            json.dumps([{"id": c.id, "assignee": c.assignee, "title": c.title} for c in children]),
        )
        summary = f"Planned {len(children)} subtask(s) for goal {task.id}."
        return AgentResult(ok=True, summary=summary, data={"children": [c.id for c in children]})

    def review(self, task: Task) -> AgentResult:
        children = self.memory.child_tasks(task.id)
        reports = []
        for child in children:
            reports.append(
                f"Subtask {child.id} [{child.assignee}] status={child.status}\n{child.result or child.error or ''}"
            )
        prompt = (
            "TASK: MANAGER_REVIEW\n"
            f"GOAL: {task.description}\n"
            "PIPELINE_RESULT:\n"
            + "\n\n".join(reports)
        )
        review = self.ask(prompt)
        self.bus.complete(task.id, self.role, review, notify="human")
        self.memory.kv_set("latest_summary", review)
        self.remember("last_goal", task.description)
        return AgentResult(ok=True, summary=review, data={"children": [c.id for c in children]})

    def _plan(self, goal: str) -> list[dict[str, str]]:
        raw = self.ask(
            "TASK: MANAGER_PLAN\n"
            f"GOAL: {goal}\n"
            "Return JSON: {\"subtasks\": [{\"assignee\": \"research\", \"title\": \"...\", \"description\": \"...\"}]}"
        )
        parsed = _parse_plan(raw)
        routed = plan_from_goal(goal)
        if not parsed:
            log.warning("manager plan was not valid JSON; using keyword routing")
            return routed
        by_role = {item["assignee"]: item for item in parsed if item["assignee"] in PIPELINE_ORDER}
        for item in routed:
            by_role.setdefault(item["assignee"], item)
        by_role.setdefault(
            "quality",
            {"assignee": "quality", "title": "Review the pipeline output before delivery", "description": goal},
        )
        plan = []
        for role in PIPELINE_ORDER:
            if role not in by_role:
                continue
            item = dict(by_role[role])
            if item["description"].startswith(goal) and "Return JSON" in item["description"]:
                item["description"] = goal
            if not item["description"]:
                item["description"] = goal
            plan.append(item)
        return plan or routed


def _parse_plan(raw: str) -> list[dict[str, str]]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0:
        return []
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    items = data.get("subtasks") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    plan: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        description = str(item.get("description") or "").strip()
        assignee = str(item.get("assignee") or "").strip().lower()
        if not description or not assignee:
            continue
        plan.append(
            {
                "assignee": assignee,
                "title": str(item.get("title") or "Subtask").strip() or "Subtask",
                "description": description,
            }
        )
    return plan
