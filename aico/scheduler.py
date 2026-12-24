"""Recurring goals stored in shared memory."""

from __future__ import annotations

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.security import validate_goal

log = get_logger("aico.scheduler")

DEFAULT_SCHEDULE_NAME = "daily-trend-research"
DEFAULT_SCHEDULE_GOAL = "Research 3 current market or content trends relevant to a small online business in India."
DEFAULT_INTERVAL_SECONDS = 24 * 60 * 60


def ensure_default_schedule(memory: MemoryStore) -> None:
    existing = {row["name"] for row in memory.list_schedules()}
    if DEFAULT_SCHEDULE_NAME not in existing:
        memory.upsert_schedule(
            name=DEFAULT_SCHEDULE_NAME,
            goal=DEFAULT_SCHEDULE_GOAL,
            interval_seconds=DEFAULT_INTERVAL_SECONDS,
            enabled=True,
        )


def add_schedule(memory: MemoryStore, name: str, goal: str, interval_seconds: int) -> None:
    memory.upsert_schedule(
        name=name,
        goal=validate_goal(goal),
        interval_seconds=interval_seconds,
        enabled=True,
    )


def tick(company) -> list[str]:
    ensure_default_schedule(company.memory)
    ran: list[str] = []
    for row in company.memory.due_schedules():
        goal = str(row["goal"])
        name = str(row["name"])
        log.info("running schedule %s", name)
        report = company.run_goal(goal, created_by="scheduler")
        company.memory.mark_schedule_ran(int(row["id"]), int(row["interval_seconds"]))
        company.memory.kv_set(f"schedule:{name}:last_summary", report.summary)
        ran.append(name)
    return ran
