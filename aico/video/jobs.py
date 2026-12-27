"""Video job queue, persistent settings in MemoryStore, and GitHub Actions render dispatch."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.video.models import VALID_CAPTION_STYLES, VALID_VISUAL_SOURCES, VALID_VOICES, VideoSettings
from aico.video.reliability import (
    UsageMonitor,
    format_user_error,
    make_idempotency_key,
    retry_with_backoff,
)

log = get_logger("aico.video.jobs")

SETTINGS_KEY = "video:settings"
JOBS_KEY = "video:jobs"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_video_settings(memory: MemoryStore) -> VideoSettings:
    raw = memory.kv_get(SETTINGS_KEY)
    if not raw:
        return VideoSettings()
    try:
        return VideoSettings.from_dict(json.loads(raw))
    except Exception:
        return VideoSettings()


def save_video_settings(memory: MemoryStore, settings: VideoSettings) -> VideoSettings:
    memory.kv_set(SETTINGS_KEY, json.dumps(settings.to_dict()))
    return settings


def update_video_setting(memory: MemoryStore, key: str, value: str) -> tuple[bool, str, VideoSettings]:
    cfg = load_video_settings(memory)
    k = key.strip().lower()
    v = value.strip()
    if k == "voice":
        if v not in VALID_VOICES:
            return False, f"Invalid voice. Choose one of: {', '.join(VALID_VOICES)}", cfg
        cfg.voice = v
    elif k == "duration":
        m = re.match(r"^(\d+)s?$", v, re.IGNORECASE)
        if not m:
            return False, "Duration must be a number of seconds between 15 and 90 (e.g. 40 or 45s).", cfg
        secs = int(m.group(1))
        if not (15 <= secs <= 90):
            return False, "Duration must be between 15 and 90 seconds.", cfg
        cfg.duration = secs
    elif k in ("captions", "caption_style"):
        if v.lower() not in VALID_CAPTION_STYLES:
            return False, f"Invalid caption_style. Choose one of: {', '.join(VALID_CAPTION_STYLES)}", cfg
        cfg.caption_style = v.lower()
    elif k in ("visuals", "visual_source"):
        if v.lower() not in VALID_VISUAL_SOURCES:
            return False, f"Invalid visual_source. Choose one of: {', '.join(VALID_VISUAL_SOURCES)}", cfg
        cfg.visual_source = v.lower()
    elif k == "music_volume":
        try:
            vol = float(v)
        except ValueError:
            return False, "music_volume must be a float between 0.0 and 0.4.", cfg
        if not (0.0 <= vol <= 0.4):
            return False, "music_volume must be between 0.0 and 0.4.", cfg
        cfg.music_volume = vol
    else:
        return False, "Unknown setting. Supported: voice, duration, caption_style, visual_source, music_volume.", cfg

    save_video_settings(memory, cfg)
    return True, f"Updated {k} = {v}", cfg


def list_video_jobs(memory: MemoryStore, limit: int = 10) -> list[dict[str, Any]]:
    raw = memory.kv_get(JOBS_KEY)
    if not raw:
        return []
    try:
        items = json.loads(raw)
        if isinstance(items, list):
            return items[-limit:]
    except Exception:
        pass
    return []


def _save_jobs(memory: MemoryStore, jobs: list[dict[str, Any]]) -> None:
    memory.kv_set(JOBS_KEY, json.dumps(jobs[-50:]))


def enqueue_video_job(
    memory: MemoryStore,
    *,
    kind: str,
    payload: str,
    duration: int | None = None,
    chat_id: int | None = None,
    dedupe: bool = True,
    max_attempts: int = 2,
) -> dict[str, Any]:
    cfg = load_video_settings(memory)
    jobs = list_video_jobs(memory, limit=50)
    idem_key = make_idempotency_key(kind, payload, cfg.aspect_ratio)

    # Duplicate-job prevention: return existing active queued/rendering job for identical payload
    if dedupe:
        for existing in reversed(jobs):
            if existing.get("idempotency_key") == idem_key and existing.get("status") in ("queued", "rendering"):
                existing["deduplicated"] = True
                return existing

    next_id = (max((int(j.get("id", 0)) for j in jobs), default=0)) + 1
    now_iso = _now_iso()
    job = {
        "id": next_id,
        "kind": kind,  # "makevideo" | "clipvideo"
        "payload": payload,
        "duration": duration or cfg.duration,
        "aspect_ratio": cfg.aspect_ratio,
        "chat_id": chat_id,
        "status": "queued",
        "idempotency_key": idem_key,
        "attempt": 1,
        "max_attempts": max_attempts,
        "created_at": now_iso,
        "updated_at": now_iso,
        "heartbeat_at": now_iso,
        "output_path": "",
        "qc_summary": "",
        "workflow_url": "",
        "error": "",
        "deduplicated": False,
    }
    jobs.append(job)
    _save_jobs(memory, jobs)
    UsageMonitor(memory).record_render_event("started")
    return job


def recover_interrupted_jobs(
    memory: MemoryStore,
    *,
    stale_after_minutes: int = 35,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Detect jobs stuck in 'rendering' past stale_after_minutes and mark them for recovery or failure."""
    jobs = list_video_jobs(memory, limit=50)
    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=stale_after_minutes)
    recovered: list[dict[str, Any]] = []
    changed = False
    usage = UsageMonitor(memory)

    for j in jobs:
        if j.get("status") != "rendering":
            continue
        ts_str = str(j.get("heartbeat_at") or j.get("updated_at") or j.get("created_at") or "")
        if not ts_str:
            continue
        try:
            ts = datetime.fromisoformat(ts_str)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts < cutoff:
            attempt = int(j.get("attempt", 1))
            max_att = int(j.get("max_attempts", 2))
            if attempt < max_att:
                j["status"] = "queued"
                j["attempt"] = attempt + 1
                j["error"] = f"Recovered after interrupted run (attempt {attempt}/{max_att}); re-queued."
                usage.record_render_event("recovered")
            else:
                j["status"] = "failed"
                j["error"] = format_user_error(
                    f"Job interrupted after {attempt} attempt(s) without completion."
                )
                usage.record_render_event("failed")
            j["updated_at"] = now.isoformat(timespec="seconds")
            j["heartbeat_at"] = j["updated_at"]
            recovered.append(dict(j))
            changed = True

    if changed:
        _save_jobs(memory, jobs)
    return recovered


def update_video_job(memory: MemoryStore, job_id: int, **fields: Any) -> dict[str, Any] | None:
    jobs = list_video_jobs(memory, limit=50)
    for j in jobs:
        if int(j.get("id", 0)) == job_id:
            j.update(fields)
            j["updated_at"] = _now_iso()
            _save_jobs(memory, jobs)
            return j
    return None


def parse_makevideo_args(text: str, default_duration: int = 40) -> tuple[str, int]:
    """Parse '/makevideo <topic or script> [45s]' -> (topic_or_script, duration_seconds)."""
    cleaned = text.strip()
    m = re.search(r"(?:\s+)(\d{2})s?$", cleaned, re.IGNORECASE)
    if m:
        secs = int(m.group(1))
        if 15 <= secs <= 90:
            body = cleaned[: m.start()].strip()
            if body:
                return body, secs
    return cleaned, default_duration


def dispatch_github_render(job: dict[str, Any], settings: VideoSettings) -> tuple[bool, str]:
    """Dispatch .github/workflows/render-video.yml via GitHub API when running on GitHub Actions."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        return False, "local-mode"

    url = f"https://api.github.com/repos/{repo}/actions/workflows/render-video.yml/dispatches"
    inputs = {
        "job_id": str(job["id"]),
        "kind": str(job["kind"]),
        "payload": str(job["payload"])[:900],
        "duration": "" if (job.get("genre") and not job.get("explicit_duration")) else str(job.get("duration", settings.duration)),
        "voice": settings.voice,
        # When a genre preset drives the job, leave style/source/duration empty unless the user set them,
        # so the workflow applies the preset values.
        "caption_style": "" if (job.get("genre") and not job.get("explicit_style")) else settings.caption_style,
        "visual_source": "" if (job.get("genre") and not job.get("explicit_style")) else settings.visual_source,
        "genre": str(job.get("genre") or ""),
        "chat_id": str(job.get("chat_id") or ""),
    }
    def _post_dispatch() -> httpx.Response:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
                json={"ref": "main", "inputs": inputs},
            )
        if resp.status_code in (429, 500, 502, 503, 504):
            raise RuntimeError(f"GitHub dispatch transient HTTP {resp.status_code}")
        return resp

    try:
        resp = retry_with_backoff(_post_dispatch, max_attempts=3, base_delay=1.0, max_delay=8.0)
        if resp.status_code in (201, 204):
            return True, f"https://github.com/{repo}/actions/workflows/render-video.yml"
        return False, format_user_error(f"GitHub dispatch HTTP {resp.status_code}: {resp.text[:160]}")
    except Exception as exc:
        log.warning("GitHub render dispatch failed after retries: %s", exc)
        return False, format_user_error(exc)


def sync_github_render_status(memory: MemoryStore) -> list[dict[str, Any]]:
    """Sync active video jobs with live GitHub Actions render-video.yml workflow runs."""
    jobs = list_video_jobs(memory, limit=50)
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo or not jobs:
        return jobs

    active = [j for j in jobs if j.get("status") in ("queued", "rendering") and "github.com" in str(j.get("workflow_url", ""))]
    if not active:
        return jobs

    url = f"https://api.github.com/repos/{repo}/actions/workflows/render-video.yml/runs"
    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(
                url,
                params={"per_page": "10"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        if resp.status_code != 200:
            return jobs
        runs = resp.json().get("workflow_runs") or []
    except Exception as exc:
        log.warning("Failed to sync GitHub render runs: %s", exc)
        return jobs

    if not runs:
        return jobs

    changed = False
    # Match active jobs (newest first) to recent workflow runs created at or near job creation
    used_run_ids: set[int] = set()
    for job in reversed(active):
        job_created = str(job.get("created_at", ""))
        matched_run = None
        for run in runs:
            rid = int(run.get("id", 0))
            if rid in used_run_ids:
                continue
            run_created = str(run.get("created_at", ""))
            # Run created at or slightly after job dispatch (ISO strings comparable in UTC)
            if not job_created or run_created >= job_created[:16]:
                matched_run = run
                break
        if matched_run is None:
            continue
        used_run_ids.add(int(matched_run.get("id", 0)))
        run_status = str(matched_run.get("status", "")).lower()
        conclusion = str(matched_run.get("conclusion") or "").lower()
        html_url = str(matched_run.get("html_url") or job.get("workflow_url") or "")

        if run_status == "completed":
            if conclusion == "success":
                job["status"] = "done"
                if not job.get("qc_summary"):
                    job["qc_summary"] = "Rendered & QC passed on GitHub Actions"
            else:
                job["status"] = "failed"
                job["error"] = f"GitHub Actions run {conclusion or 'failed'}"
            job["workflow_url"] = html_url
            job["updated_at"] = _now_iso()
            changed = True
        elif run_status in ("queued", "in_progress") and html_url:
            if job.get("workflow_url") != html_url:
                job["workflow_url"] = html_url
                job["updated_at"] = _now_iso()
                changed = True

    if changed:
        _save_jobs(memory, jobs)
    return jobs
