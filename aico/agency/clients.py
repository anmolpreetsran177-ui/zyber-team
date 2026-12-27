"""Client onboarding, 9-stage project tracking, revision loop, delivery packaging, reporting, and dashboard JSON export."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aico.approvals import ApprovalRequiredError, get_approval, list_approvals
from aico.memory import MemoryStore, utcnow

PROJECT_STATUSES = (
    "brief",
    "research",
    "strategy",
    "scripts",
    "production",
    "qa",
    "awaiting_approval",
    "revisions",
    "delivered",
)

SERVICE_PACKAGES = (
    "starter_shorts",
    "growth_clips",
    "longform_doc",
    "ad_promo",
    "branded_content",
    "social_mgmt",
    "custom",
)

_AGENCY_SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    industry TEXT NOT NULL,
    target_audience TEXT NOT NULL,
    platforms_json TEXT NOT NULL,
    brand_tone TEXT NOT NULL,
    package TEXT NOT NULL,
    contact_handle TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    service_type TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL DEFAULT '9:16',
    status TEXT NOT NULL DEFAULT 'brief',
    deliverables_target INTEGER NOT NULL DEFAULT 1,
    revision_count INTEGER NOT NULL DEFAULT 0,
    due_date TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    delivery_path TEXT NOT NULL DEFAULT '',
    qc_technical_score INTEGER,
    qc_creative_score INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(client_id) REFERENCES clients(id)
);

CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    round_num INTEGER NOT NULL,
    feedback TEXT NOT NULL,
    requested_by TEXT NOT NULL DEFAULT 'client',
    status TEXT NOT NULL DEFAULT 'open',
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS performance_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    period_label TEXT NOT NULL DEFAULT '',
    views INTEGER NOT NULL DEFAULT 0,
    impressions INTEGER NOT NULL DEFAULT 0,
    clicks INTEGER NOT NULL DEFAULT 0,
    avg_watch_sec REAL NOT NULL DEFAULT 0.0,
    retention_pct REAL NOT NULL DEFAULT 0.0,
    conversions INTEGER NOT NULL DEFAULT 0,
    recorded_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS client_brand_profiles (
    client_id INTEGER PRIMARY KEY,
    primary_color TEXT NOT NULL DEFAULT '#1C1410',
    accent_color TEXT NOT NULL DEFAULT '#D9822B',
    bg_color TEXT NOT NULL DEFAULT '#120D0A',
    text_color TEXT NOT NULL DEFAULT '#F8F4EE',
    font_family TEXT NOT NULL DEFAULT 'DejaVuSans-Bold',
    logo_path TEXT NOT NULL DEFAULT '',
    tagline TEXT NOT NULL DEFAULT '',
    cta_text TEXT NOT NULL DEFAULT 'Order Fresh Today',
    updated_at TEXT NOT NULL,
    FOREIGN KEY(client_id) REFERENCES clients(id)
);

CREATE TABLE IF NOT EXISTS project_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'video',
    file_path TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    fps REAL NOT NULL DEFAULT 0.0,
    license_label TEXT NOT NULL DEFAULT 'client-supplied',
    author TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    source_notes TEXT NOT NULL DEFAULT '',
    uploaded_by TEXT NOT NULL DEFAULT 'owner',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS project_scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    script_text TEXT NOT NULL,
    uploaded_by TEXT NOT NULL DEFAULT 'owner',
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS delivery_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    approval_id INTEGER NOT NULL,
    file_path TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    delivery_method TEXT NOT NULL DEFAULT 'telegram',
    delivery_ref TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    delivered_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
"""


@dataclass
class ClientBrief:
    name: str
    industry: str
    target_audience: str = "General digital audience"
    platforms: list[str] = field(default_factory=lambda: ["youtube_shorts"])
    brand_tone: str = "clear, authoritative, engaging"
    package: str = "starter_shorts"
    contact_handle: str = ""
    notes: str = ""
    is_demo: bool = False

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("Client name is required.")
        if not self.industry.strip():
            raise ValueError("Client industry is required.")
        if self.package not in SERVICE_PACKAGES:
            raise ValueError(f"Unknown package '{self.package}'. Valid: {SERVICE_PACKAGES}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def ensure_agency_tables(memory: MemoryStore) -> None:
    with memory._lock:
        memory._conn.executescript(_AGENCY_SCHEMA)
        memory._conn.commit()


def onboard_client(memory: MemoryStore, brief: ClientBrief) -> dict[str, Any]:
    brief.validate()
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO clients(name, industry, target_audience, platforms_json, brand_tone, package, contact_handle, notes, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                brief.name.strip(),
                brief.industry.strip(),
                brief.target_audience.strip(),
                json.dumps(brief.platforms),
                brief.brand_tone.strip(),
                brief.package,
                brief.contact_handle.strip(),
                brief.notes.strip(),
                1 if brief.is_demo else 0,
                now,
            ),
        )
        cid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM clients WHERE id = ?", (cid,)).fetchone()
    return _client_dict(row)


def _client_dict(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": str(row["name"]),
        "industry": str(row["industry"]),
        "target_audience": str(row["target_audience"]),
        "platforms": json.loads(row["platforms_json"] or "[]"),
        "brand_tone": str(row["brand_tone"]),
        "package": str(row["package"]),
        "contact_handle": str(row["contact_handle"]),
        "notes": str(row["notes"]),
        "is_demo": bool(row["is_demo"]),
        "created_at": str(row["created_at"]),
    }


def _project_dict(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "client_id": int(row["client_id"]),
        "title": str(row["title"]),
        "service_type": str(row["service_type"]),
        "aspect_ratio": str(row["aspect_ratio"]),
        "status": str(row["status"]),
        "deliverables_target": int(row["deliverables_target"]),
        "revision_count": int(row["revision_count"]),
        "due_date": str(row["due_date"]),
        "notes": str(row["notes"]),
        "delivery_path": str(row["delivery_path"]),
        "qc_technical_score": row["qc_technical_score"],
        "qc_creative_score": row["qc_creative_score"],
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_clients(memory: MemoryStore) -> list[dict[str, Any]]:
    ensure_agency_tables(memory)
    with memory._lock:
        rows = memory._conn.execute("SELECT * FROM clients ORDER BY id DESC").fetchall()
    return [_client_dict(r) for r in rows]


def create_project(
    memory: MemoryStore,
    *,
    client_id: int,
    title: str,
    service_type: str = "starter_shorts",
    aspect_ratio: str = "9:16",
    deliverables_target: int = 1,
    due_date: str = "",
    notes: str = "",
) -> dict[str, Any]:
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO projects(client_id, title, service_type, aspect_ratio, status, deliverables_target, revision_count, due_date, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'brief', ?, 0, ?, ?, ?, ?)
            """,
            (client_id, title.strip(), service_type, aspect_ratio, max(1, deliverables_target), due_date, notes, now, now),
        )
        pid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
    return _project_dict(row)


def list_projects(memory: MemoryStore, *, status: str | None = None) -> list[dict[str, Any]]:
    ensure_agency_tables(memory)
    with memory._lock:
        if status:
            rows = memory._conn.execute("SELECT * FROM projects WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
        else:
            rows = memory._conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
    return [_project_dict(r) for r in rows]


def get_project(memory: MemoryStore, project_id: int) -> dict[str, Any] | None:
    ensure_agency_tables(memory)
    with memory._lock:
        row = memory._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project_dict(row) if row else None


def advance_project_status(
    memory: MemoryStore,
    project_id: int,
    new_status: str,
    *,
    note: str = "",
    qc_technical_score: int | None = None,
    qc_creative_score: int | None = None,
    delivery_path: str | None = None,
) -> dict[str, Any]:
    if new_status not in PROJECT_STATUSES:
        raise ValueError(f"Invalid project status '{new_status}'. Valid: {PROJECT_STATUSES}")
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        existing = memory._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not existing:
            raise KeyError(f"Project #{project_id} not found")
        merged_note = existing["notes"]
        if note.strip():
            merged_note = f"{merged_note}\n[{now}] {new_status}: {note.strip()}".strip()
        memory._conn.execute(
            """
            UPDATE projects
            SET status = ?,
                notes = ?,
                qc_technical_score = COALESCE(?, qc_technical_score),
                qc_creative_score = COALESCE(?, qc_creative_score),
                delivery_path = COALESCE(?, delivery_path),
                updated_at = ?
            WHERE id = ?
            """,
            (new_status, merged_note, qc_technical_score, qc_creative_score, delivery_path, now, project_id),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project_dict(row)


def add_revision_request(
    memory: MemoryStore,
    project_id: int,
    feedback: str,
    *,
    requested_by: str = "client",
) -> dict[str, Any]:
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        proj = memory._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise KeyError(f"Project #{project_id} not found")
        round_num = int(proj["revision_count"]) + 1
        cur = memory._conn.execute(
            """
            INSERT INTO revisions(project_id, round_num, feedback, requested_by, status, created_at)
            VALUES (?, ?, ?, ?, 'open', ?)
            """,
            (project_id, round_num, feedback.strip(), requested_by, now),
        )
        rid = int(cur.lastrowid)
        memory._conn.execute(
            "UPDATE projects SET status = 'revisions', revision_count = ?, updated_at = ? WHERE id = ?",
            (round_num, now, project_id),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM revisions WHERE id = ?", (rid,)).fetchone()
    return dict(row)


def resolve_revision(memory: MemoryStore, revision_id: int, resolution_note: str) -> dict[str, Any]:
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        memory._conn.execute(
            "UPDATE revisions SET status = 'resolved', resolution_note = ?, resolved_at = ? WHERE id = ?",
            (resolution_note.strip(), now, revision_id),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM revisions WHERE id = ?", (revision_id,)).fetchone()
    if not row:
        raise KeyError(f"Revision #{revision_id} not found")
    return dict(row)


def record_performance_metric(
    memory: MemoryStore,
    project_id: int,
    *,
    platform: str,
    views: int,
    impressions: int = 0,
    clicks: int = 0,
    avg_watch_sec: float = 0.0,
    retention_pct: float = 0.0,
    conversions: int = 0,
    period_label: str = "",
) -> dict[str, Any]:
    ensure_agency_tables(memory)
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO performance_metrics(project_id, platform, period_label, views, impressions, clicks, avg_watch_sec, retention_pct, conversions, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (project_id, platform.strip(), period_label.strip(), views, impressions, clicks, avg_watch_sec, retention_pct, conversions, now),
        )
        mid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM performance_metrics WHERE id = ?", (mid,)).fetchone()
    return dict(row)


def generate_client_performance_report(memory: MemoryStore, project_id: int) -> dict[str, Any]:
    """Generate a real-data-only performance report for a project. Never fabricates metrics."""
    ensure_agency_tables(memory)
    proj = get_project(memory, project_id)
    if not proj:
        raise KeyError(f"Project #{project_id} not found")
    with memory._lock:
        rows = memory._conn.execute(
            "SELECT * FROM performance_metrics WHERE project_id = ? ORDER BY id ASC",
            (project_id,),
        ).fetchall()
    if not rows:
        return {
            "project_id": project_id,
            "project_title": proj["title"],
            "status": "no_data",
            "note": "No real performance metrics have been recorded for this project yet.",
            "entries": [],
        }

    total_views = sum(int(r["views"]) for r in rows)
    total_impressions = sum(int(r["impressions"]) for r in rows)
    total_clicks = sum(int(r["clicks"]) for r in rows)
    total_conversions = sum(int(r["conversions"]) for r in rows)
    avg_retention = round(sum(float(r["retention_pct"]) for r in rows) / len(rows), 2)
    avg_watch = round(sum(float(r["avg_watch_sec"]) for r in rows) / len(rows), 2)
    ctr_pct = round((total_clicks / total_impressions) * 100.0, 2) if total_impressions > 0 else None

    recommendations: list[str] = []
    if ctr_pct is not None and ctr_pct < 3.5:
        recommendations.append("Test stronger first-frame visual contrast and shorter 4-6 word title hooks to lift CTR.")
    if avg_retention < 45.0:
        recommendations.append("Tighten the opening 3-second hook and cut slower transitions to improve retention.")
    if not recommendations:
        recommendations.append("Current retention and CTR are healthy; scale the winning hook angle into a 3-part series.")

    return {
        "project_id": project_id,
        "project_title": proj["title"],
        "status": "ok",
        "records_count": len(rows),
        "totals": {
            "views": total_views,
            "impressions": total_impressions,
            "clicks": total_clicks,
            "ctr_pct": ctr_pct,
            "avg_watch_sec": avg_watch,
            "avg_retention_pct": avg_retention,
            "conversions": total_conversions,
        },
        "recommendations": recommendations,
        "entries": [dict(r) for r in rows],
    }


def package_delivery(
    project: dict[str, Any],
    *,
    mp4_path: Path,
    output_dir: Path,
    captions_path: Path | None = None,
    credits_json_path: Path | None = None,
    qc_json_path: Path | None = None,
    publish_schedule: list[dict[str, Any]] | None = None,
) -> Path:
    """Create a commercial client delivery bundle: MP4 + captions + credits + QC + publishing schedule draft."""
    output_dir.mkdir(parents=True, exist_ok=True)
    files_included: list[str] = []

    if mp4_path.is_file():
        dst = output_dir / mp4_path.name
        if mp4_path.resolve() != dst.resolve():
            shutil.copy2(mp4_path, dst)
        files_included.append(dst.name)

    if captions_path and captions_path.is_file():
        dst = output_dir / captions_path.name
        if captions_path.resolve() != dst.resolve():
            shutil.copy2(captions_path, dst)
        files_included.append(dst.name)

    if credits_json_path and credits_json_path.is_file():
        dst = output_dir / "credits.json"
        if credits_json_path.resolve() != dst.resolve():
            shutil.copy2(credits_json_path, dst)
        files_included.append("credits.json")

    if qc_json_path and qc_json_path.is_file():
        dst = output_dir / "qc_report.json"
        if qc_json_path.resolve() != dst.resolve():
            shutil.copy2(qc_json_path, dst)
        files_included.append("qc_report.json")

    schedule = publish_schedule or [
        {
            "platform": "YouTube Shorts / Reels / TikTok",
            "recommended_window": "Tue/Thu/Sat 18:30 IST (09:00 EST)",
            "status": "draft_awaiting_approval",
            "approval_required": True,
        }
    ]
    sched_path = output_dir / "publishing_schedule.json"
    sched_path.write_text(json.dumps({"approval_required": True, "schedule": schedule}, indent=2), encoding="utf-8")
    files_included.append(sched_path.name)

    manifest = {
        "project_id": project.get("id"),
        "title": project.get("title"),
        "service_type": project.get("service_type"),
        "aspect_ratio": project.get("aspect_ratio"),
        "packaged_at": utcnow(),
        "files": files_included,
        "published": False,
        "approval_required_before_publish": True,
    }
    manifest_path = output_dir / "DELIVERY_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def export_dashboard_json(
    memory: MemoryStore,
    output_path: Path,
    *,
    include_demo_if_empty: bool = True,
) -> Path:
    """Export a secret-free static JSON snapshot for the GitHub Pages client dashboard."""
    ensure_agency_tables(memory)
    clients = list_clients(memory)
    projects = list_projects(memory)
    approvals = list_approvals(memory, limit=50)

    is_demo_export = False
    if not projects and include_demo_if_empty:
        is_demo_export = True
        clients = [
            {
                "id": 1,
                "name": "Apex Coffee Roasters (DEMO BRAND)",
                "industry": "Specialty Coffee E-Commerce",
                "platforms": ["youtube_shorts", "instagram_reels", "tiktok"],
                "package": "ad_promo",
                "is_demo": True,
            },
            {
                "id": 2,
                "name": "Maritime History Desk (DEMO)",
                "industry": "Educational Documentary Media",
                "platforms": ["youtube_shorts", "youtube_longform"],
                "package": "starter_shorts",
                "is_demo": True,
            },
            {
                "id": 3,
                "name": "Founders Audio Digest (DEMO)",
                "industry": "B2B Podcasting",
                "platforms": ["youtube_shorts", "instagram_reels"],
                "package": "growth_clips",
                "is_demo": True,
            },
        ]
        projects = [
            {
                "id": 101,
                "client_id": 2,
                "title": "The Unsolved Mystery of the Mary Celeste (1872)",
                "service_type": "starter_shorts",
                "aspect_ratio": "9:16",
                "status": "awaiting_approval",
                "revision_count": 0,
                "is_demo": True,
            },
            {
                "id": 102,
                "client_id": 1,
                "title": "Apex Coffee Roasters — Cold Brew Launch Promo (DEMO)",
                "service_type": "ad_promo",
                "aspect_ratio": "9:16",
                "status": "awaiting_approval",
                "revision_count": 0,
                "is_demo": True,
            },
            {
                "id": 103,
                "client_id": 3,
                "title": "Public-Domain Podcast Vertical Clip Sample (DEMO)",
                "service_type": "growth_clips",
                "aspect_ratio": "9:16",
                "status": "delivered",
                "revision_count": 0,
                "is_demo": True,
            },
        ]

    # Strip any contact handles so exported JSON never leaks private data
    safe_clients = [
        {
            "id": c["id"],
            "name": c["name"],
            "industry": c["industry"],
            "platforms": c["platforms"],
            "package": c["package"],
            "is_demo": c.get("is_demo", False),
        }
        for c in clients
    ]

    payload = {
        "generated_at": utcnow(),
        "demo_notice": "Clearly labeled DEMO DATA — no real client accounts or private credentials are exposed." if is_demo_export else "Live agency snapshot (contact handles redacted).",
        "is_demo_export": is_demo_export,
        "pipeline_statuses": list(PROJECT_STATUSES),
        "clients": safe_clients,
        "projects": projects,
        "approvals_summary": {
            "pending": sum(1 for a in approvals if a.status == "pending"),
            "approved": sum(1 for a in approvals if a.status == "approved"),
            "rejected": sum(1 for a in approvals if a.status == "rejected"),
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path


def _ensure_brand_name_column(memory: MemoryStore) -> None:
    with memory._lock:
        cols = [r[1] for r in memory._conn.execute("PRAGMA table_info(client_brand_profiles)").fetchall()]
        if "brand_name" not in cols:
            memory._conn.execute("ALTER TABLE client_brand_profiles ADD COLUMN brand_name TEXT NOT NULL DEFAULT ''")
            memory._conn.commit()


def set_brand_profile(
    memory: MemoryStore,
    client_id: int,
    *,
    primary_color: str = "#1C1410",
    accent_color: str = "#D9822B",
    bg_color: str = "#120D0A",
    text_color: str = "#F8F4EE",
    font_family: str = "DejaVuSans-Bold",
    logo_path: str = "",
    tagline: str = "",
    cta_text: str = "Order Fresh Today",
    brand_name: str = "",
) -> dict[str, Any]:
    """Create or update a client's visual brand profile."""
    ensure_agency_tables(memory)
    _ensure_brand_name_column(memory)
    now = utcnow()
    with memory._lock:
        memory._conn.execute(
            """
            INSERT INTO client_brand_profiles(
                client_id, primary_color, accent_color, bg_color, text_color,
                font_family, logo_path, tagline, cta_text, brand_name, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(client_id) DO UPDATE SET
                primary_color=excluded.primary_color,
                accent_color=excluded.accent_color,
                bg_color=excluded.bg_color,
                text_color=excluded.text_color,
                font_family=excluded.font_family,
                logo_path=excluded.logo_path,
                tagline=excluded.tagline,
                cta_text=excluded.cta_text,
                brand_name=CASE WHEN excluded.brand_name != '' THEN excluded.brand_name ELSE client_brand_profiles.brand_name END,
                updated_at=excluded.updated_at
            """,
            (
                client_id,
                primary_color.strip(),
                accent_color.strip(),
                bg_color.strip(),
                text_color.strip(),
                font_family.strip(),
                logo_path.strip(),
                tagline.strip(),
                cta_text.strip(),
                brand_name.strip(),
                now,
            ),
        )
        memory._conn.commit()
        row = memory._conn.execute(
            "SELECT * FROM client_brand_profiles WHERE client_id = ?", (client_id,)
        ).fetchone()
    return dict(row)


def get_brand_profile(memory: MemoryStore, client_id: int) -> dict[str, Any] | None:
    """Fetch a client's brand profile if configured."""
    ensure_agency_tables(memory)
    _ensure_brand_name_column(memory)
    with memory._lock:
        row = memory._conn.execute(
            "SELECT * FROM client_brand_profiles WHERE client_id = ?", (client_id,)
        ).fetchone()
        out = dict(row) if row else None
        if out is not None and not (out.get("brand_name") or "").strip():
            crow = memory._conn.execute("SELECT name FROM clients WHERE id = ?", (client_id,)).fetchone()
            if crow and crow[0]:
                out["brand_name"] = str(crow[0])
    return out


def attach_project_media(
    memory: MemoryStore,
    project_id: int,
    *,
    file_path: str,
    media_type: str = "video",
    original_name: str = "",
    file_size_bytes: int = 0,
    duration_sec: float = 0.0,
    width: int = 0,
    height: int = 0,
    fps: float = 0.0,
    license_label: str = "client-supplied",
    author: str = "",
    source_url: str = "",
    source_notes: str = "",
    uploaded_by: str = "owner",
) -> dict[str, Any]:
    """Attach a client-supplied (or stand-in licensed) video clip or photo to a project."""
    ensure_agency_tables(memory)
    if media_type not in {"video", "photo"}:
        raise ValueError(f"media_type must be 'video' or 'photo', got '{media_type}'")
    proj = get_project(memory, project_id)
    if not proj:
        raise KeyError(f"Project #{project_id} not found")
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO project_media(
                project_id, media_type, file_path, original_name, file_size_bytes,
                duration_sec, width, height, fps, license_label, author,
                source_url, source_notes, uploaded_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                media_type,
                str(file_path),
                original_name or Path(file_path).name,
                int(file_size_bytes),
                float(duration_sec),
                int(width),
                int(height),
                float(fps),
                license_label.strip() or "client-supplied",
                author.strip(),
                source_url.strip(),
                source_notes.strip(),
                uploaded_by.strip() or "owner",
                now,
            ),
        )
        mid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM project_media WHERE id = ?", (mid,)).fetchone()
    return dict(row)


def list_project_media(memory: MemoryStore, project_id: int) -> list[dict[str, Any]]:
    """List all media assets attached to a project."""
    ensure_agency_tables(memory)
    with memory._lock:
        rows = memory._conn.execute(
            "SELECT * FROM project_media WHERE project_id = ? ORDER BY id ASC",
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def save_project_script(
    memory: MemoryStore,
    project_id: int,
    script_text: str,
    *,
    uploaded_by: str = "owner",
) -> dict[str, Any]:
    """Save a versioned script for a client project."""
    ensure_agency_tables(memory)
    proj = get_project(memory, project_id)
    if not proj:
        raise KeyError(f"Project #{project_id} not found")
    cleaned = script_text.strip()
    if not cleaned:
        raise ValueError("Script text cannot be empty.")
    now = utcnow()
    with memory._lock:
        row_v = memory._conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_v FROM project_scripts WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        next_v = int(row_v["max_v"]) + 1
        cur = memory._conn.execute(
            """
            INSERT INTO project_scripts(project_id, version, script_text, uploaded_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (project_id, next_v, cleaned, uploaded_by.strip() or "owner", now),
        )
        sid = int(cur.lastrowid)
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM project_scripts WHERE id = ?", (sid,)).fetchone()
    return dict(row)


def get_latest_project_script(memory: MemoryStore, project_id: int) -> dict[str, Any] | None:
    """Return the latest saved script for a project, if any."""
    ensure_agency_tables(memory)
    with memory._lock:
        row = memory._conn.execute(
            "SELECT * FROM project_scripts WHERE project_id = ? ORDER BY version DESC, id DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    return dict(row) if row else None


def record_delivery(
    memory: MemoryStore,
    project_id: int,
    *,
    approval_id: int,
    file_path: str,
    file_size_bytes: int = 0,
    delivery_method: str = "telegram",
    delivery_ref: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Record a final client delivery ONLY after explicit approval through approval_gates."""
    ensure_agency_tables(memory)
    proj = get_project(memory, project_id)
    if not proj:
        raise KeyError(f"Project #{project_id} not found")
    approval = get_approval(memory, approval_id)
    if approval is None or approval.status != "approved":
        status_label = approval.status if approval else "missing"
        raise ApprovalRequiredError(
            f"Final delivery for project #{project_id} is blocked: approval #{approval_id} is '{status_label}' (must be 'approved')."
        )
    now = utcnow()
    with memory._lock:
        cur = memory._conn.execute(
            """
            INSERT INTO delivery_history(
                project_id, approval_id, file_path, file_size_bytes,
                delivery_method, delivery_ref, notes, delivered_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                int(approval_id),
                str(file_path),
                int(file_size_bytes),
                delivery_method.strip() or "telegram",
                delivery_ref.strip(),
                notes.strip(),
                now,
            ),
        )
        did = int(cur.lastrowid)
        memory._conn.execute(
            "UPDATE projects SET status = 'delivered', delivery_path = ?, updated_at = ? WHERE id = ?",
            (str(file_path), now, project_id),
        )
        memory._conn.commit()
        row = memory._conn.execute("SELECT * FROM delivery_history WHERE id = ?", (did,)).fetchone()
    return dict(row)


def list_delivery_history(
    memory: MemoryStore,
    *,
    project_id: int | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """List recorded final deliveries, optionally filtered by project_id."""
    ensure_agency_tables(memory)
    with memory._lock:
        if project_id is not None:
            rows = memory._conn.execute(
                "SELECT * FROM delivery_history WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        else:
            rows = memory._conn.execute(
                "SELECT * FROM delivery_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(r) for r in rows]
