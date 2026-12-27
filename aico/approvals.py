"""Human-in-the-loop approval gates for irreversible external actions.

Mandatory gated categories:
- money: payments, invoices, contracts, purchases
- external_communication: outreach emails, DMs, client messages
- account_access: OAuth, logins, credentials, platform integrations
- publishing: uploading or posting to YouTube, Instagram, TikTok, Facebook, etc.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from aico.memory import MemoryStore, utcnow

APPROVAL_CATEGORIES = (
    "money",
    "external_communication",
    "account_access",
    "publishing",
)

_APPROVALS_SCHEMA = """
CREATE TABLE IF NOT EXISTS approval_gates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    action_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT,
    decision_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class ApprovalRequiredError(PermissionError):
    """Raised when code attempts a gated external action without explicit owner approval."""


@dataclass
class ApprovalRequest:
    id: int
    category: str
    action_type: str
    summary: str
    requested_by: str
    payload: dict[str, Any]
    status: str
    decided_by: str | None
    decision_note: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def ensure_approvals_table(memory: MemoryStore) -> None:
    with memory._lock:
        memory._conn.executescript(_APPROVALS_SCHEMA)
        memory._conn.commit()


def _row_to_approval(row: Any) -> ApprovalRequest:
    return ApprovalRequest(
        id=int(row["id"]),
        category=str(row["category"]),
        action_type=str(row["action_type"]),
        summary=str(row["summary"]),
        requested_by=str(row["requested_by"]),
        payload=json.loads(row["payload_json"] or "{}"),
        status=str(row["status"]),
        decided_by=row["decided_by"],
        decision_note=row["decision_note"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def request_approval(
    memory: MemoryStore,
    *,
    category: str,
    action_type: str,
    summary: str,
    requested_by: str,
    payload: dict[str, Any] | None = None,
) -> ApprovalRequest:
    if category not in APPROVAL_CATEGORIES:
        raise ValueError(f"Invalid approval category '{category}'. Must be one of {APPROVAL_CATEGORIES}.")
    ensure_approvals_table(memory)
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO approval_gates(category, action_type, summary, requested_by, payload_json, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (category, action_type, summary.strip(), requested_by, json.dumps(payload or {}), now, now),
        )
        aid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM approval_gates WHERE id = ?", (aid,)).fetchone()
    return _row_to_approval(row)


def list_approvals(memory: MemoryStore, *, status: str | None = None, limit: int = 50) -> list[ApprovalRequest]:
    ensure_approvals_table(memory)
    with memory._lock:
        if status:
            rows = memory._conn.execute(
                "SELECT * FROM approval_gates WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = memory._conn.execute(
                "SELECT * FROM approval_gates ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_row_to_approval(r) for r in rows]


def get_approval(memory: MemoryStore, approval_id: int) -> ApprovalRequest | None:
    ensure_approvals_table(memory)
    with memory._lock:
        row = memory._conn.execute("SELECT * FROM approval_gates WHERE id = ?", (approval_id,)).fetchone()
    return _row_to_approval(row) if row else None


def resolve_approval(
    memory: MemoryStore,
    approval_id: int,
    *,
    decision: str,
    decided_by: str = "owner",
    note: str = "",
) -> ApprovalRequest:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")
    ensure_approvals_table(memory)
    now = utcnow()
    with memory._lock:
        memory._conn.execute(
            """
            UPDATE approval_gates
            SET status = ?, decided_by = ?, decision_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (decision, decided_by, note, now, approval_id),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM approval_gates WHERE id = ?", (approval_id,)).fetchone()
    if not row:
        raise KeyError(f"Approval #{approval_id} not found")
    return _row_to_approval(row)


def require_approved(memory: MemoryStore, approval_id: int) -> ApprovalRequest:
    """Enforce that a gated action has been explicitly approved by the owner."""
    req = get_approval(memory, approval_id)
    if req is None:
        raise ApprovalRequiredError(f"Approval #{approval_id} does not exist.")
    if req.status != "approved":
        raise ApprovalRequiredError(
            f"Action '{req.action_type}' ({req.category}) is blocked: approval #{req.id} status is '{req.status}'."
        )
    return req
