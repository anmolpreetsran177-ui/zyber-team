"""Zyber AI Video Production Studio ($0 FOSS: FFmpeg + Piper TTS + faster-whisper + Pillow + OpenCV).

Keep package-level imports lightweight (stdlib + httpx only) so the Telegram poller and
unit-test CI run fast without requiring heavy video dependencies until rendering runs.
"""

from aico.video.jobs import (
    dispatch_github_render,
    enqueue_video_job,
    list_video_jobs,
    load_video_settings,
    parse_makevideo_args,
    save_video_settings,
    update_video_job,
    update_video_setting,
)
from aico.video.models import QCReport, RenderResult, Scene, ScriptPlan, VideoSettings, WordTiming

__all__ = [
    "QCReport",
    "RenderResult",
    "Scene",
    "ScriptPlan",
    "VideoSettings",
    "WordTiming",
    "dispatch_github_render",
    "enqueue_video_job",
    "list_video_jobs",
    "load_video_settings",
    "parse_makevideo_args",
    "save_video_settings",
    "update_video_job",
    "update_video_setting",
]
