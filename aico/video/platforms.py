"""Multi-platform export presets, metadata generator, and export bundles (100% free & policy-compliant).

Publishing remains strictly approval-gated and manual for Instagram, TikTok, Facebook, and LinkedIn
(only YouTube Data API v3 upload is integrated, and it also requires explicit owner approval).
We never bypass platform restrictions or use unofficial scraping/posting automation.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aico.logutil import get_logger

log = get_logger("aico.video.platforms")


@dataclass(frozen=True)
class PlatformPreset:
    key: str
    display_name: str
    aspect_ratio: str
    width: int
    height: int
    fps: int
    max_duration_sec: int
    video_bitrate: str
    audio_bitrate: str
    max_size_mb: float
    safe_zone: dict[str, int]  # top, bottom, left, right px
    caption_margin_v: int
    title_max_chars: int
    description_max_chars: int
    max_hashtags: int
    auto_publish_supported: bool
    official_api_name: str
    api_requirements_summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PLATFORM_PRESETS: dict[str, PlatformPreset] = {
    "youtube_shorts": PlatformPreset(
        key="youtube_shorts",
        display_name="YouTube Shorts",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        fps=30,
        max_duration_sec=60,
        video_bitrate="8M",
        audio_bitrate="192k",
        max_size_mb=256.0,
        safe_zone={"top": 140, "bottom": 350, "left": 80, "right": 110},
        caption_margin_v=350,
        title_max_chars=100,
        description_max_chars=5000,
        max_hashtags=5,
        auto_publish_supported=True,
        official_api_name="YouTube Data API v3 (videos.insert)",
        api_requirements_summary=(
            "Free (10,000 quota units/day; 1,600 units/upload = ~6 uploads/day). "
            "Requires Google Cloud OAuth 2.0; unverified apps upload as Private until Google verification. "
            "Already supported in Zyber with mandatory owner approval."
        ),
    ),
    "youtube_long": PlatformPreset(
        key="youtube_long",
        display_name="YouTube (16:9)",
        aspect_ratio="16:9",
        width=1920,
        height=1080,
        fps=30,
        max_duration_sec=43200,
        video_bitrate="10M",
        audio_bitrate="192k",
        max_size_mb=512.0,
        safe_zone={"top": 60, "bottom": 85, "left": 120, "right": 120},
        caption_margin_v=80,
        title_max_chars=100,
        description_max_chars=5000,
        max_hashtags=5,
        auto_publish_supported=True,
        official_api_name="YouTube Data API v3 (videos.insert)",
        api_requirements_summary=(
            "Free (10,000 quota units/day; 1,600 units/upload). Same OAuth 2.0 requirements as YouTube Shorts."
        ),
    ),
    "instagram_reels": PlatformPreset(
        key="instagram_reels",
        display_name="Instagram Reels",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        fps=30,
        max_duration_sec=90,
        video_bitrate="6M",
        audio_bitrate="128k",
        max_size_mb=100.0,
        safe_zone={"top": 210, "bottom": 380, "left": 80, "right": 120},
        caption_margin_v=380,
        title_max_chars=0,
        description_max_chars=2200,
        max_hashtags=10,
        auto_publish_supported=False,
        official_api_name="Instagram Graph API (Content Publishing API)",
        api_requirements_summary=(
            "Free API, but requires an Instagram Business or Creator account linked to a Facebook Page, "
            "a Meta Developer App, Meta App Review for instagram_content_publish, and a public HTTPS video URL. "
            "Zyber exports a ready-to-post bundle for manual, approval-gated upload."
        ),
    ),
    "tiktok": PlatformPreset(
        key="tiktok",
        display_name="TikTok",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        fps=30,
        max_duration_sec=180,
        video_bitrate="6M",
        audio_bitrate="128k",
        max_size_mb=287.0,
        safe_zone={"top": 150, "bottom": 420, "left": 80, "right": 140},
        caption_margin_v=420,
        title_max_chars=0,
        description_max_chars=2200,
        max_hashtags=6,
        auto_publish_supported=False,
        official_api_name="TikTok Content Posting API v2",
        api_requirements_summary=(
            "Free API, but public Direct Post requires TikTok Developer App Audit/Review (video.publish scope) "
            "and strict UX consent screens. Unaudited apps are limited to Private/Draft Inbox uploads. "
            "Zyber exports a ready-to-post bundle for manual, approval-gated upload."
        ),
    ),
    "facebook_reels": PlatformPreset(
        key="facebook_reels",
        display_name="Facebook Reels",
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        fps=30,
        max_duration_sec=90,
        video_bitrate="6M",
        audio_bitrate="128k",
        max_size_mb=100.0,
        safe_zone={"top": 180, "bottom": 360, "left": 80, "right": 120},
        caption_margin_v=360,
        title_max_chars=255,
        description_max_chars=2200,
        max_hashtags=5,
        auto_publish_supported=False,
        official_api_name="Facebook Graph API (Reels Publishing API)",
        api_requirements_summary=(
            "Free API, but only supports Facebook Pages (not personal profiles) and requires a Meta Developer App "
            "with Meta App Review approval for pages_manage_posts & pages_read_engagement. "
            "Zyber exports a ready-to-post bundle for manual, approval-gated upload."
        ),
    ),
    "linkedin": PlatformPreset(
        key="linkedin",
        display_name="LinkedIn Video",
        aspect_ratio="1:1",
        width=1080,
        height=1080,
        fps=30,
        max_duration_sec=600,
        video_bitrate="5M",
        audio_bitrate="128k",
        max_size_mb=200.0,
        safe_zone={"top": 70, "bottom": 110, "left": 70, "right": 70},
        caption_margin_v=110,
        title_max_chars=100,
        description_max_chars=3000,
        max_hashtags=5,
        auto_publish_supported=False,
        official_api_name="LinkedIn Videos API + Posts API",
        api_requirements_summary=(
            "Free API. Personal profile posting needs 'Share on LinkedIn' (w_member_social); Company Page posting "
            "needs Community Management API review (w_organization_social); OAuth tokens expire every 60 days. "
            "Zyber exports a ready-to-post bundle for manual, approval-gated upload."
        ),
    ),
}

PLATFORM_ALIASES: dict[str, str] = {
    "youtube": "youtube_shorts",
    "yt": "youtube_shorts",
    "shorts": "youtube_shorts",
    "youtube_shorts": "youtube_shorts",
    "youtube_long": "youtube_long",
    "yt_long": "youtube_long",
    "instagram": "instagram_reels",
    "ig": "instagram_reels",
    "reels": "instagram_reels",
    "instagram_reels": "instagram_reels",
    "tiktok": "tiktok",
    "tt": "tiktok",
    "facebook": "facebook_reels",
    "fb": "facebook_reels",
    "facebook_reels": "facebook_reels",
    "linkedin": "linkedin",
    "li": "linkedin",
}


def resolve_platform(name: str) -> PlatformPreset:
    key = PLATFORM_ALIASES.get(name.strip().lower().replace("-", "_").replace(" ", "_"))
    if not key or key not in PLATFORM_PRESETS:
        valid = ", ".join(PLATFORM_PRESETS.keys())
        raise ValueError(f"Unknown platform '{name}'. Supported: {valid}")
    return PLATFORM_PRESETS[key]


def _truncate_clean(text: str, max_chars: int) -> str:
    txt = re.sub(r"\s+", " ", (text or "").strip())
    if max_chars <= 0 or len(txt) <= max_chars:
        return txt
    cut = txt[: max(1, max_chars - 1)].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or txt[: max(1, max_chars - 1)]) + "…"


def _build_hashtags(
    preset: PlatformPreset,
    *,
    title: str,
    niche: str = "",
    brand_name: str = "",
    extra_tags: list[str] | None = None,
) -> list[str]:
    base: list[str] = []
    if preset.key == "youtube_shorts":
        base.append("#shorts")
    elif preset.key == "instagram_reels":
        base.append("#reels")
    elif preset.key == "facebook_reels":
        base.append("#reels")

    raw_candidates = list(extra_tags or [])
    for src in (brand_name, niche, title):
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", src or ""):
            if tok.lower() not in {"the", "and", "for", "with", "from", "into", "this", "that", "your", "how", "why", "demo"}:
                raw_candidates.append(tok)

    seen = {t.lower() for t in base}
    for cand in raw_candidates:
        clean = "#" + re.sub(r"[^A-Za-z0-9]", "", cand.lstrip("#"))
        if len(clean) < 3 or clean.lower() in seen:
            continue
        seen.add(clean.lower())
        base.append(clean)
        if len(base) >= preset.max_hashtags:
            break
    return base[: preset.max_hashtags]


@dataclass
class PlatformMetadata:
    platform: str
    display_name: str
    title: str
    description: str
    caption: str
    hashtags: list[str] = field(default_factory=list)
    approval_required: bool = True
    publishing_mode: str = "manual_bundle"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def generate_platform_metadata(
    platform: str,
    *,
    title: str,
    hook: str = "",
    summary: str = "",
    brand_name: str = "",
    niche: str = "",
    extra_tags: list[str] | None = None,
) -> PlatformMetadata:
    """Generate platform-tailored title, description, caption, and hashtags respecting all character limits."""
    preset = resolve_platform(platform)
    tags = _build_hashtags(preset, title=title, niche=niche, brand_name=brand_name, extra_tags=extra_tags)
    tag_str = " ".join(tags)

    clean_title = _truncate_clean(title, preset.title_max_chars) if preset.title_max_chars > 0 else ""
    if preset.key == "youtube_shorts" and "#shorts" not in clean_title.lower():
        if len(clean_title) + 8 <= preset.title_max_chars:
            clean_title = f"{clean_title} #shorts"

    hook_line = (hook or title).strip()
    body_line = (summary or "").strip()

    if preset.key == "linkedin":
        cta = "What is your take on this? Share your perspective in the comments."
        raw_desc = "\n\n".join(p for p in [hook_line, body_line, cta, tag_str] if p)
    elif preset.key in ("instagram_reels", "tiktok", "facebook_reels"):
        cta = f"Follow {brand_name} for more." if brand_name else "Save & share if you found this useful."
        raw_desc = "\n\n".join(p for p in [hook_line, body_line, cta, tag_str] if p)
    else:
        raw_desc = "\n\n".join(p for p in [hook_line, body_line, tag_str] if p)

    # Strictly enforce description_max_chars while preserving hashtags when possible
    if len(raw_desc) > preset.description_max_chars:
        budget = max(40, preset.description_max_chars - len(tag_str) - 3)
        trimmed_body = _truncate_clean(f"{hook_line} {body_line}".strip(), budget)
        description = f"{trimmed_body}\n\n{tag_str}".strip()[: preset.description_max_chars]
    else:
        description = raw_desc

    caption = description if preset.title_max_chars == 0 else f"{clean_title}\n\n{description}".strip()
    mode = "approval_gated_api" if preset.auto_publish_supported else "manual_bundle"

    return PlatformMetadata(
        platform=preset.key,
        display_name=preset.display_name,
        title=clean_title,
        description=description,
        caption=caption,
        hashtags=tags,
        approval_required=True,
        publishing_mode=mode,
    )


@dataclass
class ExportBundle:
    platform: str
    bundle_dir: Path
    video_path: Path
    caption_path: Path
    thumbnail_path: Path
    metadata_path: Path
    metadata: PlatformMetadata
    preset: PlatformPreset
    size_mb: float
    duration_sec: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "bundle_dir": str(self.bundle_dir),
            "video_path": str(self.video_path),
            "caption_path": str(self.caption_path),
            "thumbnail_path": str(self.thumbnail_path),
            "metadata_path": str(self.metadata_path),
            "size_mb": round(self.size_mb, 2),
            "duration_sec": round(self.duration_sec, 2),
            "metadata": self.metadata.to_dict(),
            "preset": self.preset.to_dict(),
        }


def _probe_basic(mp4: Path) -> tuple[int, int, float]:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(mp4),
        ],
        text=True,
        timeout=20,
    )
    data = json.loads(out)
    st = (data.get("streams") or [{}])[0]
    w = int(st.get("width") or 0)
    h = int(st.get("height") or 0)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return w, h, dur


def export_platform_bundle(
    source_mp4: Path,
    platform: str,
    output_dir: Path,
    *,
    title: str,
    hook: str = "",
    summary: str = "",
    brand_name: str = "",
    niche: str = "",
    extra_tags: list[str] | None = None,
    reencode: bool = True,
) -> ExportBundle:
    """Create a complete platform export bundle: video.mp4, caption.txt, thumbnail.jpg, metadata.json."""
    src = Path(source_mp4)
    if not src.is_file():
        raise FileNotFoundError(f"Source video not found: {src}")

    preset = resolve_platform(platform)
    meta = generate_platform_metadata(
        preset.key,
        title=title,
        hook=hook,
        summary=summary,
        brand_name=brand_name,
        niche=niche,
        extra_tags=extra_tags,
    )

    bundle_dir = Path(output_dir) / preset.key
    bundle_dir.mkdir(parents=True, exist_ok=True)
    video_out = bundle_dir / f"{src.stem}_{preset.key}.mp4"
    thumb_out = bundle_dir / "thumbnail.jpg"
    caption_out = bundle_dir / "caption.txt"
    meta_out = bundle_dir / "metadata.json"

    src_w, src_h, src_dur = _probe_basic(src)
    src_mb = src.stat().st_size / (1024 * 1024)
    needs_trim = src_dur > preset.max_duration_sec
    needs_scale = (src_w != preset.width) or (src_h != preset.height)
    needs_shrink = src_mb > preset.max_size_mb

    if not reencode and not (needs_trim or needs_scale or needs_shrink):
        shutil.copy2(src, video_out)
    elif not (needs_trim or needs_scale or needs_shrink):
        shutil.copy2(src, video_out)
    else:
        vf = (
            f"scale={preset.width}:{preset.height}:force_original_aspect_ratio=increase,"
            f"crop={preset.width}:{preset.height},fps={preset.fps},format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src),
        ]
        if needs_trim:
            cmd.extend(["-t", str(preset.max_duration_sec)])
        cmd.extend([
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast",
            "-b:v", preset.video_bitrate, "-maxrate", preset.video_bitrate, "-bufsize", "12M",
            "-c:a", "aac", "-b:a", preset.audio_bitrate,
            "-movflags", "+faststart",
            str(video_out),
        ])
        subprocess.run(cmd, check=True, timeout=240)

    _, _, out_dur = _probe_basic(video_out)
    out_mb = video_out.stat().st_size / (1024 * 1024)

    # Extract cover thumbnail at 25% of duration
    thumb_ts = max(0.2, min(out_dur - 0.2, out_dur * 0.25)) if out_dur > 0.5 else 0.0
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{thumb_ts:.2f}",
            "-i", str(video_out),
            "-frames:v", "1", "-q:v", "2",
            str(thumb_out),
        ],
        check=True,
        timeout=30,
    )

    caption_lines = [
        f"PLATFORM: {preset.display_name} ({preset.aspect_ratio}, {preset.width}x{preset.height})",
        f"PUBLISHING MODE: {'Approval-gated API or manual' if preset.auto_publish_supported else 'Manual upload (approval required)'}",
        "",
    ]
    if meta.title:
        caption_lines.extend([f"TITLE ({len(meta.title)}/{preset.title_max_chars}):", meta.title, ""])
    caption_lines.extend([
        f"CAPTION / DESCRIPTION ({len(meta.description)}/{preset.description_max_chars}):",
        meta.description,
        "",
        f"HASHTAGS ({len(meta.hashtags)}/{preset.max_hashtags}): {' '.join(meta.hashtags)}",
        "",
        f"SAFE ZONES (px): {json.dumps(preset.safe_zone)}",
        f"OFFICIAL API NOTE: {preset.api_requirements_summary}",
    ])
    caption_out.write_text("\n".join(caption_lines), encoding="utf-8")

    bundle = ExportBundle(
        platform=preset.key,
        bundle_dir=bundle_dir,
        video_path=video_out,
        caption_path=caption_out,
        thumbnail_path=thumb_out,
        metadata_path=meta_out,
        metadata=meta,
        preset=preset,
        size_mb=out_mb,
        duration_sec=out_dur,
    )
    meta_out.write_text(json.dumps(bundle.to_dict(), indent=2), encoding="utf-8")
    return bundle
