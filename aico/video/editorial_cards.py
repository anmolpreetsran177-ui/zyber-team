"""Honest archival editorial/date/map/fact card generator ($0, pure Pillow).

Used ONLY when no accurate, unused, commercially licensed photo exists for a scene —
so Zyber never repeats an earlier image or uses a misleading/off-topic portrait.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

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

_DANGLING_TAIL = frozenset(
    {
        "A", "AN", "THE", "OF", "IN", "ON", "AT", "TO", "FOR", "BY", "WITH", "FROM",
        "AND", "OR", "BUT", "AS", "WAS", "WERE", "IS", "ARE", "BE", "BEEN", "HAS",
        "HAVE", "HAD", "EVER", "NEVER", "HIS", "HER", "THEIR", "ITS", "OUR", "MY",
        "THIS", "THAT", "THESE", "THOSE", "VERY", "WILD", "STILL", "ONLY",
    }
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


def _trim_clean(s: str, limit: int = 24) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    parts: list[str] = []
    for w in s.split():
        if len(" ".join(parts + [w])) <= limit:
            parts.append(w)
        else:
            break
    while len(parts) > 1 and parts[-1].upper().strip(".,!?;:") in _DANGLING_TAIL:
        parts.pop()
    return " ".join(parts) or s[:limit]


def _extract_editorial_fact(
    scene: Scene,
    topic: str,
    used_headlines: set[str] | None = None,
) -> tuple[str, str, str]:
    """Extract (eyebrow_badge, complete_headline, subline) grounded directly in scene narration."""
    used = used_headlines if used_headlines is not None else set()
    narr = scene.narration.strip()
    low = narr.lower()

    yr_m = re.search(
        r"\b((?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+1\d{3}|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+1\d{3}|1[0-9]{3})\b",
        low,
    )
    num_m = re.search(
        r"\b(\d{1,3}(?:,\d{3})+|\d+)\s+(barrels?|miles?|days?|weeks?|months?|crew|people|souls|men|passengers|feet|meters|years?)\b",
        low,
    )

    eyebrow = "ARCHIVAL RECORD"
    if yr_m:
        eyebrow = yr_m.group(1).upper()[:26]
    elif num_m:
        eyebrow = f"KEY FACT · {num_m.group(1)} {num_m.group(2).upper()}"[:28]
    elif any(w in low for w in ("logbook", "log", "entry", "letter", "record", "note", "report")):
        eyebrow = "DOCUMENTED EVIDENCE"
    elif any(w in low for w in ("theory", "theories", "investigator", "suspect", "mutiny", "pirate", "squid", "fumes")):
        eyebrow = "INVESTIGATION FILE"
    elif any(w in low for w in ("atlantic", "azores", "gibraltar", "new york", "genoa", "ocean", "sea", "port", "harbor")):
        eyebrow = "MARITIME ARCHIVE"
    elif any(w in low for w in ("mystery", "vanished", "disappeared", "unexplained", "never", "found", "bodies", "missing")):
        eyebrow = "UNSOLVED CASE FILE"

    # Semantic complete-phrase candidates grounded in scene narration (never clipped mid-sentence!)
    candidates: list[str] = []
    if any(w in low for w in ("wife", "daughter", "family", "briggs", "ten people", "all ten", "crew")):
        candidates.extend(["TEN SOULS MISSING", "CAPTAIN & CREW GONE", "VANISHED AT SEA"])
    if any(w in low for w in ("lifeboat", "boat", "pump", "dismantled", "missing boat")):
        candidates.extend(["LIFEBOAT MISSING", "ABANDONED AT SEA", "ONE LIFEBOAT GONE"])
    if any(w in low for w in ("logbook", "final log", "log entry", "ten days", "written")):
        candidates.extend(["FINAL LOGBOOK ENTRY", "LAST KNOWN ENTRY", "TEN DAYS SILENCE"])
    if any(w in low for w in ("belonging", "cabin", "pipe", "clothes", "meals", "intact", "untouched", "provisions", "food", "water")):
        candidates.extend(["CABIN LEFT INTACT", "SUPPLIES UNTOUCHED", "NO SIGN OF STRUGGLE"])
    if any(w in low for w in ("bodies", "never recovered", "never seen", "never found", "trace")):
        candidates.extend(["NO BODIES FOUND", "ZERO TRACE RECOVERED", "NEVER SEEN AGAIN"])
    if any(w in low for w in ("theory", "theories", "investigator", "mutiny", "pirate", "squid", "alcohol fumes", "explosion")):
        candidates.extend(["COMPETING THEORIES", "UNPROVEN HYPOTHESES", "NO OFFICIAL ANSWER"])
    if num_m:
        candidates.append(f"{num_m.group(1)} {num_m.group(2)} INTACT".upper())
    if yr_m:
        candidates.append(f"RECORDED {yr_m.group(1)}".upper())

    # Fallback: clean non-dangling phrase from narration
    words = [w.strip(".,!?;:\"'()") for w in narr.split() if w.strip(".,!?;:\"'()")]
    if len(words) >= 3:
        candidates.append(" ".join(words[:3]).upper())
    candidates.extend([f"ARCHIVE NOTE #{scene.index}", f"CASE RECORD #{scene.index}"])

    chosen_hl = ""
    for cand in candidates:
        c = _trim_clean(cand, 24)
        if c and not any(are_headlines_similar(c, u) for u in used):
            chosen_hl = c
            break
    if not chosen_hl:
        chosen_hl = f"ARCHIVE NOTE #{scene.index}"

    subline = _trim_clean(narr, 68)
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
    card_seq: int | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Render a crisp, high-contrast archival typographic/date/map card with distinct theme & layout per card."""
    from PIL import Image, ImageDraw

    eyebrow, headline, subline = _extract_editorial_fact(scene, topic, used_headlines=used_headlines)
    if used_headlines is not None:
        used_headlines.add(headline)

    # 5 distinct archival themes with varied layout geometry so consecutive/repeated cards never look identical
    themes = (
        {"bg": (16, 26, 42), "panel": (24, 38, 60), "accent": (212, 172, 96), "fg": (244, 240, 230), "muted": (182, 192, 206), "name": "maritime_navy", "layout": "center_compass"},
        {"bg": (235, 224, 202), "panel": (224, 210, 184), "accent": (128, 64, 32), "fg": (36, 28, 22), "muted": (92, 76, 62), "name": "archival_parchment", "layout": "left_band"},
        {"bg": (22, 36, 38), "panel": (30, 50, 52), "accent": (196, 168, 108), "fg": (242, 238, 228), "muted": (174, 194, 190), "name": "cartography_slate", "layout": "top_header"},
        {"bg": (38, 24, 22), "panel": (54, 34, 30), "accent": (226, 168, 92), "fg": (246, 240, 232), "muted": (198, 176, 164), "name": "burgundy_ledger", "layout": "split_frame"},
        {"bg": (24, 24, 28), "panel": (36, 36, 42), "accent": (224, 154, 62), "fg": (246, 244, 238), "muted": (176, 176, 184), "name": "dossier_charcoal", "layout": "corner_emblem"},
    )
    seq = card_seq if card_seq is not None else (scene.index - 1)
    theme = themes[seq % len(themes)]
    layout = theme["layout"]

    img = Image.new("RGBA", (width, height), (*theme["bg"], 255))
    draw = ImageDraw.Draw(img, "RGBA")

    # Distinct background motif per layout
    if layout in ("center_compass", "cartography_slate"):
        grid_step = max(72, min(width, height) // 10)
        grid_col = (*theme["accent"], 26)
        for x in range(grid_step, width, grid_step):
            draw.line((x, 0, x, height), fill=grid_col, width=1)
        for y in range(grid_step, height, grid_step):
            draw.line((0, y, width, y), fill=grid_col, width=1)
    elif layout == "left_band":
        draw.rectangle((0, 0, int(width * 0.14), height), fill=(*theme["accent"], 40))
        draw.line((int(width * 0.14), 0, int(width * 0.14), height), fill=(*theme["accent"], 150), width=4)
    elif layout == "top_header":
        draw.rectangle((0, 0, width, int(height * 0.24)), fill=(*theme["panel"], 220))
        draw.line((0, int(height * 0.24), width, int(height * 0.24)), fill=(*theme["accent"], 170), width=4)
    elif layout == "split_frame":
        draw.rectangle((0, int(height * 0.30), width, int(height * 0.72)), fill=(*theme["panel"], 180))
    else:
        # corner_emblem: diagonal subtle stripes
        for off in range(-height, width + height, 110):
            draw.line((off, 0, off + height // 2, height), fill=(*theme["accent"], 20), width=2)

    pad = int(min(width, height) * 0.065)
    draw.rectangle((pad, pad, width - pad, height - pad), outline=(*theme["accent"], 115), width=3)

    cx = width // 2
    if layout == "center_compass":
        _draw_compass_rose(draw, cx, int(height * 0.24), int(min(width, height) * 0.11), (*theme["accent"], 155))
    elif layout == "corner_emblem":
        _draw_compass_rose(draw, int(width * 0.78), int(height * 0.22), int(min(width, height) * 0.09), (*theme["accent"], 145))
    elif layout == "left_band":
        _draw_compass_rose(draw, int(width * 0.24), int(height * 0.22), int(min(width, height) * 0.08), (*theme["accent"], 145))

    panel_x0 = int(width * (0.18 if layout == "left_band" else 0.10))
    panel_x1 = int(width * 0.90)
    panel_y0 = int(height * (0.34 if layout in ("top_header", "split_frame") else 0.38))
    panel_y1 = int(height * (0.66 if layout in ("top_header", "split_frame") else 0.68))
    draw.rounded_rectangle(
        (panel_x0, panel_y0, panel_x1, panel_y1),
        radius=20,
        fill=(*theme["panel"], 238),
        outline=(*theme["accent"], 165),
        width=3,
    )

    f_eyebrow = _load_font(max(24, int(min(width, height) * 0.028)), _SANS_BOLD_CANDIDATES)
    f_headline = _load_font(max(44, int(min(width, height) * 0.060)), _SERIF_BOLD_CANDIDATES)
    f_sub = _load_font(max(24, int(min(width, height) * 0.026)), _SANS_REG_CANDIDATES)

    px_mid = (panel_x0 + panel_x1) // 2
    eb_y = panel_y0 + int((panel_y1 - panel_y0) * 0.15)
    draw.text((px_mid, eb_y), eyebrow, font=f_eyebrow, fill=(*theme["accent"], 255), anchor="mm")

    div_w = int((panel_x1 - panel_x0) * 0.36)
    div_y = eb_y + int((panel_y1 - panel_y0) * 0.11)
    draw.line((px_mid - div_w // 2, div_y, px_mid + div_w // 2, div_y), fill=(*theme["accent"], 180), width=3)

    hl_lines = _wrap_lines(headline, 16)
    hl_y = div_y + int((panel_y1 - panel_y0) * 0.19)
    line_step = int(min(width, height) * 0.072)
    for i, line in enumerate(hl_lines[:2]):
        draw.text((px_mid, hl_y + i * line_step), line, font=f_headline, fill=(*theme["fg"], 255), anchor="mm")

    sub_lines = _wrap_lines(subline, 32)
    sub_y = panel_y1 - int((panel_y1 - panel_y0) * 0.19)
    sub_step = int(min(width, height) * 0.034)
    for i, line in enumerate(sub_lines[:2]):
        draw.text((px_mid, sub_y + i * sub_step), line, font=f_sub, fill=(*theme["muted"], 255), anchor="mm")

    meta = {
        "card_type": "archival_editorial",
        "theme": theme["name"],
        "layout": layout,
        "eyebrow": eyebrow,
        "rendered_headline": headline,
        "subline": subline,
        "era_label": era_label,
    }
    return img.convert("RGB"), meta
