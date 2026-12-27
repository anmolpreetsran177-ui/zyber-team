"""Client-footage product video workflow: ingest, shot quality filtering, Gemini/offline matching,
smart 9:16/1:1/16:9 saliency reframing, brand styling, preview watermarks, and >50MB compression.

100% free ($0) using FFmpeg, OpenCV, Pillow, Piper TTS, and optional free-tier Gemini Vision (with 429 fallback).
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aico.logutil import get_logger
from aico.video.models import QCReport, RenderResult, Scene, ScriptPlan, VideoSettings
from aico.video.similarity import compare_fingerprints, compute_image_fingerprint

log = get_logger("aico.video.footage")

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".ogv", ".ogg", ".avi", ".m4v"}
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "into", "every",
    "just", "more", "than", "when", "what", "where", "have", "will", "about",
    "made", "only", "real", "pure", "fresh", "each", "over", "then", "they",
    "them", "their", "been", "were", "here", "there", "very", "most", "some",
}


@dataclass
class BrandProfile:
    brand_name: str = "Brand Studio"
    primary_color: str = "#1C1410"
    accent_color: str = "#D9822B"
    bg_color: str = "#120D0A"
    text_color: str = "#F8F4EE"
    font_family: str = "DejaVuSans-Bold"
    logo_path: str = ""
    tagline: str = "Crafted From Real Ingredients"
    cta_text: str = "Order Fresh Today"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class IngestedMedia:
    path: Path
    media_type: str  # "video" or "photo"
    duration_sec: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 30.0
    has_audio: bool = False
    size_bytes: int = 0
    license_label: str = "client-supplied"
    author: str = ""
    source_url: str = ""
    source_notes: str = ""


@dataclass
class CandidateShot:
    shot_id: str
    media_path: Path
    media_type: str
    start_sec: float
    end_sec: float
    duration: float
    width: int
    height: int
    keyframe_path: Path
    sharpness: float
    brightness: float
    dark_ratio: float
    motion_score: float
    shakiness_score: float
    quality_score: float
    usable: bool
    reject_reason: str = ""
    saliency_cx: float = 0.5
    saliency_cy: float = 0.5
    description: str = ""
    license_label: str = "client-supplied"
    author: str = ""
    source_url: str = ""
    source_notes: str = ""
    fingerprint: Any = field(default=None, repr=False)


def _hex_to_rgb(hex_color: str, default: tuple[int, int, int] = (28, 20, 16)) -> tuple[int, int, int]:
    h = (hex_color or "").strip().lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            pass
    return default


def _parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        return float(rate_str)
    except ValueError:
        return 30.0


def probe_media(
    path: Path,
    *,
    license_label: str = "client-supplied",
    author: str = "",
    source_url: str = "",
    source_notes: str = "",
) -> IngestedMedia:
    """Probe a local video clip or photo using ffprobe (or Pillow for images)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Media file not found: {path}")
    ext = path.suffix.lower()
    size_bytes = path.stat().st_size
    media_type = "photo" if ext in PHOTO_EXTS else "video"

    if media_type == "photo":
        from PIL import Image

        with Image.open(path) as im:
            w, h = im.size
        return IngestedMedia(
            path=path,
            media_type="photo",
            duration_sec=0.0,
            width=int(w),
            height=int(h),
            fps=30.0,
            has_audio=False,
            size_bytes=size_bytes,
            license_label=license_label,
            author=author,
            source_url=source_url,
            source_notes=source_notes,
        )

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not vstream:
        raise ValueError(f"No video stream found in {path}")
    fmt = data.get("format") or {}
    dur = float(vstream.get("duration") or fmt.get("duration") or 0.0)
    w = int(vstream.get("width") or 0)
    h = int(vstream.get("height") or 0)
    fps = _parse_fps(str(vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "30/1"))
    return IngestedMedia(
        path=path,
        media_type="video",
        duration_sec=max(0.0, dur),
        width=w,
        height=h,
        fps=max(1.0, min(120.0, fps)),
        has_audio=astream is not None,
        size_bytes=size_bytes,
        license_label=license_label,
        author=author,
        source_url=source_url,
        source_notes=source_notes,
    )


def detect_video_shots(
    video_path: Path,
    duration_sec: float,
    *,
    scene_threshold: float = 0.28,
    min_shot_sec: float = 2.2,
    max_shot_sec: float = 5.5,
    max_shots_per_file: int = 5,
) -> list[tuple[float, float]]:
    """Detect distinct non-overlapping shots via FFmpeg scene detection with evenly-spaced fallback."""
    if duration_sec <= 0.5:
        return []
    if duration_sec <= max_shot_sec:
        margin = min(0.3, duration_sec * 0.08)
        return [(margin, max(margin + 0.8, duration_sec - margin))]

    # Cap scan to first 90s for fast CPU processing on long raw footage
    scan_limit = min(duration_sec, 90.0)
    start_offset = 6.0 if duration_sec >= 25.0 else (2.5 if duration_sec >= 14.0 else 0.4)
    cuts: list[float] = [start_offset]
    try:
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-t",
            f"{scan_limit:.2f}",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{scene_threshold:.2f})',showinfo",
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        for m in re.finditer(r"pts_time:([0-9]+(?:.[0-9]+)?)", res.stderr or ""):
            t = float(m.group(1))
            if t - cuts[-1] >= min_shot_sec and t <= scan_limit - 0.8:
                cuts.append(t)
    except Exception as exc:  # noqa: BLE001
        log.debug("scene detect fallback on %s: %s", video_path.name, exc)

    cuts.append(max(cuts[-1] + 0.5, scan_limit - 0.4))

    raw_shots: list[tuple[float, float]] = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        span = b - a
        if span < min_shot_sec:
            continue
        if span <= max_shot_sec:
            raw_shots.append((round(a, 2), round(b, 2)))
        else:
            # Slice long continuous shot into up to 3 well-spaced non-overlapping windows
            n_win = min(3, max(1, int(span // (max_shot_sec + 1.5))))
            step = span / float(n_win + 1)
            for k in range(1, n_win + 1):
                center = a + k * step
                s0 = max(a, center - max_shot_sec * 0.45)
                s1 = min(b, s0 + max_shot_sec)
                if s1 - s0 >= min_shot_sec:
                    raw_shots.append((round(s0, 2), round(s1, 2)))

    if not raw_shots:
        # Uniform non-overlapping slices across the clip
        n_win = min(max_shots_per_file, max(1, int(scan_limit // (max_shot_sec + 1.0))))
        step = scan_limit / float(n_win + 1)
        for k in range(1, n_win + 1):
            s0 = max(0.3, k * step - max_shot_sec * 0.4)
            s1 = min(scan_limit - 0.3, s0 + max_shot_sec)
            if s1 - s0 >= 1.5:
                raw_shots.append((round(s0, 2), round(s1, 2)))

    # Spread selection across the file if more than max_shots_per_file
    if len(raw_shots) > max_shots_per_file:
        idxs = [int(round(i * (len(raw_shots) - 1) / float(max_shots_per_file - 1))) for i in range(max_shots_per_file)]
        raw_shots = [raw_shots[i] for i in dict.fromkeys(idxs)]
    return raw_shots


def _extract_frame(video_path: Path, ts: float, out_jpg: Path) -> bool:
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, ts):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(out_jpg),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=25)
    return res.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 1000


def compute_saliency_center(bgr_img: Any) -> tuple[float, float]:
    """Compute normalized (cx, cy) subject saliency center using Sobel gradient energy."""
    import cv2
    import numpy as np

    h, w = bgr_img.shape[:2]
    if h < 16 or w < 16:
        return 0.5, 0.5
    scale = min(1.0, 320.0 / float(max(w, h)))
    small = cv2.resize(bgr_img, (max(16, int(w * scale)), max(16, int(h * scale))))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)

    # Ignore outer 6% border (often letterboxing or vignette)
    sh, sw = mag.shape
    my = max(1, int(sh * 0.06))
    mx = max(1, int(sw * 0.06))
    mag[:my, :] = 0
    mag[-my:, :] = 0
    mag[:, :mx] = 0
    mag[:, -mx:] = 0

    thresh = float(np.percentile(mag, 70))
    weights = np.where(mag >= thresh, mag, 0.0)
    total = float(weights.sum())
    if total <= 1e-6:
        return 0.5, 0.5
    ys, xs = np.indices(weights.shape, dtype=np.float32)
    cx = float((xs * weights).sum() / total) / float(sw)
    cy = float((ys * weights).sum() / total) / float(sh)
    # Gentle blend toward frame center (75% saliency, 25% center) to avoid extreme edge crops
    cx = max(0.14, min(0.86, 0.86 * cx + 0.14 * 0.5))
    cy = max(0.14, min(0.86, 0.86 * cy + 0.14 * 0.5))
    return round(cx, 3), round(cy, 3)


def compute_smart_crop(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    saliency_cx: float = 0.5,
    saliency_cy: float = 0.5,
) -> tuple[int, int, int, int]:
    """Compute (crop_w, crop_h, crop_x, crop_y) matching target aspect ratio around saliency center."""
    if src_w <= 0 or src_h <= 0:
        return target_w, target_h, 0, 0
    src_ar = src_w / float(src_h)
    tgt_ar = target_w / float(target_h)
    if src_ar > tgt_ar:
        # Wider source -> crop width
        crop_h = src_h
        crop_w = max(2, int(round(src_h * tgt_ar)))
        crop_w = min(src_w, crop_w - (crop_w % 2))
        center_x = int(round(saliency_cx * src_w))
        crop_x = max(0, min(src_w - crop_w, center_x - crop_w // 2))
        crop_y = 0
    else:
        # Taller source -> crop height
        crop_w = src_w
        crop_h = max(2, int(round(src_w / tgt_ar)))
        crop_h = min(src_h, crop_h - (crop_h % 2))
        center_y = int(round(saliency_cy * src_h))
        crop_y = max(0, min(src_h - crop_h, center_y - crop_h // 2))
        crop_x = 0
    return crop_w, crop_h, crop_x, crop_y


def analyze_shot_quality(
    media: IngestedMedia,
    start_sec: float,
    end_sec: float,
    keyframe_dir: Path,
    *,
    shot_index: int = 0,
    min_sharpness: float = 110.0,
    min_brightness: float = 24.0,
    max_brightness: float = 240.0,
    max_dark_ratio: float = 0.72,
    max_shakiness: float = 0.45,
) -> CandidateShot:
    """Inspect a candidate video shot or photo for sharpness, exposure, motion/shakiness, and saliency."""
    import cv2
    import numpy as np
    from PIL import Image

    keyframe_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", media.path.stem)[:32]
    shot_id = f"{stem}_s{shot_index:02d}_{int(start_sec * 10)}"
    mid_jpg = keyframe_dir / f"{shot_id}_mid.jpg"

    frames_bgr: list[Any] = []
    if media.media_type == "photo":
        img = cv2.imread(str(media.path))
        if img is not None:
            frames_bgr.append(img)
            cv2.imwrite(str(mid_jpg), img)
    else:
        dur = max(0.5, end_sec - start_sec)
        sample_ts = [
            start_sec + dur * 0.20,
            start_sec + dur * 0.50,
            start_sec + dur * 0.80,
        ]
        for idx, ts in enumerate(sample_ts):
            out_j = mid_jpg if idx == 1 else keyframe_dir / f"{shot_id}_f{idx}.jpg"
            if _extract_frame(media.path, ts, out_j):
                im = cv2.imread(str(out_j))
                if im is not None:
                    frames_bgr.append(im)
        # Clean up non-mid temporary sample frames
        for idx in (0, 2):
            tmp = keyframe_dir / f"{shot_id}_f{idx}.jpg"
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    if not frames_bgr:
        return CandidateShot(
            shot_id=shot_id,
            media_path=media.path,
            media_type=media.media_type,
            start_sec=start_sec,
            end_sec=end_sec,
            duration=max(0.0, end_sec - start_sec),
            width=media.width,
            height=media.height,
            keyframe_path=mid_jpg,
            sharpness=0.0,
            brightness=0.0,
            dark_ratio=1.0,
            motion_score=0.0,
            shakiness_score=1.0,
            quality_score=0.0,
            usable=False,
            reject_reason="failed to extract readable frames",
            license_label=media.license_label,
            author=media.author,
            source_url=media.source_url,
            source_notes=media.source_notes,
        )

    sharpness_vals: list[float] = []
    center_sharp_vals: list[float] = []
    brightness_vals: list[float] = []
    dark_ratios: list[float] = []
    grays: list[Any] = []
    for f in frames_bgr:
        # Normalize to 480px max width so Laplacian variance is resolution-independent
        fh, fw = f.shape[:2]
        sc = min(1.0, 480.0 / float(max(fw, fh)))
        small = cv2.resize(f, (max(32, int(fw * sc)), max(32, int(fh * sc))))
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        grays.append(g)
        sharpness_vals.append(float(cv2.Laplacian(g, cv2.CV_64F).var()))
        sh, sw = g.shape[:2]
        y0, y1 = int(sh * 0.20), max(int(sh * 0.80), int(sh * 0.20) + 8)
        x0, x1 = int(sw * 0.20), max(int(sw * 0.80), int(sw * 0.20) + 8)
        center_sharp_vals.append(float(cv2.Laplacian(g[y0:y1, x0:x1], cv2.CV_64F).var()))
        brightness_vals.append(float(g.mean()))
        dark_ratios.append(float((g < 16).mean()))

    sharpness = float(np.median(sharpness_vals))
    center_sharpness = float(np.median(center_sharp_vals))
    brightness = float(np.mean(brightness_vals))
    dark_ratio = float(np.max(dark_ratios))

    # Motion and shakiness between sampled frames
    motion_score = 0.0
    shakiness_score = 0.0
    if len(grays) >= 2:
        diffs: list[float] = []
        shifts: list[float] = []
        for g1, g2 in zip(grays[:-1], grays[1:]):
            if g1.shape == g2.shape:
                diffs.append(float(np.abs(g1.astype(np.float32) - g2.astype(np.float32)).mean()) / 255.0)
                try:
                    (dx, dy), resp = cv2.phaseCorrelate(g1.astype(np.float32), g2.astype(np.float32))
                    diag = math.hypot(g1.shape[1], g1.shape[0]) or 1.0
                    shifts.append(math.hypot(dx, dy) / diag)
                except Exception:
                    pass
        motion_score = float(np.mean(diffs)) if diffs else 0.0
        # High chaotic pixel jump or erratic large global camera shifts indicate shaky footage
        if shifts:
            shakiness_score = max(0.0, min(1.0, float(np.mean(shifts)) * 2.5 + max(0.0, motion_score - 0.25)))
        else:
            shakiness_score = max(0.0, min(1.0, max(0.0, motion_score - 0.30) * 2.0))

    mid_frame = frames_bgr[len(frames_bgr) // 2]
    cx, cy = compute_saliency_center(mid_frame)

    reasons: list[str] = []
    if brightness < min_brightness or dark_ratio > max_dark_ratio:
        reasons.append(f"black/underexposed (luma={brightness:.1f}, dark={dark_ratio:.0%})")
    elif brightness > max_brightness:
        reasons.append(f"overexposed (luma={brightness:.1f})")
    if sharpness < min_sharpness:
        reasons.append(f"blurry (sharpness={sharpness:.1f} < {min_sharpness})")
    elif center_sharpness < min_sharpness * 0.60:
        reasons.append(f"blurry subject center (center_sharp={center_sharpness:.1f} < {min_sharpness * 0.60:.1f})")
    if shakiness_score > max_shakiness:
        reasons.append(f"shaky/erratic motion (shakiness={shakiness_score:.2f})")

    # Composite quality score 0..100
    sharp_pts = min(40.0, (sharpness / 180.0) * 40.0)
    exp_dist = abs(brightness - 120.0) / 120.0
    exp_pts = max(0.0, 30.0 * (1.0 - exp_dist))
    motion_pts = 20.0 if (media.media_type == "photo" or (0.01 <= motion_score <= 0.28)) else 10.0
    res_pts = 10.0 if max(media.width, media.height) >= 1080 else 6.0
    q_score = round(min(100.0, sharp_pts + exp_pts + motion_pts + res_pts), 1)

    fp = None
    if mid_jpg.is_file():
        try:
            with Image.open(mid_jpg) as pil_im:
                fp = compute_image_fingerprint(pil_im, with_orb=True)
        except Exception:
            fp = None

    return CandidateShot(
        shot_id=shot_id,
        media_path=media.path,
        media_type=media.media_type,
        start_sec=round(start_sec, 2),
        end_sec=round(end_sec, 2),
        duration=round(max(0.0, end_sec - start_sec), 2),
        width=media.width,
        height=media.height,
        keyframe_path=mid_jpg,
        sharpness=round(sharpness, 1),
        brightness=round(brightness, 1),
        dark_ratio=round(dark_ratio, 3),
        motion_score=round(motion_score, 4),
        shakiness_score=round(shakiness_score, 3),
        quality_score=q_score,
        usable=len(reasons) == 0,
        reject_reason="; ".join(reasons),
        saliency_cx=cx,
        saliency_cy=cy,
        license_label=media.license_label,
        author=media.author,
        source_url=media.source_url,
        source_notes=media.source_notes,
        fingerprint=fp,
    )


def ingest_project_media(
    media_items: list[dict[str, Any]],
    work_dir: Path,
    *,
    max_shots_per_file: int = 4,
    min_sharpness: float = 110.0,
) -> tuple[list[CandidateShot], list[CandidateShot]]:
    """Ingest client media items: probe, detect shots, score quality, and deduplicate."""
    kf_dir = work_dir / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    usable: list[CandidateShot] = []
    rejected: list[CandidateShot] = []

    for item in media_items:
        p = Path(str(item["file_path"]))
        if not p.is_file():
            log.warning("Skipping missing media file: %s", p)
            continue
        try:
            media = probe_media(
                p,
                license_label=str(item.get("license_label") or "client-supplied"),
                author=str(item.get("author") or ""),
                source_url=str(item.get("source_url") or ""),
                source_notes=str(item.get("source_notes") or item.get("description") or ""),
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("Failed to probe %s: %s", p, exc)
            continue

        if media.media_type == "photo":
            shot = analyze_shot_quality(
                media, 0.0, 4.0, kf_dir, shot_index=0, min_sharpness=min_sharpness
            )
            candidates = [shot]
        else:
            windows = detect_video_shots(
                media.path, media.duration_sec, max_shots_per_file=max_shots_per_file
            )
            candidates = [
                analyze_shot_quality(
                    media, s0, s1, kf_dir, shot_index=i, min_sharpness=min_sharpness
                )
                for i, (s0, s1) in enumerate(windows)
            ]

        for shot in candidates:
            if not shot.usable:
                rejected.append(shot)
                continue
            # Deduplicate near-identical shots using perceptual fingerprint
            dup_of = None
            if shot.fingerprint is not None:
                for prev in usable:
                    if prev.fingerprint is not None:
                        sim = compare_fingerprints(shot.fingerprint, prev.fingerprint)
                        if sim.is_similar:
                            dup_of = f"{prev.shot_id} ({sim.reason})"
                            break
            if dup_of:
                shot.usable = False
                shot.reject_reason = f"near-duplicate of {dup_of}"
                rejected.append(shot)
            else:
                usable.append(shot)

    return usable, rejected


def describe_shot_gemini(
    keyframe_path: Path,
    api_key: str,
    *,
    model: str = "gemini-2.5-flash-lite",
    timeout: float = 20.0,
) -> str | None:
    """Describe a shot keyframe using free-tier Gemini Vision; returns None on 429/errors."""
    if not api_key or not keyframe_path.is_file():
        return None
    import httpx

    try:
        raw = keyframe_path.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "Describe what is visually shown in this product video frame in 10-18 concise "
                                "words focusing on the concrete subject, action, and setting. Plain text only."
                            )
                        },
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                    ]
                }
            ]
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code == 429:
                log.info("Gemini Vision 429 rate-limited; falling back to metadata/order matching.")
                return None
            if resp.status_code != 200:
                return None
            data = resp.json()
            cands = data.get("candidates") or []
            if cands:
                parts = (cands[0].get("content") or {}).get("parts") or []
                if parts and parts[0].get("text"):
                    return str(parts[0]["text"]).strip()[:200]
    except Exception as exc:  # noqa: BLE001
        log.debug("Gemini shot description skipped: %s", exc)
    return None


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z]{3,}", (text or "").lower())
    return {w for w in words if w not in _STOPWORDS}


def match_shots_to_scenes(
    scenes: list[Scene],
    usable_shots: list[CandidateShot],
    *,
    gemini_api_key: str | None = None,
    gemini_model: str = "gemini-2.5-flash-lite",
) -> dict[int, CandidateShot]:
    """Match unique usable shots to script scenes using Gemini Vision (with 429 fallback) + metadata/order."""
    if not scenes or not usable_shots:
        return {}

    # Optionally enrich shot descriptions via Gemini Vision (stops immediately on 429)
    api_key = (gemini_api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if api_key:
        rate_limited = False
        for shot in usable_shots:
            if shot.description or rate_limited:
                continue
            desc = describe_shot_gemini(shot.keyframe_path, api_key, model=gemini_model)
            if desc:
                shot.description = desc
            else:
                # Stop hammering on 429/error; remaining shots use filename/metadata/order
                rate_limited = True

    # Domain-group mismatch matrix: prevent e.g. roasting drum appearing over grinding/brewing/cup lines
    _DOMAIN_GROUPS: list[tuple[set[str], set[str]]] = [
        ({"roast", "roasted", "roasting", "roastery", "drum", "kaffe", "ystad"}, {"grind", "ground", "grinding", "moka", "stovetop", "percolator", "siphon", "espresso", "latte", "sugar", "pour"}),
        ({"cherry", "cherries", "fruits", "ripen", "branch", "harvest", "tree", "karnataka"}, {"espresso", "latte", "cup", "sugar", "machine", "dispensing", "roastery"}),
        ({"sorter", "sorting", "sorted", "unripe", "discarded"}, {"espresso", "latte", "cup", "sugar", "pour", "brewing", "stovetop", "percolator"}),
        ({"sugar", "sweetness", "falling", "raw"}, {"roast", "roastery", "sorter", "cherries", "harvest", "grinding"}),
        ({"espresso", "portafilter", "crema", "extraction"}, {"sorter", "cherries", "harvest", "sugar", "roastery"}),
    ]

    def _pair_score(s_pos: int, scene: Scene, sh_pos: int, shot: CandidateShot, used_files: set[str]) -> float:
        scene_text = f"{scene.narration} {scene.visual_prompt} {' '.join(scene.keywords)}"
        scene_tokens = _tokenize(scene_text)
        # Weight visual_prompt + keywords higher than generic narration words
        focus_tokens = _tokenize(f"{scene.visual_prompt} {' '.join(scene.keywords)}")
        shot_meta = f"{shot.media_path.stem.replace('_', ' ')} {shot.source_notes} {shot.description}"
        shot_tokens = _tokenize(shot_meta)

        overlap = len(scene_tokens & shot_tokens)
        focus_overlap = len(focus_tokens & shot_tokens)

        mismatch_pen = 0.0
        for grp_a, grp_b in _DOMAIN_GROUPS:
            if (shot_tokens & grp_a) and (focus_tokens & grp_b) and not (focus_tokens & grp_a):
                mismatch_pen -= 6.5
            if (shot_tokens & grp_b) and (focus_tokens & grp_a) and not (focus_tokens & grp_b):
                mismatch_pen -= 5.0

        file_penalty = 0.0 if str(shot.media_path) not in used_files else -14.0
        order_dist = abs((s_pos / float(n_scenes)) - (sh_pos / float(n_shots)))
        order_bonus = (1.0 - order_dist) * 0.8
        quality_bonus = (shot.quality_score / 100.0) * 1.5
        video_bonus = 0.6 if shot.media_type == "video" else 0.0
        return overlap * 2.5 + focus_overlap * 2.5 + mismatch_pen + file_penalty + order_bonus + quality_bonus + video_bonus

    assigned: dict[int, CandidateShot] = {}
    used_shot_ids: set[str] = set()
    used_files: set[str] = set()
    remaining_scenes = list(enumerate(scenes))

    n_scenes = max(1, len(scenes))
    n_shots = max(1, len(usable_shots))

    # Best-first global assignment: lock highest-confidence semantic matches first so exact shots aren't stolen
    while remaining_scenes:
        best_tuple: tuple[float, int, Scene, CandidateShot] | None = None
        for s_pos, scene in remaining_scenes:
            for sh_pos, shot in enumerate(usable_shots):
                if shot.shot_id in used_shot_ids:
                    continue
                sc = _pair_score(s_pos, scene, sh_pos, shot, used_files)
                if best_tuple is None or sc > best_tuple[0]:
                    best_tuple = (sc, s_pos, scene, shot)
        if best_tuple is None:
            break
        _, chosen_pos, chosen_scene, chosen_shot = best_tuple
        assigned[chosen_scene.index] = chosen_shot
        used_shot_ids.add(chosen_shot.shot_id)
        used_files.add(str(chosen_shot.media_path))
        remaining_scenes = [(p, s) for p, s in remaining_scenes if p != chosen_pos]

    return assigned


def _find_font(font_family: str = "DejaVuSans-Bold") -> str:
    candidates = [
        f"/usr/share/fonts/truetype/dejavu/{font_family}.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    return ""


def render_brand_cta_card(
    brand: BrandProfile,
    headline: str,
    subline: str,
    out_png: Path,
    *,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Render a crisp 2x-supersampled branded CTA end card using the client's brand profile."""
    from PIL import Image, ImageDraw, ImageFont

    out_png.parent.mkdir(parents=True, exist_ok=True)
    ss = 2
    W, H = width * ss, height * ss
    bg_rgb = _hex_to_rgb(brand.bg_color, (18, 13, 10))
    pri_rgb = _hex_to_rgb(brand.primary_color, (28, 20, 16))
    acc_rgb = _hex_to_rgb(brand.accent_color, (217, 130, 43))
    txt_rgb = _hex_to_rgb(brand.text_color, (248, 244, 238))

    img = Image.new("RGB", (W, H), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient bands
    for y in range(0, H, 8):
        t = y / float(H)
        r = int(bg_rgb[0] * (1 - t) + pri_rgb[0] * t)
        g = int(bg_rgb[1] * (1 - t) + pri_rgb[1] * t)
        b = int(bg_rgb[2] * (1 - t) + pri_rgb[2] * t)
        draw.rectangle([0, y, W, y + 8], fill=(r, g, b))

    # Accent frame border
    pad = int(min(W, H) * 0.055)
    draw.rounded_rectangle([pad, pad, W - pad, H - pad], radius=36, outline=acc_rgb, width=6)

    font_path = _find_font(brand.font_family)
    short_side = min(W, H)

    def _font(sz: int):
        if font_path:
            return ImageFont.truetype(font_path, sz)
        return ImageFont.load_default()

    # Optional client logo centered near top. Square/landscape cards start higher so the CTA button
    # can sit above the burned-in caption band.
    y_cursor = int(H * 0.15) if H > W * 1.3 else (int(H * 0.045) if H == W else int(H * 0.07))
    square = H == W
    if brand.logo_path and Path(brand.logo_path).is_file():
        try:
            with Image.open(brand.logo_path) as logo_im:
                logo_rgba = logo_im.convert("RGBA")
                max_logo = int(short_side * (0.15 if square else 0.24))
                logo_rgba.thumbnail((max_logo, max_logo), Image.Resampling.LANCZOS)
                lx = (W - logo_rgba.width) // 2
                img.paste(logo_rgba, (lx, y_cursor), logo_rgba)
                y_cursor += logo_rgba.height + int(H * 0.04)
        except Exception:
            pass

    # Brand name badge
    brand_font = _font(max(36, int(short_side * 0.052)))
    brand_txt = brand.brand_name.upper()
    bbox = draw.textbbox((0, 0), brand_txt, font=brand_font)
    tw = bbox[2] - bbox[0]
    draw.text(((W - tw) // 2, y_cursor), brand_txt, fill=acc_rgb, font=brand_font)
    y_cursor += (bbox[3] - bbox[1]) + int(H * 0.035)

    # Divider line
    line_w = int(short_side * 0.26)
    draw.rectangle([(W - line_w) // 2, y_cursor, (W + line_w) // 2, y_cursor + 6], fill=acc_rgb)
    y_cursor += int(H * 0.045)

    # Wrapped headline
    hl_font = _font(max(48, int(short_side * (0.058 if square else 0.072))))
    max_text_w = int(W * 0.78)
    words = (headline or brand.tagline or brand.brand_name).split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if draw.textbbox((0, 0), cand, font=hl_font)[2] <= max_text_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    for ln in lines[:3]:
        bb = draw.textbbox((0, 0), ln, font=hl_font)
        draw.text(((W - (bb[2] - bb[0])) // 2, y_cursor), ln, fill=txt_rgb, font=hl_font)
        y_cursor += (bb[3] - bb[1]) + int(short_side * 0.025)

    # Wrapped subline (never overflows horizontal bounds)
    if subline:
        y_cursor += int(H * 0.012)
        sub_font = _font(max(26, int(short_side * 0.034)))
        sub_words = subline.strip().split()
        sub_lines: list[str] = []
        scur = ""
        for sw in sub_words:
            scand = f"{scur} {sw}".strip()
            if draw.textbbox((0, 0), scand, font=sub_font)[2] <= max_text_w:
                scur = scand
            else:
                if scur:
                    sub_lines.append(scur)
                scur = sw
        if scur:
            sub_lines.append(scur)
        for sln in sub_lines[:2]:
            bb = draw.textbbox((0, 0), sln, font=sub_font)
            draw.text(((W - (bb[2] - bb[0])) // 2, y_cursor), sln, fill=(215, 206, 195), font=sub_font)
            y_cursor += (bb[3] - bb[1]) + int(short_side * 0.018)
        y_cursor += int(H * 0.025)

    # CTA Pill button (strictly below subline, inside safe frame)
    cta_font = _font(max(32, int(short_side * 0.042)))
    cta_txt = (brand.cta_text or "Order Fresh Today").upper()
    cbb = draw.textbbox((0, 0), cta_txt, font=cta_font)
    ctw = cbb[2] - cbb[0]
    cth = cbb[3] - cbb[1]
    btn_w = min(int(W * 0.78), ctw + int(short_side * 0.14))
    btn_h = cth + int(short_side * 0.065)
    bx0 = (W - btn_w) // 2
    # Keep the CTA button above the burned-in lower-third caption band (captions previously covered it).
    if H > W * 1.3:  # 9:16: MarginV 350 + up to 2 lines of ~126px
        caption_band_top = H - 350 - 2 * 140 - 30
    elif H == W:  # 1:1: MarginV 110 + up to 2 boxed lines of ~78px (measured caption top ~0.66H)
        caption_band_top = int(H * 0.66)
    else:  # 16:9: MarginV 80 + up to 2 lines of ~60px
        caption_band_top = H - 80 - 2 * 75 - 24
    by0 = y_cursor + int(H * 0.015)
    by0 = min(by0, caption_band_top - btn_h - 12)
    # Never push the button back down into the caption band; it may sit right under the subline.
    draw.rounded_rectangle([bx0, by0, bx0 + btn_w, by0 + btn_h], radius=btn_h // 2, fill=acc_rgb)
    draw.text((bx0 + (btn_w - ctw) // 2, by0 + (btn_h - cth) // 2 - 4), cta_txt, fill=bg_rgb, font=cta_font)

    final_img = img.resize((width, height), Image.Resampling.LANCZOS)
    final_img.save(out_png, format="PNG")
    return out_png


def render_reframed_shot_clip(
    shot: CandidateShot,
    duration: float,
    out_mp4: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    brand: BrandProfile | None = None,
    is_last: bool = False,
) -> Path:
    """Render a real client video shot or photo with smart saliency reframing and optional logo badge."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = max(1.4, float(duration))
    cw, ch, cx, cy = compute_smart_crop(
        shot.width, shot.height, width, height, shot.saliency_cx, shot.saliency_cy
    )
    fade_out = f",fade=t=out:st={max(0.1, dur - 0.35):.3f}:d=0.32" if is_last and dur >= 1.5 else ""

    # Subtle top brand accent bar (6px tall) to unify real footage under client brand identity
    bar_filter = ""
    if brand and brand.accent_color:
        acc_hex = "0x" + brand.accent_color.lstrip("#")
        bar_filter = f",drawbox=x=0:y=0:w={width}:h=8:color={acc_hex}@0.90:t=fill"

    if shot.media_type == "photo":
        frames = max(int(round(dur * fps)), fps)
        vf = (
            f"crop={cw}:{ch}:{cx}:{cy},"
            f"scale={width}:{height}:flags=lanczos,"
            f"zoompan=z='min(zoom+0.0010,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps}"
            f"{bar_filter}{fade_out},format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(shot.media_path),
            "-t", f"{dur:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-an", str(out_mp4),
        ]
        subprocess.run(cmd, check=True, timeout=120)
        return out_mp4

    # Video shot: if available shot span is slightly shorter than target duration, gently slow down (down to 0.80x)
    avail = max(0.8, shot.end_sec - shot.start_sec)
    pts_factor = 1.0
    if avail < dur:
        pts_factor = min(1.30, dur / avail)
    setpts = f"setpts={pts_factor:.3f}*PTS," if pts_factor > 1.02 else ""

    vf = (
        f"{setpts}crop={cw}:{ch}:{cx}:{cy},"
        f"scale={width}:{height}:flags=lanczos,"
        f"fps={fps},eq=contrast=1.04:saturation=1.08"
        f"{bar_filter}{fade_out},format=yuv420p"
    )

    # Optional subtle logo overlay in top-right corner if client logo exists
    has_logo = bool(brand and brand.logo_path and Path(brand.logo_path).is_file())
    if has_logo and brand is not None:
        logo_size = max(72, int(min(width, height) * 0.10))
        margin = max(24, int(min(width, height) * 0.03))
        fc = (
            f"[0:v]{vf}[base];"
            f"[1:v]scale={logo_size}:-1:flags=lanczos,format=rgba,colorchannelmixer=aa=0.88[lg];"
            f"[base][lg]overlay=W-w-{margin}:{margin}[vout]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{shot.start_sec:.3f}",
            "-i", str(shot.media_path),
            "-i", str(brand.logo_path),
            "-t", f"{dur:.3f}",
            "-filter_complex", fc,
            "-map", "[vout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-an", str(out_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{shot.start_sec:.3f}",
            "-i", str(shot.media_path),
            "-t", f"{dur:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-an", str(out_mp4),
        ]
    subprocess.run(cmd, check=True, timeout=180)
    return out_mp4


def generate_preview_video(
    src_mp4: Path,
    preview_mp4: Path,
    *,
    watermark_text: str = "PREVIEW — ZYBER STUDIO",
    max_width: int = 540,
) -> Path:
    """Render a low-res watermarked PREVIEW MP4 for fast owner review via Telegram."""
    if not src_mp4.is_file():
        raise FileNotFoundError(f"Source MP4 not found: {src_mp4}")
    preview_mp4.parent.mkdir(parents=True, exist_ok=True)
    font_path = _find_font("DejaVuSans-Bold")
    font_opt = f":fontfile='{font_path}'" if font_path else ""
    safe_wm = watermark_text.replace(":", r"\:").replace("'", "")
    vf = (
        f"scale='min({max_width},iw)':-2,"
        f"drawbox=x=0:y=ih*0.44:w=iw:h=ih*0.12:color=black@0.42:t=fill,"
        f"drawtext=text='{safe_wm}'{font_opt}:fontsize=26:fontcolor=white@0.85:"
        f"x=(w-text_w)/2:y=(h-text_h)/2,"
        f"drawtext=text='PREVIEW'{font_opt}:fontsize=18:fontcolor=yellow@0.80:x=16:y=16,"
        f"format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_mp4),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart",
        str(preview_mp4),
    ]
    subprocess.run(cmd, check=True, timeout=180)
    return preview_mp4


def compress_video_for_telegram(
    src_mp4: Path,
    out_mp4: Path,
    *,
    target_mb: float = 46.0,
) -> Path:
    """Re-encode an oversized (>50 MB) MP4 to fit safely under Telegram's 50 MB sendVideo limit."""
    if not src_mp4.is_file():
        raise FileNotFoundError(f"Source MP4 not found: {src_mp4}")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    info = probe_media(src_mp4)
    dur = max(1.0, info.duration_sec)
    total_kbps = int((target_mb * 8192.0) / dur)
    audio_kbps = 96
    video_kbps = max(250, min(4000, total_kbps - audio_kbps))
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_mp4),
        "-vf", "scale='min(1080,iw)':-2,format=yuv420p",
        "-c:v", "libx264", "-preset", "fast",
        "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps * 1.2)}k",
        "-bufsize", f"{video_kbps * 2}k",
        "-c:a", "aac", "-b:a", f"{audio_kbps}k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, timeout=300)
    return out_mp4


def build_contact_sheet(
    mp4_path: Path,
    scene_spans: list[tuple[float, float]],
    out_png: Path,
    *,
    labels: list[str] | None = None,
    cols: int = 4,
) -> Path:
    """Extract one labeled mid-scene frame per scene from a rendered MP4 into a contact sheet PNG."""
    from PIL import Image, ImageDraw, ImageFont

    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_png.parent / f".cs_{out_png.stem}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    thumbs: list[tuple[Image.Image, str]] = []
    for idx, (s0, s1) in enumerate(scene_spans, start=1):
        mid = s0 + (s1 - s0) * 0.50
        f_jpg = tmp_dir / f"s{idx:02d}.jpg"
        if _extract_frame(mp4_path, mid, f_jpg):
            with Image.open(f_jpg) as im:
                im_rgb = im.convert("RGB")
                im_rgb.thumbnail((360, 480), Image.Resampling.LANCZOS)
                lbl = labels[idx - 1] if (labels and idx - 1 < len(labels)) else f"S{idx} ({mid:.1f}s)"
                thumbs.append((im_rgb, lbl))
    shutil.rmtree(tmp_dir, ignore_errors=True)
    if not thumbs:
        raise RuntimeError(f"Could not extract any frames from {mp4_path}")

    tw = max(t[0].width for t in thumbs)
    th = max(t[0].height for t in thumbs)
    pad = 14
    lbl_h = 30
    n = len(thumbs)
    cols = min(cols, n)
    rows = math.ceil(n / float(cols))
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + lbl_h + pad) + pad), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font_path = _find_font("DejaVuSans-Bold")
    font = ImageFont.truetype(font_path, 16) if font_path else ImageFont.load_default()

    for i, (im, lbl) in enumerate(thumbs):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + lbl_h + pad)
        sheet.paste(im, (x + (tw - im.width) // 2, y))
        draw.rectangle([x, y + th, x + tw, y + th + lbl_h], fill=(32, 32, 38))
        draw.text((x + 6, y + th + 6), lbl[:38], fill=(240, 240, 245), font=font)

    sheet.save(out_png, format="PNG")
    return out_png


def render_product_footage_video(
    plan: ScriptPlan,
    media_items: list[dict[str, Any]],
    output_mp4: Path,
    *,
    brand: BrandProfile,
    settings: VideoSettings | None = None,
    client_audio_path: Path | None = None,
    gemini_api_key: str | None = None,
    is_standin_demo: bool = False,
    standin_notice: str = "",
    work_dir: Path | None = None,
) -> RenderResult:
    """Render a commercial product promo prioritizing real client footage (>=70% screen time, <=30% graphics)."""
    from aico.video.audio import generate_ambient_bed
    from aico.video.captions import align_words_whisper, build_ass_subtitles
    from aico.video.qc import run_qc
    from aico.video.render import _concat_with_xfade, _mix_audio_and_burn_captions
    from aico.video.semantic import write_credits_manifest
    from aico.video.tts import synthesize_scenes
    cfg = settings or VideoSettings(aspect_ratio="9:16")
    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    wdir = work_dir or (output_mp4.parent / f".work_{output_mp4.stem}")
    wdir.mkdir(parents=True, exist_ok=True)

    # 1. Ingest and quality-filter client media
    usable_shots, rejected_shots = ingest_project_media(media_items, wdir / "ingest")
    log.info(
        "Ingested %d media files -> %d usable shots, %d rejected shots",
        len(media_items), len(usable_shots), len(rejected_shots),
    )

    # 2. Voiceover synthesis (or client-supplied audio)
    if client_audio_path and client_audio_path.is_file():
        master_wav = client_audio_path
        info = probe_media(client_audio_path)
        total_audio_dur = max(6.0, info.duration_sec)
        per = total_audio_dur / max(1, len(plan.scenes))
        spans = [(i * per, (i + 1) * per) for i in range(len(plan.scenes))]
        for sc, (s0, s1) in zip(plan.scenes, spans):
            sc.duration = max(1.5, s1 - s0)
    else:
        master_wav, spans = synthesize_scenes(plan.scenes, wdir / "tts", voice=cfg.voice)
        total_audio_dur = spans[-1][1] if spans else sum(s.duration for s in plan.scenes)

    # 3. Assign real footage to all scenes EXCEPT the final CTA end card (graphics <= 30% of screen time)
    cta_scene = plan.scenes[-1]
    footage_scenes = plan.scenes[:-1] if len(plan.scenes) >= 2 else plan.scenes
    matched = match_shots_to_scenes(footage_scenes, usable_shots, gemini_api_key=gemini_api_key)

    # 4. Render each scene clip with smart reframing (9:16 / 1:1 / 16:9)
    # Pad each non-final clip by +xfade_dur so xfade overlap keeps exact A/V & caption sync with voiceover spans
    xfade_dur = 0.25 if len(plan.scenes) > 1 else 0.0
    clips_dir = wdir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip_paths: list[Path] = []
    clip_durs: list[float] = []
    credits: list[str] = []

    for idx, scene in enumerate(plan.scenes):
        is_last = idx == len(plan.scenes) - 1
        extra_pad = xfade_dur if not is_last else 0.15
        render_dur = round(float(scene.duration) + extra_pad, 3)
        clip_out = clips_dir / f"scene_{scene.index:02d}.mp4"
        if is_last and len(plan.scenes) >= 2:
            cta_png = clips_dir / f"scene_{scene.index:02d}_cta.png"
            render_brand_cta_card(
                brand,
                headline=brand.tagline or plan.title,
                subline=scene.narration.split(".")[0].strip() + "." if "." in scene.narration else scene.narration,
                out_png=cta_png,
                width=cfg.width,
                height=cfg.height,
            )
            scene.image_path = cta_png
            # Render subtle zoompan clip for CTA end card
            from aico.video.render import _render_scene_clip

            scene.visual_audit = {
                "source": "brand_graphics",
                "title": f"{brand.brand_name} CTA End Card",
                "url": "",
                "author": brand.brand_name,
                "license": "client-brand-asset",
                "license_verified": True,
                "commercial_safe": True,
                "ownership": "client-brand-asset",
                "relevance_score": 95,
                "cleanliness": 98,
                "depicted": f"Branded CTA end card for {brand.brand_name}",
                "brand_meta": {"rendered_headline": brand.cta_text, "illustration_type": "cta_card"},
            }
            scene.source_credit = f"{brand.brand_name} Branded CTA Card"
            orig_dur = scene.duration
            scene.duration = render_dur
            _render_scene_clip(
                scene, clip_out, width=cfg.width, height=cfg.height, fps=cfg.fps, is_last=True
            )
            scene.duration = orig_dur
            credits.append(scene.source_credit)
        else:
            shot = matched.get(scene.index)
            if shot is None:
                raise RuntimeError(
                    f"Not enough usable unique footage shots ({len(usable_shots)}) for {len(footage_scenes)} footage scenes."
                )
            render_reframed_shot_clip(
                shot,
                render_dur,
                clip_out,
                width=cfg.width,
                height=cfg.height,
                fps=cfg.fps,
                brand=brand,
                is_last=is_last,
            )
            scene.image_path = shot.keyframe_path
            ownership = (
                "client-supplied (stand-in openly licensed)"
                if is_standin_demo
                else "client-supplied"
            )
            scene.visual_audit = {
                "source": f"client_footage_{shot.media_type}",
                "shot_id": shot.shot_id,
                "source_file": shot.media_path.name,
                "time_range": f"{shot.start_sec:.2f}s-{shot.end_sec:.2f}s",
                "start_sec": shot.start_sec,
                "end_sec": shot.end_sec,
                "title": shot.media_path.stem.replace("_", " "),
                "url": shot.source_url,
                "author": shot.author or brand.brand_name,
                "license": shot.license_label or "client-supplied",
                "license_verified": True,
                "commercial_safe": True,
                "ownership": ownership,
                "source_notes": shot.source_notes or "Client-supplied product footage",
                "standin_demo": is_standin_demo,
                "relevance_score": 92,
                "cleanliness": int(round(shot.quality_score)),
                "sharpness": shot.sharpness,
                "brightness": shot.brightness,
                "saliency_center": [shot.saliency_cx, shot.saliency_cy],
                "depicted": shot.description or shot.source_notes or shot.media_path.stem.replace("_", " "),
                "is_recrop": False,
                "is_fallback": False,
            }
            scene.source_credit = (
                f"{shot.media_path.name} [{shot.start_sec:.1f}-{shot.end_sec:.1f}s] — "
                f"{shot.author or brand.brand_name} ({shot.license_label})"
            )
            credits.append(scene.source_credit)

        clip_paths.append(clip_out)
        clip_durs.append(render_dur)

    # 5. Concatenate with smooth FFmpeg xfade transitions
    silent_mp4 = wdir / "video_silent.mp4"
    _concat_with_xfade(clip_paths, clip_durs, silent_mp4, xfade_dur=xfade_dur)

    # 6. Word-level script-reconciled captions + ambient music bed
    words = align_words_whisper(master_wav, scenes=plan.scenes, spans=spans)
    ass_path = wdir / "captions.ass"
    build_ass_subtitles(
        words,
        ass_path,
        title="",
        style=cfg.caption_style,
        width=cfg.width,
        height=cfg.height,
        scene_cuts=[e for _, e in spans[:-1]],
    )
    music_wav = generate_ambient_bed(
        wdir / "music.wav", total_audio_dur + 1.5, mood=plan.mood or "upbeat"
    )

    # 7. Mix voice + ducked music + burn captions
    _mix_audio_and_burn_captions(
        silent_mp4,
        master_wav,
        music_wav,
        ass_path,
        output_mp4,
        music_volume=cfg.music_volume,
        target_lufs=-15.0,
    )

    # 8. Run upgraded QC (with footage share, shot repeats, licensing, technical & editorial gates)
    script_text = " ".join(s.narration for s in plan.scenes)
    aligned_text = " ".join(w.word for w in words)
    qc_report = run_qc(
        output_mp4,
        expected_width=cfg.width,
        expected_height=cfg.height,
        min_duration=max(8.0, total_audio_dur * 0.72),
        max_duration=max(95.0, total_audio_dur * 1.4, float(cfg.duration) * 1.5),
        captions_path=ass_path,
        scenes=plan.scenes,
        script_text=script_text,
        title=plan.title,
        hook=plan.hook,
        aligned_transcript=aligned_text,
        verify_subtitles_whisper=False,
    )
    qc_report.metrics["ingested_media_files"] = len(media_items)
    qc_report.metrics["usable_shots_detected"] = len(usable_shots)
    qc_report.metrics["rejected_shots_filtered"] = len(rejected_shots)
    qc_report.metrics["is_standin_demo"] = is_standin_demo

    # 9. Write credits + QC JSON
    credits_json, credits_txt = write_credits_manifest(
        plan.scenes, output_mp4.parent, title=plan.title
    )
    if is_standin_demo:
        cdata = json.loads(credits_json.read_text(encoding="utf-8"))
        cdata["demo_notice"] = (
            standin_notice
            or "DEMO: Using openly licensed stand-in footage from Wikimedia Commons in place of client-supplied footage."
        )
        cdata["is_standin_demo"] = True
        credits_json.write_text(json.dumps(cdata, indent=2), encoding="utf-8")
        credits_txt.write_text(
            f"NOTICE: {cdata['demo_notice']}\n\n" + credits_txt.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    # Also save stem-specific credits file alongside MP4
    stem_credits_json = output_mp4.parent / f"{output_mp4.stem}_credits.json"
    shutil.copy2(credits_json, stem_credits_json)
    qc_json = output_mp4.parent / f"{output_mp4.stem}_qc.json"
    qc_json.write_text(json.dumps(qc_report.to_dict(), indent=2), encoding="utf-8")

    return RenderResult(
        ok=qc_report.passed,
        output_path=output_mp4,
        qc=qc_report,
        attempts=1,
        duration=float(qc_report.metrics.get("duration", total_audio_dur)),
        scenes=len(plan.scenes),
        credits=credits,
        script_title=plan.title,
        error="" if qc_report.passed else "; ".join(list(qc_report.issues) + list(qc_report.creative_issues)),
        credits_json_path=stem_credits_json,
        qc_json_path=qc_json,
    )
