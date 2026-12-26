"""Video job queue, persistent settings in MemoryStore, and GitHub Actions render dispatch."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.video.models import VALID_CAPTION_STYLES, VALID_VISUAL_SOURCES, VALID_VOICES, VideoSettings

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
) -> dict[str, Any]:
    jobs = list_video_jobs(memory, limit=50)
    next_id = (max((int(j.get("id", 0)) for j in jobs), default=0)) + 1
    cfg = load_video_settings(memory)
    job = {
        "id": next_id,
        "kind": kind,  # "makevideo" | "clipvideo"
        "payload": payload,
        "duration": duration or cfg.duration,
        "chat_id": chat_id,
        "status": "queued",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "output_path": "",
        "qc_summary": "",
        "workflow_url": "",
        "error": "",
    }
    jobs.append(job)
    _save_jobs(memory, jobs)
    return job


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
        "duration": str(job.get("duration", settings.duration)),
        "voice": settings.voice,
        "caption_style": settings.caption_style,
        "chat_id": str(job.get("chat_id") or ""),
    }
    try:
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
        if resp.status_code in (201, 204):
            return True, f"https://github.com/{repo}/actions/workflows/render-video.yml"
        return False, f"GitHub dispatch HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        log.warning("GitHub render dispatch failed: %s", exc)
        return False, str(exc)
