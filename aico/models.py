"""Shared data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


TASK_STATUSES = ("pending", "assigned", "running", "done", "failed", "cancelled")


@dataclass
class Task:
    id: int
    title: str
    description: str
    status: str
    assignee: str | None
    parent_id: int | None
    result: str | None
    error: str | None
    retries: int
    created_by: str
    created_at: str
    updated_at: str


@dataclass
class Message:
    id: int
    from_agent: str
    to_agent: str
    task_id: int | None
    kind: str
    body: str
    created_at: str


@dataclass
class Source:
    title: str
    url: str
    snippet: str
    origin: str


@dataclass
class AgentResult:
    ok: bool
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
