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
VALID_VISUAL_SOURCES = ("auto", "brand", "openverse", "wikimedia", "pollinations", "procedural")
ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
}
VALID_ASPECT_RATIOS = tuple(ASPECT_PRESETS.keys())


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
    aspect_ratio: str = "9:16"
    stored_brand: dict | None = None
    client_media: list | None = None

    def __post_init__(self) -> None:
        if self.aspect_ratio in ASPECT_PRESETS:
            preset_w, preset_h = ASPECT_PRESETS[self.aspect_ratio]
            if (self.width, self.height) == (1080, 1920) and self.aspect_ratio != "9:16":
                self.width, self.height = preset_w, preset_h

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
            duration = max(15, min(300, int(data.get("duration", defaults.duration))))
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
        aspect_ratio = str(data.get("aspect_ratio", defaults.aspect_ratio)).strip()
        if aspect_ratio not in ASPECT_PRESETS:
            aspect_ratio = defaults.aspect_ratio
        w, h = ASPECT_PRESETS[aspect_ratio]
        if "width" in data and "height" in data and "aspect_ratio" not in data:
            try:
                w = max(320, int(data["width"]))
                h = max(320, int(data["height"]))
            except (TypeError, ValueError):
                w, h = ASPECT_PRESETS[aspect_ratio]
        return cls(
            voice=voice,
            duration=duration,
            caption_style=caption_style,
            music_volume=music_volume,
            visual_source=visual_source,
            width=w,
            height=h,
            aspect_ratio=aspect_ratio,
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
    visual_audit: dict[str, Any] = field(default_factory=dict)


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
    technical_score: int | None = None
    creative_score: int | None = None
    technical_passed: bool | None = None
    creative_passed: bool | None = None
    creative_issues: list[str] = field(default_factory=list)
    visual_relevance_score: int = 100
    duplicate_penalty: int = 0
    caption_readability_score: int = 100
    transition_check_passed: bool = True
    audio_sync_score: int = 100

    def __post_init__(self) -> None:
        if self.technical_score is None:
            self.technical_score = self.score
        if self.technical_passed is None:
            self.technical_passed = self.passed
        if self.creative_score is None:
            self.creative_score = self.score
        if self.creative_passed is None:
            self.creative_passed = self.passed

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary_line(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        m = self.metrics
        res = f"{m.get('width', '?')}x{m.get('height', '?')}"
        dur = f"{m.get('duration', 0):.1f}s"
        lufs = f"{m.get('lufs', 0):.1f} LUFS" if "lufs" in m else "n/a"
        all_issues = list(self.issues) + [f"[creative] {ci}" for ci in self.creative_issues]
        detail = "; ".join(all_issues) if all_issues else "all checks passed"
        return (
            f"QC {verdict} (overall {self.score}/100 | tech {self.technical_score}/100 | "
            f"creative {self.creative_score}/100) — {res}, {dur}, {lufs} | {detail}"
        )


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
    credits_json_path: Path | None = None
    qc_json_path: Path | None = None
