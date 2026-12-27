"""Data models for the Zyber video production studio."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


VALID_VOICES = (
    "en_US-ryan-medium",
    "en_US-lessac-medium",
    "en_GB-alba-medium",
)
VALID_CAPTION_STYLES = ("karaoke", "bold", "minimal")
VALID_VISUAL_SOURCES = ("auto", "openverse", "wikimedia", "pollinations", "procedural")


@dataclass
class VideoSettings:
    voice: str = "en_US-ryan-medium"
    duration: int = 40
    caption_style: str = "karaoke"
    music_volume: float = 0.14
    visual_source: str = "auto"
    fps: int = 30
    width: int = 1080
    height: int = 1920

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "VideoSettings":
        if not data:
            return cls()
        defaults = cls()
        voice = str(data.get("voice", defaults.voice))
        if voice not in VALID_VOICES:
            voice = defaults.voice
        try:
            duration = max(15, min(90, int(data.get("duration", defaults.duration))))
        except (TypeError, ValueError):
            duration = defaults.duration
        caption_style = str(data.get("caption_style", defaults.caption_style)).lower()
        if caption_style not in VALID_CAPTION_STYLES:
            caption_style = defaults.caption_style
        try:
            music_volume = max(0.0, min(0.4, float(data.get("music_volume", defaults.music_volume))))
        except (TypeError, ValueError):
            music_volume = defaults.music_volume
        visual_source = str(data.get("visual_source", defaults.visual_source)).lower()
        if visual_source not in VALID_VISUAL_SOURCES:
            visual_source = defaults.visual_source
        return cls(
            voice=voice,
            duration=duration,
            caption_style=caption_style,
            music_volume=music_volume,
            visual_source=visual_source,
        )


@dataclass
class Scene:
    index: int
    narration: str
    visual_prompt: str
    keywords: list[str] = field(default_factory=list)
    duration: float = 3.5
    audio_path: Path | None = None
    image_path: Path | None = None
    source_credit: str = ""


@dataclass
class WordTiming:
    word: str
    start: float
    end: float


@dataclass
class ScriptPlan:
    title: str
    hook: str
    mood: str
    scenes: list[Scene]
    wiki_topic: str = ""


@dataclass
class QCReport:
    passed: bool
    score: int
    issues: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def summary_line(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        m = self.metrics
        res = f"{m.get('width', '?')}x{m.get('height', '?')}"
        dur = f"{m.get('duration', 0):.1f}s"
        lufs = f"{m.get('lufs', 0):.1f} LUFS" if "lufs" in m else "n/a"
        detail = "; ".join(self.issues) if self.issues else "all checks passed"
        return f"QC {verdict} ({self.score}/100) — {res}, {dur}, {lufs} | {detail}"


@dataclass
class RenderResult:
    ok: bool
    output_path: Path | None
    qc: QCReport
    attempts: int
    duration: float = 0.0
    scenes: int = 0
    credits: list[str] = field(default_factory=list)
    script_title: str = ""
    error: str = ""
