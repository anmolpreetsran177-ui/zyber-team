"""Simple per-project content calendar (Phase 4). Local SQLite, $0.

Entries are planning records only. Marking an entry 'delivered' is refused unless the project has an
approved final (approval gate), so the calendar can never be used to bypass final-delivery approval.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from aico.agency.clients import ensure_agency_tables, get_project
from aico.memory import MemoryStore, utcnow

CALENDAR_STATUSES = ("planned", "in_production", "in_review", "approved", "scheduled", "delivered", "cancelled")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS content_calendar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    scheduled_date TEXT NOT NULL,
    title TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    genre TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
"""


def ensure_calendar_table(memory: MemoryStore) -> None:
    ensure_agency_tables(memory)
    with memory._lock:
        memory._conn.executescript(_SCHEMA)
        memory._conn.commit()


def _valid_date(value: str) -> str:
    return date.fromisoformat(value.strip()).isoformat()


def add_calendar_entry(
    memory: MemoryStore,
    project_id: int,
    scheduled_date: str,
    title: str,
    *,
    platform: str = "",
    genre: str = "",
    notes: str = "",
) -> dict[str, Any]:
    ensure_calendar_table(memory)
    if get_project(memory, project_id) is None:
        raise ValueError(f"Project #{project_id} not found")
    if not title.strip():
        raise ValueError("Title is required")
    day = _valid_date(scheduled_date)
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            "INSERT INTO content_calendar(project_id, scheduled_date, title, platform, genre, status, notes, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?)",
            (project_id, day, title.strip(), platform.strip(), genre.strip(), notes.strip(), now, now),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM content_calendar WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def _project_final_approved(memory: MemoryStore, project_id: int) -> bool:
    # Only a recorded delivery (which record_delivery allows solely after an approved gate) counts.
    with memory._lock:
        row = memory._conn.execute(
            "SELECT COUNT(*) FROM delivery_history WHERE project_id = ?", (project_id,)
        ).fetchone()
    return bool(row and row[0])


def set_calendar_status(memory: MemoryStore, entry_id: int, status: str) -> dict[str, Any]:
    ensure_calendar_table(memory)
    status = status.strip().lower()
    if status not in CALENDAR_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Use one of: {', '.join(CALENDAR_STATUSES)}")
    with memory._lock:
        row = memory._conn.execute("SELECT * FROM content_calendar WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        raise ValueError(f"Calendar entry #{entry_id} not found")
    if status == "delivered" and not _project_final_approved(memory, int(row["project_id"])):
        raise PermissionError(
            f"Entry #{entry_id}: final delivery is approval-gated. Approve the final with /approve_final first."
        )
    with memory._lock:
        memory._conn.execute(
            "UPDATE content_calendar SET status = ?, updated_at = ? WHERE id = ?", (status, utcnow(), entry_id)
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM content_calendar WHERE id = ?", (entry_id,)).fetchone()
    return dict(row)


def list_calendar(
    memory: MemoryStore, *, project_id: int | None = None, include_done: bool = True
) -> list[dict[str, Any]]:
    ensure_calendar_table(memory)
    sql = "SELECT * FROM content_calendar"
    where: list[str] = []
    params: list[Any] = []
    if project_id is not None:
        where.append("project_id = ?")
        params.append(project_id)
    if not include_done:
        where.append("status NOT IN ('delivered', 'cancelled')")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY scheduled_date, id"
    with memory._lock:
        rows = memory._conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def format_calendar(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return "Content calendar is empty. Add one: /calendar add <project_id> <YYYY-MM-DD> <title> [| platform]"
    lines = ["Content calendar:"]
    for e in entries:
        extra = " · ".join(x for x in (e.get("platform") or "", e.get("genre") or "") if x)
        lines.append(
            f"#{e['id']} {e['scheduled_date']} · P{e['project_id']} · {e['title']} · [{e['status']}]"
            + (f" · {extra}" if extra else "")
        )
    return "\n".join(lines)
