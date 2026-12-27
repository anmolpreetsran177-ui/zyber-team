"""Honest archival editorial/date/map/fact card generator ($0, pure Pillow).

Used ONLY when no accurate, unused, commercially licensed photo exists for a scene —
so Zyber never repeats an earlier image or uses a misleading/off-topic portrait.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image, ImageDraw, ImageFont

from aico.video.models import Scene
from aico.video.similarity import are_headlines_similar

_SERIF_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
_SANS_REG_CANDIDATES = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
_SANS_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_font(size: int, candidates: tuple[str, ...]) -> Any:
    from PIL import ImageFont

    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _extract_editorial_fact(
    scene: Scene,
    topic: str,
    used_headlines: set[str] | None = None,
) -> tuple[str, str, str]:
    """Extract (eyebrow_badge, headline, subline) grounded directly in scene narration."""
    used = used_headlines if used_headlines is not None else set()
    narr = scene.narration.strip()
    low = narr.lower()

    # Extract explicit year/date or quantity if present
    yr_m = re.search(r"\b((?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+1\d{3}|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+1\d{3}|1[0-9]{3})\b", low)
    num_m = re.search(r"\b(\d{1,3}(?:,\d{3})+|\d+)\s+(barrels?|miles?|days?|weeks?|months?|crew|people|souls|men|passengers|feet|meters|years?)\b", low)

    eyebrow = "ARCHIVAL RECORD"
    if yr_m:
        eyebrow = yr_m.group(1).upper()[:26]
    elif num_m:
        eyebrow = f"KEY FACT · {num_m.group(1)} {num_m.group(2).upper()}"[:28]
    elif any(w in low for w in ("atlantic", "azores", "gibraltar", "new york", "genoa", "ocean", "sea", "port", "harbor")):
        eyebrow = "MARITIME ARCHIVE"
    elif any(w in low for w in ("logbook", "log", "entry", "letter", "record", "note", "report")):
        eyebrow = "DOCUMENTED EVIDENCE"
    elif any(w in low for w in ("mystery", "vanished", "disappeared", "unexplained", "never", "found")):
        eyebrow = "UNSOLVED CASE FILE"

    # Build candidate headlines from actual narration phrases (3-5 crisp words)
    words = [w.strip(".,!?;:\"'()") for w in narr.split() if w.strip(".,!?;:\"'()")]
    candidates: list[str] = []
    if num_m:
        candidates.append(f"{num_m.group(1)} {num_m.group(2)}".upper())
    if yr_m:
        candidates.append(f"LOGGED {yr_m.group(1)}".upper())
    if len(words) >= 4:
        # Take meaningful clause chunks
        candidates.append(" ".join(words[:4]).upper())
        if len(words) >= 7:
            candidates.append(" ".join(words[2:6]).upper())
        candidates.append(" ".join(words[-4:]).upper())
    elif words:
        candidates.append(" ".join(words).upper())

    # Trim each candidate to <= 26 chars on word boundary
    def _trim(s: str, limit: int = 26) -> str:
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) <= limit:
            return s
        parts: list[str] = []
        for w in s.split():
            if len(" ".join(parts + [w])) <= limit:
                parts.append(w)
            else:
                break
        return " ".join(parts) or s[:limit]

    chosen_hl = ""
    for cand in candidates:
        c = _trim(cand, 26)
        if c and not any(are_headlines_similar(c, u) for u in used):
            chosen_hl = c
            break
    if not chosen_hl:
        chosen_hl = _trim(f"CASE NOTE #{scene.index}", 26)

    # Concise subline from narration (single clean excerpt <= 68 chars)
    subline = _trim(narr, 68)
    if subline and not subline.endswith((".", "!", "?")):
        subline = subline.rstrip(",;:") + "..."

    return eyebrow, chosen_hl, subline


def _wrap_lines(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def _draw_compass_rose(draw: Any, cx: int, cy: int, r: int, color: tuple[int, int, int, int]) -> None:
    """Draw a clean vector archival maritime compass rose."""
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=3)
    draw.ellipse((cx - int(r * 0.78), cy - int(r * 0.78), cx + int(r * 0.78), cy + int(r * 0.78)), outline=color, width=2)
    for angle_deg, length_f in ((0, 1.0), (90, 1.0), (180, 1.0), (270, 1.0), (45, 0.65), (135, 0.65), (225, 0.65), (315, 0.65)):
        rad = math.radians(angle_deg)
        x1 = cx + int(math.cos(rad) * r * length_f)
        y1 = cy + int(math.sin(rad) * r * length_f)
        draw.line((cx, cy, x1, y1), fill=color, width=3 if length_f == 1.0 else 2)
    draw.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=color)


def render_archival_editorial_card(
    scene: Scene,
    *,
    topic: str = "",
    era_label: str = "historical",
    width: int = 1080,
    height: int = 1920,
    used_headlines: set[str] | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Render a crisp, high-contrast archival typographic/date/map card at 2x supersampling."""
    from PIL import Image, ImageDraw
    eyebrow, headline, subline = _extract_editorial_fact(scene, topic, used_headlines=used_headlines)
    if used_headlines is not None:
        used_headlines.add(headline)

    # 4 distinct editorial themes rotated by scene index
    themes = (
        # 0: Deep Maritime Navy & Brass Gold
        {"bg": (16, 26, 42), "panel": (24, 38, 60), "accent": (212, 172, 96), "fg": (244, 240, 230), "muted": (182, 192, 206), "name": "maritime_navy"},
        # 1: Aged Archival Parchment & Sepia Ink
        {"bg": (235, 224, 202), "panel": (224, 210, 184), "accent": (128, 64, 32), "fg": (36, 28, 22), "muted": (92, 76, 62), "name": "archival_parchment"},
        # 2: Charcoal Dossier & Amber Highlight
        {"bg": (24, 24, 28), "panel": (36, 36, 42), "accent": (224, 154, 62), "fg": (246, 244, 238), "muted": (176, 176, 184), "name": "dossier_charcoal"},
        # 3: Deep Slate Map Grid & Ivory
        {"bg": (22, 36, 38), "panel": (30, 50, 52), "accent": (196, 168, 108), "fg": (242, 238, 228), "muted": (174, 194, 190), "name": "cartography_slate"},
    )
    theme = themes[(scene.index - 1) % len(themes)]

    img = Image.new("RGBA", (width, height), (*theme["bg"], 255))
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle cartographic grid lines for archival texture
    grid_step = max(72, min(width, height) // 10)
    grid_col = (*theme["accent"], 24)
    for x in range(grid_step, width, grid_step):
        draw.line((x, 0, x, height), fill=grid_col, width=1)
    for y in range(grid_step, height, grid_step):
        draw.line((0, y, width, y), fill=grid_col, width=1)

    # Outer double-rule archival border
    pad = int(min(width, height) * 0.065)
    draw.rectangle((pad, pad, width - pad, height - pad), outline=(*theme["accent"], 110), width=3)
    draw.rectangle((pad + 12, pad + 12, width - pad - 12, height - pad - 12), outline=(*theme["accent"], 55), width=1)

    # Decorative compass rose in upper/middle background (safe from bottom caption zone)
    cx = width // 2
    compass_y = int(height * 0.25) if height >= width else int(height * 0.28)
    compass_r = int(min(width, height) * 0.11)
    _draw_compass_rose(draw, cx, compass_y, compass_r, (*theme["accent"], 150))

    # Central editorial card panel (placed in upper-middle 34%-68% so bottom ASS captions never collide)
    panel_x0 = int(width * 0.10)
    panel_x1 = int(width * 0.90)
    panel_y0 = int(height * 0.37) if height >= width else int(height * 0.38)
    panel_y1 = int(height * 0.67) if height >= width else int(height * 0.78)
    draw.rounded_rectangle(
        (panel_x0, panel_y0, panel_x1, panel_y1),
        radius=20,
        fill=(*theme["panel"], 235),
        outline=(*theme["accent"], 160),
        width=3,
    )

    f_eyebrow = _load_font(max(24, int(min(width, height) * 0.028)), _SANS_BOLD_CANDIDATES)
    f_headline = _load_font(max(44, int(min(width, height) * 0.060)), _SERIF_BOLD_CANDIDATES)
    f_sub = _load_font(max(24, int(min(width, height) * 0.026)), _SANS_REG_CANDIDATES)

    # Eyebrow badge
    eb_y = panel_y0 + int((panel_y1 - panel_y0) * 0.14)
    draw.text((cx, eb_y), eyebrow, font=f_eyebrow, fill=(*theme["accent"], 255), anchor="mm")

    # Divider line
    div_w = int((panel_x1 - panel_x0) * 0.36)
    div_y = eb_y + int((panel_y1 - panel_y0) * 0.11)
    draw.line((cx - div_w // 2, div_y, cx + div_w // 2, div_y), fill=(*theme["accent"], 180), width=3)

    # Headline (1-2 lines centered)
    hl_lines = _wrap_lines(headline, 16)
    hl_y = div_y + int((panel_y1 - panel_y0) * 0.18)
    line_step = int(min(width, height) * 0.072)
    for i, line in enumerate(hl_lines[:2]):
        draw.text((cx, hl_y + i * line_step), line, font=f_headline, fill=(*theme["fg"], 255), anchor="mm")

    # Subline excerpt
    sub_lines = _wrap_lines(subline, 34)
    sub_y = panel_y1 - int((panel_y1 - panel_y0) * 0.19)
    sub_step = int(min(width, height) * 0.034)
    for i, line in enumerate(sub_lines[:2]):
        draw.text((cx, sub_y + i * sub_step), line, font=f_sub, fill=(*theme["muted"], 255), anchor="mm")

    meta = {
        "card_type": "archival_editorial",
        "theme": theme["name"],
        "eyebrow": eyebrow,
        "rendered_headline": headline,
        "subline": subline,
        "era_label": era_label,
    }
    return img.convert("RGB"), meta
