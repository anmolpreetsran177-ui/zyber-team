"""Visual acquisition & 1080x1920 vertical scene preparation (no watermarks, no stretching)."""

from __future__ import annotations

import hashlib
import io
import math
import time
import urllib.parse
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from aico.logutil import get_logger
from aico.video.models import Scene

log = get_logger("aico.video.visuals")

ALLOWED_WIKIMEDIA_LICENSES = ("public domain", "cc0", "cc by", "cc-by")


def _apply_cinematic_grade(img: Image.Image, width: int = 1080, height: int = 1920, mood: str = "mystery") -> Image.Image:
    """Center-crop to exact 9:16 without stretching and apply subtle cinema grade + caption scrim."""
    fitted = ImageOps.fit(img.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
    if mood == "mystery":
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        fitted = ImageEnhance.Color(fitted).enhance(0.88)
        fitted = ImageEnhance.Brightness(fitted).enhance(0.92)
    else:
        fitted = ImageEnhance.Contrast(fitted).enhance(1.06)

    # Add subtle top/bottom dark gradient scrim so titles and captions pop cleanly
    arr = np.asarray(fitted, dtype=np.float32)
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    x = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :, None]
    # Top scrim (0..0.18), bottom scrim (0.62..1.0), soft radial vignette
    top_scrim = np.clip((0.18 - y) / 0.18, 0.0, 1.0) * 0.42
    bot_scrim = np.clip((y - 0.58) / 0.42, 0.0, 1.0) * 0.58
    rad = np.clip((x * x + (y * 2.0 - 1.0) ** 2 - 0.45) * 0.25, 0.0, 0.30)
    darkness = np.clip(1.0 - (top_scrim + bot_scrim + rad), 0.22, 1.0)
    graded = np.clip(arr * darkness, 0, 255).astype(np.uint8)
    return Image.fromarray(graded, mode="RGB")


def _is_valid_visual(img: Image.Image) -> bool:
    if img.width < 250 or img.height < 250:
        return False
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    # Reject solid-color / blank / error images
    if float(np.std(arr)) < 12.0:
        return False
    return True


def _fetch_pollinations(prompt: str, seed: int, timeout: float = 40.0) -> Image.Image | None:
    encoded = urllib.parse.quote(prompt[:280], safe="")
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=768&height=1344&nologo=true&seed={seed}"
    )
    for attempt in range(3):
        try:
            if attempt > 0:
                time.sleep(2.5)
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(url, headers={"User-Agent": "ZyberStudio/1.0"})
            if resp.status_code == 200 and "image" in resp.headers.get("content-type", ""):
                img = Image.open(io.BytesIO(resp.content))
                img.load()
                if _is_valid_visual(img):
                    return img
            elif resp.status_code in (429, 502, 503, 504):
                continue
            else:
                return None
        except Exception as exc:
            log.warning("Pollinations fetch failed (attempt %d): %s", attempt + 1, exc)
    return None


def _fetch_wikimedia(keywords: list[str], used_urls: set[str], timeout: float = 15.0) -> tuple[Image.Image | None, str]:
    query = " ".join(keywords[:3]) or "vintage detective mystery"
    params = {
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": "6",
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
        "iiurlwidth": "1200",
        "format": "json",
    }
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(
                "https://commons.wikimedia.org/w/api.php",
                params=params,
                headers={"User-Agent": "ZyberStudio/1.0 (https://github.com/anmolpreetsran177-ui/zyber-team)"},
            )
            if resp.status_code != 200:
                return None, ""
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                meta = info.get("extmetadata") or {}
                lic = str((meta.get("LicenseShortName") or {}).get("value", "")).lower()
                if not any(ok in lic for ok in ALLOWED_WIKIMEDIA_LICENSES):
                    continue
                img_url = info.get("thumburl") or info.get("url") or ""
                title_low = str(page.get("title", "")).lower()
                if not img_url or img_url in used_urls:
                    continue
                if not title_low.endswith((".jpg", ".jpeg")):
                    continue
                if any(bad in title_low for bad in ("screenshot", "logo", "icon", "generic", "diagram", "chart", "wikipedia", "wiki")):
                    continue
                if info.get("width", 0) < 400 or info.get("height", 0) < 400:
                    continue
                img_resp = client.get(img_url, headers={"User-Agent": "ZyberStudio/1.0"})
                if img_resp.status_code != 200:
                    continue
                img = Image.open(io.BytesIO(img_resp.content))
                img.load()
                if not _is_valid_visual(img):
                    continue
                used_urls.add(img_url)
                credit = f"Wikimedia Commons: {page.get('title', 'File')} ({lic.upper()})"
                return img, credit
    except Exception as exc:
        log.warning("Wikimedia fetch failed: %s", exc)
    return None, ""


def generate_procedural_scene(
    scene: Scene,
    *,
    width: int = 1080,
    height: int = 1920,
    mood: str = "mystery",
) -> Image.Image:
    """Create a rich, non-blank atmospheric cinematic backdrop as a guaranteed $0 fallback."""
    palettes = {
        "mystery": [
            ((12, 18, 32), (48, 22, 30), (218, 165, 72)),
            ((14, 24, 28), (22, 48, 56), (185, 130, 65)),
            ((20, 14, 28), (58, 24, 38), (225, 180, 90)),
            ((10, 16, 26), (32, 42, 64), (200, 145, 70)),
        ],
        "upbeat": [
            ((18, 24, 52), (76, 36, 98), (255, 196, 78)),
            ((16, 42, 58), (32, 92, 112), (255, 210, 90)),
        ],
        "documentary": [
            ((18, 22, 30), (46, 56, 72), (210, 175, 110)),
            ((24, 20, 18), (64, 52, 42), (220, 185, 120)),
        ],
    }
    group = palettes.get(mood, palettes["mystery"])
    c1, c2, accent = group[(scene.index - 1) % len(group)]

    # Smooth diagonal atmospheric gradient + spotlight bokeh + subtle film grain
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    mix = np.clip(0.65 * y + 0.35 * x, 0.0, 1.0)
    bg = np.zeros((height, width, 3), dtype=np.float32)
    for ch in range(3):
        bg[:, :, ch] = c1[ch] * (1.0 - mix) + c2[ch] * mix

    # Add cinematic spotlight glow
    cx = 0.3 + 0.4 * ((scene.index * 37) % 100) / 100.0
    cy = 0.25 + 0.25 * ((scene.index * 53) % 100) / 100.0
    dist2 = (x - cx) ** 2 + ((y - cy) * 1.4) ** 2
    glow = np.exp(-dist2 * 6.5) * 0.45
    for ch in range(3):
        bg[:, :, ch] += accent[ch] * glow

    # Subtle deterministic film grain
    rng = np.random.default_rng(scene.index * 1009 + 42)
    grain = rng.normal(0.0, 5.5, size=(height, width, 1)).astype(np.float32)
    bg = np.clip(bg + grain, 0, 255).astype(np.uint8)
    img = Image.fromarray(bg, mode="RGB")

    # Add subtle architectural / geometric framing lines for visual polish
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([48, 80, width - 48, height - 80], outline=(accent[0], accent[1], accent[2], 55), width=2)
    # Soft circular light beams
    for k in range(3):
        rx = int(width * (0.2 + 0.3 * ((scene.index + k) % 3)))
        ry = int(height * (0.28 + 0.14 * k))
        r = 160 + k * 70
        draw.ellipse([rx - r, ry - r, rx + r, ry + r], fill=(accent[0], accent[1], accent[2], 18))

    # Subtle scene tag badge at top-left
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
    except Exception:
        font = ImageFont.load_default()
    badge = f"SCENE {scene.index:02d}"
    draw.rounded_rectangle([72, 110, 265, 162], radius=10, fill=(0, 0, 0, 120), outline=(accent[0], accent[1], accent[2], 140), width=2)
    draw.text((92, 120), badge, fill=(accent[0], accent[1], accent[2], 230), font=font)
    return _apply_cinematic_grade(img, width=width, height=height, mood=mood)


def acquire_scene_visuals(
    scenes: list[Scene],
    out_dir: Path,
    *,
    source: str = "auto",
    mood: str = "mystery",
    width: int = 1080,
    height: int = 1920,
) -> list[str]:
    """Fetch or generate 1080x1920 visuals for each scene. Returns attribution credits."""
    out_dir.mkdir(parents=True, exist_ok=True)
    credits: list[str] = []
    used_wiki: set[str] = set()

    for scene in scenes:
        dest = out_dir / f"scene_{scene.index:02d}.jpg"
        img: Image.Image | None = None
        credit = ""

        seed = int(hashlib.sha256(f"{scene.index}:{scene.visual_prompt}".encode()).hexdigest()[:8], 16)

        if source in ("auto", "pollinations"):
            img = _fetch_pollinations(scene.visual_prompt, seed=seed)
            if img is not None:
                credit = f"Scene {scene.index}: Pollinations AI (free, no watermark)"

        if img is None and source in ("auto", "wikimedia"):
            img, credit = _fetch_wikimedia(scene.keywords, used_wiki)
            if img is None and scene.keywords:
                img, credit = _fetch_wikimedia([scene.keywords[0]], used_wiki)
        if source in ("auto", "pollinations"):
            time.sleep(1.5)

        if img is not None:
            final_img = _apply_cinematic_grade(img, width=width, height=height, mood=mood)
        else:
            final_img = generate_procedural_scene(scene, width=width, height=height, mood=mood)
            credit = f"Scene {scene.index}: Zyber procedural cinema visual (CC0)"

        final_img.save(dest, format="JPEG", quality=92)
        scene.image_path = dest
        scene.source_credit = credit
        if credit:
            credits.append(credit)
    return credits
