"""Per-genre workflow presets (Phase 2). Explicit, selectable, $0 configs.

Each preset fixes the source priority, editorial-card cap, pacing, music mood/volume and caption
style for one content genre. Presets are applied on top of the saved VideoSettings only when a
genre is explicitly selected, so existing default behaviour is unchanged.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Any

from aico.video.models import VideoSettings


@dataclass(frozen=True)
class GenrePreset:
    key: str
    label: str
    source_priority: tuple[str, ...]
    visual_source: str  # value passed to acquire_scene_visuals
    max_card_ratio: float  # max share of scenes that may be editorial/text cards
    target_duration: int  # seconds
    seconds_per_scene: float
    music_mood: str  # "mystery" | "upbeat" | "documentary"
    music_volume: float
    caption_style: str  # "karaoke" | "bold" | "minimal"
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["source_priority"] = list(self.source_priority)
        return d


GENRE_PRESETS: dict[str, GenrePreset] = {
    "historical_doc": GenrePreset(
        key="historical_doc",
        label="Historical documentary",
        source_priority=("wikimedia_commons_archival", "library_of_congress", "editorial_card"),
        visual_source="wikimedia",
        max_card_ratio=0.25,
        target_duration=45,
        seconds_per_scene=5.5,
        music_mood="documentary",
        music_volume=0.12,
        caption_style="karaoke",
        notes="Archival photos first; era/vessel checks; cards only as a fallback.",
    ),
    "crime_mystery": GenrePreset(
        key="crime_mystery",
        label="Crime / mystery documentary",
        source_priority=("wikimedia_commons_archival", "public_domain_fbi_police", "editorial_card"),
        visual_source="wikimedia",
        max_card_ratio=0.25,
        target_duration=50,
        seconds_per_scene=6.0,
        music_mood="mystery",
        music_volume=0.14,
        caption_style="karaoke",
        notes="Slow pacing, dark drone bed, archival stills fill the vertical frame.",
    ),
    "educational": GenrePreset(
        key="educational",
        label="Educational explainer",
        source_priority=("openverse_cc", "wikimedia_commons", "custom_graphics"),
        visual_source="auto",
        max_card_ratio=0.35,
        target_duration=45,
        seconds_per_scene=5.0,
        music_mood="documentary",
        music_volume=0.10,
        caption_style="bold",
        notes="Clear bold captions, quiet bed so narration stays intelligible.",
    ),
    "business_finance": GenrePreset(
        key="business_finance",
        label="Business / finance explainer",
        source_priority=("custom_charts", "custom_graphics", "openverse_cc"),
        visual_source="procedural",
        max_card_ratio=1.0,
        target_duration=50,
        seconds_per_scene=6.0,
        music_mood="upbeat",
        music_volume=0.10,
        caption_style="bold",
        notes="Code-made charts/graphics; chart titles >=4% and labels >=2.5% of frame height.",
    ),
    "product_promo": GenrePreset(
        key="product_promo",
        label="Product promotion (client footage first)",
        source_priority=("client_footage", "client_photos", "brand_graphics"),
        visual_source="auto",
        max_card_ratio=0.30,
        target_duration=35,
        seconds_per_scene=4.0,
        music_mood="upbeat",
        music_volume=0.16,
        caption_style="karaoke",
        notes="Real client footage prioritised; brand CTA card only at the end.",
    ),
    "podcast_clip": GenrePreset(
        key="podcast_clip",
        label="Podcast / interview clip",
        source_priority=("source_video",),
        visual_source="auto",
        max_card_ratio=0.0,
        target_duration=30,
        seconds_per_scene=3.0,
        music_mood="documentary",
        music_volume=0.06,
        caption_style="karaoke",
        notes="Pipeline B (clipvideo): original speaker audio, captions follow the speaker.",
    ),
}

GENRE_ALIASES: dict[str, str] = {
    "historical": "historical_doc",
    "history": "historical_doc",
    "documentary": "historical_doc",
    "historical_documentary": "historical_doc",
    "crime": "crime_mystery",
    "mystery": "crime_mystery",
    "crime_mystery_documentary": "crime_mystery",
    "education": "educational",
    "explainer": "educational",
    "business": "business_finance",
    "finance": "business_finance",
    "product": "product_promo",
    "promo": "product_promo",
    "product_promotion": "product_promo",
    "podcast": "podcast_clip",
    "clip": "podcast_clip",
    "interview": "podcast_clip",
}


def resolve_genre(name: str | None) -> GenrePreset | None:
    """Return the preset for a genre name/alias, or None when empty/unknown."""
    if not name:
        return None
    key = str(name).strip().lower().replace("-", "_").replace(" ", "_").replace("/", "_")
    key = GENRE_ALIASES.get(key, key)
    return GENRE_PRESETS.get(key)


def apply_genre_preset(
    settings: VideoSettings,
    genre: str | None,
    *,
    keep_caption_style: bool = False,
    keep_visual_source: bool = False,
    keep_duration: bool = False,
) -> tuple[VideoSettings, GenrePreset | None]:
    """Return a copy of settings with the genre preset applied (unchanged if genre is unknown)."""
    preset = resolve_genre(genre)
    if preset is None:
        return settings, None
    changes: dict[str, Any] = {"music_volume": preset.music_volume}
    if not keep_caption_style:
        changes["caption_style"] = preset.caption_style
    if not keep_visual_source:
        changes["visual_source"] = preset.visual_source
    if not keep_duration:
        changes["duration"] = preset.target_duration
    new = replace(settings, **changes)
    # Extra attributes read by the renderer (kept off the dataclass so old saved settings still load).
    object.__setattr__(new, "genre", preset.key)
    object.__setattr__(new, "music_mood", preset.music_mood)
    object.__setattr__(new, "max_card_ratio", preset.max_card_ratio)
    return new, preset


def describe_genres() -> str:
    lines = ["Genre presets (use /makevideo genre:<name> <topic>, or kind=<genre> in render-video):"]
    for p in GENRE_PRESETS.values():
        lines.append(
            f"- {p.key}: {p.label} | sources: {' > '.join(p.source_priority)} | cards<={int(p.max_card_ratio * 100)}% "
            f"| ~{p.target_duration}s, {p.seconds_per_scene:.1f}s/scene | music {p.music_mood} @ {p.music_volume:.2f} "
            f"| captions {p.caption_style}"
        )
    return "\n".join(lines)
