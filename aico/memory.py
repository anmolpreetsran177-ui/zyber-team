"""SQLite shared memory: tasks, messages, key-value store, and FTS5 search."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aico.models import Message, Task
from aico.security import ValidationError, validate_memory_query

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL,
    assignee TEXT,
    parent_id INTEGER,
    result TEXT,
    error TEXT,
    retries INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(parent_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    task_id INTEGER,
    kind TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    goal TEXT NOT NULL,
    interval_seconds INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at TEXT,
    next_run_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    kind,
    ref_id,
    body
);

CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL,
    category TEXT NOT NULL,
    note TEXT NOT NULL,
    occurred_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class MemoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if self.path.parent and str(self.path.parent) not in {"", "."}:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _fts(self, kind: str, ref_id: int | str, body: str) -> None:
        self._conn.execute(
            "INSERT INTO memory_fts(kind, ref_id, body) VALUES (?, ?, ?)",
            (kind, str(ref_id), body),
        )

    def create_task(
        self,
        *,
        title: str,
        description: str,
        created_by: str,
        assignee: str | None = None,
        parent_id: int | None = None,
        status: str = "pending",
    ) -> Task:
        now = utcnow()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO tasks(title, description, status, assignee, parent_id, result, error, retries, created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, NULL, NULL, 0, ?, ?, ?)
                """,
                (title, description, status, assignee, parent_id, created_by, now, now),
            )
            task_id = int(cur.lastrowid)
            self._fts("task", task_id, f"{title}\n{description}")
            self._conn.commit()
        task = self.get_task(task_id)
        assert task is not None
        return task

    def get_task(self, task_id: int) -> Task | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _task(row) if row else None

    def list_tasks(self, limit: int = 30, status: str | None = None) -> list[Task]:
        sql = "SELECT * FROM tasks"
        args: list[Any] = []
        if status:
            sql += " WHERE status = ?"
            args.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [_task(row) for row in rows]

    def child_tasks(self, parent_id: int) -> list[Task]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks WHERE parent_id = ? ORDER BY id ASC",
                (parent_id,),
            ).fetchall()
        return [_task(row) for row in rows]

    def update_task(self, task_id: int, **fields: Any) -> Task:
        allowed = {"title", "description", "status", "assignee", "result", "error", "retries"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValidationError(f"Cannot update fields: {sorted(unknown)}")
        if not fields:
            task = self.get_task(task_id)
            if task is None:
                raise KeyError(task_id)
            return task
        fields = dict(fields)
        fields["updated_at"] = utcnow()
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = list(fields.values()) + [task_id]
        with self._lock:
            self._conn.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", values)
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                self._conn.rollback()
                raise KeyError(task_id)
            if "result" in fields and fields["result"]:
                self._fts("result", task_id, str(fields["result"]))
            self._conn.commit()
        return _task(row)

    def add_message(
        self,
        *,
        from_agent: str,
        to_agent: str,
        body: str,
        kind: str = "note",
        task_id: int | None = None,
    ) -> Message:
        now = utcnow()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO messages(from_agent, to_agent, task_id, kind, body, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (from_agent, to_agent, task_id, kind, body, now),
            )
            msg_id = int(cur.lastrowid)
            self._fts("message", msg_id, body)
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()
        return _message(row)

    def list_messages(self, limit: int = 40, task_id: int | None = None) -> list[Message]:
        if task_id is None:
            sql = "SELECT * FROM messages ORDER BY id DESC LIMIT ?"
            args: tuple[Any, ...] = (limit,)
        else:
            sql = "SELECT * FROM messages WHERE task_id = ? ORDER BY id ASC LIMIT ?"
            args = (task_id, limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        messages = [_message(row) for row in rows]
        if task_id is None:
            messages.reverse()
        return messages

    def kv_set(self, key: str, value: Any) -> None:
        if not key or len(key) > 200:
            raise ValidationError("Memory key must be 1-200 characters.")
        encoded = value if isinstance(value, str) else json.dumps(value, ensure_ascii=True)
        now = utcnow()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO kv(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, encoded, now),
            )
            self._fts("kv", key, f"{key}\n{encoded}")
            self._conn.commit()

    def kv_get(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def kv_list(self, limit: int = 30) -> list[tuple[str, str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value, updated_at FROM kv ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(str(r["key"]), str(r["value"]), str(r["updated_at"])) for r in rows]

    def search(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        cleaned = validate_memory_query(query)
        if not cleaned:
            return []
        # Quote tokens so FTS5 treats user text as terms, not operators.
        terms = " ".join(f'"{token}"' for token in cleaned.split() if token)
        with self._lock:
            try:
                rows = self._conn.execute(
                    """
                    SELECT kind, ref_id, body FROM memory_fts
                    WHERE memory_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (terms, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                like = f"%{cleaned}%"
                rows = self._conn.execute(
                    """
                    SELECT kind, ref_id, body FROM memory_fts
                    WHERE body LIKE ?
                    LIMIT ?
                    """,
                    (like, limit),
                ).fetchall()
        return [{"kind": str(r["kind"]), "ref_id": str(r["ref_id"]), "body": str(r["body"])} for r in rows]

    def upsert_schedule(
        self,
        *,
        name: str,
        goal: str,
        interval_seconds: int,
        enabled: bool = True,
        next_run_at: str | None = None,
    ) -> None:
        if interval_seconds < 60:
            raise ValidationError("Schedule interval must be at least 60 seconds.")
        now = utcnow()
        nxt = next_run_at or now
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO schedules(name, goal, interval_seconds, enabled, last_run_at, next_run_at)
                VALUES (?, ?, ?, ?, NULL, ?)
                ON CONFLICT(name) DO UPDATE SET
                    goal = excluded.goal,
                    interval_seconds = excluded.interval_seconds,
                    enabled = excluded.enabled
                """,
                (name, goal, interval_seconds, 1 if enabled else 0, nxt),
            )
            self._conn.commit()

    def due_schedules(self, now: str | None = None) -> list[sqlite3.Row]:
        stamp = now or utcnow()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM schedules
                WHERE enabled = 1 AND next_run_at <= ?
                ORDER BY id ASC
                """,
                (stamp,),
            ).fetchall()
        return list(rows)

    def mark_schedule_ran(self, schedule_id: int, interval_seconds: int) -> None:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        nxt = datetime.fromtimestamp(now.timestamp() + interval_seconds, tz=timezone.utc).replace(microsecond=0)
        with self._lock:
            self._conn.execute(
                "UPDATE schedules SET last_run_at = ?, next_run_at = ? WHERE id = ?",
                (now.isoformat(), nxt.isoformat(), schedule_id),
            )
            self._conn.commit()

    def list_schedules(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM schedules ORDER BY id ASC").fetchall()
        return [dict(row) for row in rows]

    def add_ledger_entry(
        self,
        *,
        kind: str,
        amount: float,
        category: str,
        note: str = "",
        currency: str = "INR",
        occurred_on: str | None = None,
    ) -> dict[str, Any]:
        kind = kind.strip().lower()
        if kind not in {"income", "expense"}:
            raise ValidationError("Ledger kind must be income or expense.")
        if amount <= 0:
            raise ValidationError("Amount must be greater than zero.")
        category = " ".join(category.split()) or "general"
        note = " ".join(note.split())
        currency = (currency or "INR").strip().upper()[:8]
        day = occurred_on or utcnow()[:10]
        now = utcnow()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO ledger(kind, amount, currency, category, note, occurred_on, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (kind, float(amount), currency, category, note, day, now),
            )
            entry_id = int(cur.lastrowid)
            self._fts("ledger", entry_id, f"{kind} {amount} {currency} {category} {note}")
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ledger WHERE id = ?", (entry_id,)).fetchone()
        return dict(row)

    def list_ledger(self, *, month: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = "SELECT * FROM ledger"
        args: list[Any] = []
        if month:
            sql += " WHERE occurred_on LIKE ?"
            args.append(f"{month}%")
        sql += " ORDER BY occurred_on DESC, id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [dict(row) for row in rows]

    def monthly_summary(self, month: str) -> dict[str, Any]:
        if len(month) != 7 or month[4] != "-":
            raise ValidationError("Month must look like YYYY-MM.")
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT kind, currency, SUM(amount) AS total, COUNT(*) AS n
                FROM ledger
                WHERE occurred_on LIKE ?
                GROUP BY kind, currency
                """,
                (f"{month}%",),
            ).fetchall()
        income = 0.0
        expense = 0.0
        currency = "INR"
        for row in rows:
            currency = str(row["currency"] or currency)
            if row["kind"] == "income":
                income += float(row["total"] or 0)
            elif row["kind"] == "expense":
                expense += float(row["total"] or 0)
        return {
            "month": month,
            "currency": currency,
            "income": round(income, 2),
            "expense": round(expense, 2),
            "net": round(income - expense, 2),
            "entries": self.list_ledger(month=month, limit=100),
        }

    def counts(self) -> dict[str, int]:
        with self._lock:
            tasks = self._conn.execute("SELECT COUNT(*) AS n FROM tasks").fetchone()["n"]
            messages = self._conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"]
            kv = self._conn.execute("SELECT COUNT(*) AS n FROM kv").fetchone()["n"]
            open_tasks = self._conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE status NOT IN ('done', 'failed', 'cancelled')"
            ).fetchone()["n"]
        return {
            "tasks": int(tasks),
            "messages": int(messages),
            "memory_keys": int(kv),
            "open_tasks": int(open_tasks),
        }


def _task(row: sqlite3.Row) -> Task:
    return Task(
        id=int(row["id"]),
        title=str(row["title"]),
        description=str(row["description"]),
        status=str(row["status"]),
        assignee=row["assignee"],
        parent_id=row["parent_id"],
        result=row["result"],
        error=row["error"],
        retries=int(row["retries"]),
        created_by=str(row["created_by"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=int(row["id"]),
        from_agent=str(row["from_agent"]),
        to_agent=str(row["to_agent"]),
        task_id=row["task_id"],
        kind=str(row["kind"]),
        body=str(row["body"]),
        created_at=str(row["created_at"]),
    )
