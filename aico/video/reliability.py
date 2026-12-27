"""Reliability layer for GitHub Actions & Telegram: retries with backoff, idempotency,
interrupted-job recovery, free-tier usage monitoring, clear user errors, and Telegram 50 MB fallback."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

from aico.logutil import get_logger
from aico.memory import MemoryStore

log = get_logger("aico.video.reliability")

T = TypeVar("T")

USAGE_KV_KEY = "reliability:usage"
IDEMPOTENCY_KV_KEY = "reliability:idempotency"
FREE_ACTIONS_MINUTES_BUDGET = 2000.0  # GitHub Free private-repo monthly budget (public repos are unlimited)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _month_key(dt: datetime | None = None) -> str:
    d = dt or _now_utc()
    return d.strftime("%Y-%m")


def retry_with_backoff(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 16.0,
    retryable: tuple[type[BaseException], ...] = (Exception,),
    sleep_fn: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, BaseException, float], None] | None = None,
) -> T:
    """Run fn() with exponential backoff on retryable exceptions."""
    attempts = max(1, int(max_attempts))
    last_exc: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except retryable as exc:
            last_exc = exc
            if attempt >= attempts:
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            else:
                log.warning("Attempt %d/%d failed (%s); retrying in %.1fs", attempt, attempts, exc, delay)
            if delay > 0:
                sleep_fn(delay)
    assert last_exc is not None
    raise last_exc


def make_idempotency_key(kind: str, payload: str, aspect_ratio: str = "9:16") -> str:
    raw = f"{kind.strip().lower()}|{aspect_ratio.strip()}|{payload.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class UsageMonitor:
    """Track free-tier usage (Gemini calls & 429 rate limits, estimated GitHub Actions minutes, render stats)."""

    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def _load(self) -> dict[str, Any]:
        raw = self.memory.kv_get(USAGE_KV_KEY)
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        self.memory.kv_set(USAGE_KV_KEY, json.dumps(data))

    def _bucket(self, data: dict[str, Any], month: str) -> dict[str, Any]:
        return data.setdefault(
            month,
            {
                "gemini_calls": 0,
                "gemini_429_count": 0,
                "gemini_last_429_at": "",
                "actions_minutes_est": 0.0,
                "renders_started": 0,
                "renders_succeeded": 0,
                "renders_failed": 0,
                "renders_recovered": 0,
            },
        )

    def record_gemini_call(self, *, ok: bool, status_code: int = 200) -> dict[str, Any]:
        data = self._load()
        b = self._bucket(data, _month_key())
        b["gemini_calls"] = int(b.get("gemini_calls", 0)) + 1
        if not ok and status_code == 429:
            b["gemini_429_count"] = int(b.get("gemini_429_count", 0)) + 1
            b["gemini_last_429_at"] = _now_utc().isoformat(timespec="seconds")
        self._save(data)
        return dict(b)

    def is_gemini_cooling_down(self, *, cooldown_seconds: int = 120) -> bool:
        data = self._load()
        b = data.get(_month_key()) or {}
        ts = b.get("gemini_last_429_at") or ""
        if not ts:
            return False
        try:
            last = datetime.fromisoformat(ts)
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            return (_now_utc() - last) < timedelta(seconds=cooldown_seconds)
        except Exception:
            return False

    def record_actions_minutes(self, minutes: float) -> dict[str, Any]:
        data = self._load()
        b = self._bucket(data, _month_key())
        b["actions_minutes_est"] = round(float(b.get("actions_minutes_est", 0.0)) + max(0.0, float(minutes)), 2)
        self._save(data)
        return dict(b)

    def record_render_event(self, event: str) -> dict[str, Any]:
        key_map = {
            "started": "renders_started",
            "succeeded": "renders_succeeded",
            "failed": "renders_failed",
            "recovered": "renders_recovered",
        }
        field_name = key_map.get(event)
        data = self._load()
        b = self._bucket(data, _month_key())
        if field_name:
            b[field_name] = int(b.get(field_name, 0)) + 1
            self._save(data)
        return dict(b)

    def summary(self) -> dict[str, Any]:
        month = _month_key()
        data = self._load()
        b = self._bucket(data, month)
        mins = float(b.get("actions_minutes_est", 0.0))
        return {
            "month": month,
            **b,
            "actions_budget_private_repo_min": FREE_ACTIONS_MINUTES_BUDGET,
            "actions_budget_pct": round((mins / FREE_ACTIONS_MINUTES_BUDGET) * 100.0, 1),
            "gemini_cooling_down": self.is_gemini_cooling_down(),
        }


def format_user_error(err: BaseException | str) -> str:
    """Translate raw technical errors into clear, actionable user-facing messages (never exposing secrets)."""
    raw = str(err or "").strip()
    low = raw.lower()
    if "429" in low or "rate limit" in low or "quota" in low or "resource_exhausted" in low:
        return (
            "Free AI tier is temporarily rate-limited (HTTP 429). "
            "Zyber automatically fell back to offline mode; retry in a couple of minutes if needed."
        )
    if "too large" in low or "413" in low or "50 mb" in low or "entity too large" in low:
        return (
            "Video exceeds Telegram's 50 MB upload cap. "
            "Zyber auto-compresses when possible and provides a GitHub Actions download link as fallback."
        )
    if "yt-dlp" in low or "sign in to confirm" in low or "bot" in low and "youtube" in low:
        return (
            "YouTube blocked automated download for this URL. "
            "Try a direct MP4/Wikimedia/Internet Archive URL, or upload the clip directly via Telegram."
        )
    if "timeout" in low or "timed out" in low or "connecterror" in low or "network" in low:
        return (
            "A temporary network timeout occurred while contacting an external service. "
            "Retries were attempted automatically; please retry shortly."
        )
    if "ffmpeg" in low or "ffprobe" in low:
        return (
            "Video encoding encountered a media error (unsupported or corrupted source clip). "
            "Check that the input file is a valid MP4/WebM/MOV/JPG and try again."
        )
    if "not enough usable" in low or "blurry" in low:
        return (
            "Not enough sharp, usable footage clips passed quality filtering. "
            "Upload additional crisp, well-lit clips via /upload_footage and re-render."
        )
    # Strip any accidental token-like strings
    safe = re.sub(r"(?:bot\d+:[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,})", "[REDACTED]", raw)
    return f"Render/job error: {safe[:220]}" if safe else "An unexpected error occurred. Please retry."


import re


@dataclass
class TelegramDeliveryPlan:
    method: str  # "telegram_direct" | "telegram_compressed" | "artifact_fallback"
    file_path: Path
    size_mb: float
    fallback_url: str = ""
    user_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "file_path": str(self.file_path),
            "size_mb": round(self.size_mb, 2),
            "fallback_url": self.fallback_url,
            "user_note": self.user_note,
        }


def prepare_telegram_delivery(
    mp4_path: Path,
    *,
    max_mb: float = 49.0,
    run_id: str = "",
    repo: str = "",
    compressor: Callable[[Path, Path, float], Path] | None = None,
) -> TelegramDeliveryPlan:
    """Ensure a rendered MP4 fits Telegram's 50 MB limit via auto-compression, or fall back to artifact link."""
    src = Path(mp4_path)
    if not src.is_file():
        raise FileNotFoundError(f"Video not found: {src}")

    size_mb = src.stat().st_size / (1024 * 1024)
    fallback_url = f"https://github.com/{repo}/actions/runs/{run_id}" if (repo and run_id) else ""

    if size_mb <= max_mb:
        return TelegramDeliveryPlan(
            method="telegram_direct",
            file_path=src,
            size_mb=size_mb,
            fallback_url=fallback_url,
            user_note=f"Ready for direct Telegram upload ({size_mb:.1f} MB <= {max_mb:.0f} MB).",
        )

    # Attempt auto-compression
    comp_out = src.with_name(f"{src.stem}_tg{src.suffix}")
    try:
        if compressor is None:
            from aico.video.footage import compress_video_for_telegram as _comp
            compressed = _comp(src, comp_out, max_mb=max_mb - 1.0)
        else:
            compressed = compressor(src, comp_out, max_mb - 1.0)
        comp_mb = Path(compressed).stat().st_size / (1024 * 1024)
        if comp_mb <= max_mb:
            return TelegramDeliveryPlan(
                method="telegram_compressed",
                file_path=Path(compressed),
                size_mb=comp_mb,
                fallback_url=fallback_url,
                user_note=f"Auto-compressed from {size_mb:.1f} MB to {comp_mb:.1f} MB for Telegram.",
            )
    except Exception as exc:
        log.warning("Telegram auto-compression failed: %s", exc)

    note = (
        f"Video is {size_mb:.1f} MB (> {max_mb:.0f} MB Telegram cap) and could not be shrunk below the limit."
    )
    if fallback_url:
        note += f" Download full-quality MP4 from GitHub Actions artifact: {fallback_url}"
    return TelegramDeliveryPlan(
        method="artifact_fallback",
        file_path=src,
        size_mb=size_mb,
        fallback_url=fallback_url,
        user_note=note,
    )
