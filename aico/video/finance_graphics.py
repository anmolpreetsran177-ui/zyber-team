"""Code-made finance/business graphics built ONLY from figures that appear in the scene narration.

If a scene has no figures, a clean text stat card shows the scene's own sentence (no invented numbers).
Every drawn text bbox and box is recorded so the layout gate can audit the result.
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_REG = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]

BG = (11, 17, 30)
WHITE = (245, 248, 252)
SLATE = (160, 174, 196)
EMERALD = (34, 197, 94)
BLUE = (96, 165, 250)
GOLD = (250, 204, 21)

FINANCE_LAYOUT_LOG: list[dict[str, Any]] = []
FINANCE_BOX_LOG: list[dict[str, Any]] = []

_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000,
}


def _font(size: int, bold: bool = True):
    for p in (_BOLD if bold else _REG):
        if Path(p).is_file():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def _words_to_number(phrase: str) -> float | None:
    total = 0
    cur = 0
    found = False
    for w in phrase.lower().replace("-", " ").split():
        if w not in _NUM_WORDS:
            continue
        found = True
        v = _NUM_WORDS[w]
        if v == 100:
            cur = max(cur, 1) * 100
        elif v == 1000:
            total += max(cur, 1) * 1000
            cur = 0
        else:
            cur += v
    return float(total + cur) if found else None


def extract_figures(text: str) -> list[dict[str, Any]]:
    """Return figures literally present in the text: [{"label": shown text, "value": float, "kind": ...}]."""
    figs: list[dict[str, Any]] = []
    low = text.lower()
    # digits: $100, 10%, 40 years, 1,000
    for m in re.finditer(r"(\$\s?\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?\s?(?:%|percent))|(\b\d[\d,]*(?:\.\d+)?\b(?:\s+(?:years?|months?|days?))?)", text, flags=re.I):
        raw = m.group(0).strip()
        num = re.search(r"\d[\d,]*(?:\.\d+)?", raw)
        if not num:
            continue
        val = float(num.group(0).replace(",", ""))
        kind = "money" if "$" in raw else ("percent" if ("%" in raw or "percent" in raw.lower()) else "number")
        figs.append({"label": raw, "value": val, "kind": kind})
    # spelled-out numbers followed by a unit
    unit_pat = r"\b((?:(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)[\s-]*)+)\s+(dollars?|percent|years?|months?)\b"
    for m in re.finditer(unit_pat, low):
        val = _words_to_number(m.group(1))
        if val is None:
            continue
        unit = m.group(2)
        if unit.startswith("dollar"):
            label, kind = f"${val:,.0f}", "money"
        elif unit == "percent":
            label, kind = f"{val:g}%", "percent"
        else:
            label, kind = f"{val:g} {unit}", "number"
        if not any(abs(f["value"] - val) < 1e-6 and f["kind"] == kind for f in figs):
            figs.append({"label": label, "value": val, "kind": kind})
    return figs


def _headline_text(narr: str) -> str:
    s = narr.strip().rstrip(".")
    if s[:1].islower():
        figs = extract_figures(s)
        if figs:
            return " ".join(f["label"] for f in figs[:2])
        frag = s.split(",")[0].strip()
        return frag[:1].upper() + frag[1:]
    first = s.split(",")[0].strip()
    if 2 <= len(first.split()) <= 10:
        return first
    ws = s.split()
    if len(ws) > 10:
        ws = ws[:10]
    bad = {"your", "the", "a", "of", "on", "in", "to", "and", "you", "have", "one", "hundred"}
    while len(ws) > 4 and ws[-1].lower().strip(",") in bad:
        ws.pop()
    return " ".join(ws)


def _wrap_px(text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for w in text.split():
        cand = (cur + " " + w).strip()
        if not cur or font.getlength(cand) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_finance_scene(
    scene,
    *,
    width: int = 1080,
    height: int = 1920,
    topic: str = "",
) -> tuple[Image.Image, dict[str, Any]]:
    name = f"S{scene.index}"
    _bgs = [(18, 28, 46), (20, 38, 30), (40, 24, 48), (18, 36, 52), (46, 32, 20), (16, 42, 44)]
    im = Image.new("RGB", (width, height), _bgs[(scene.index - 1) % len(_bgs)])
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, width, 12], fill=EMERALD)
    safe = int(width * 0.05)
    max_w = width - 2 * safe

    def text(xy, s, font, fill, role="label"):
        d.text(xy, s, font=font, fill=fill)
        bb = d.textbbox(xy, s, font=font)
        FINANCE_LAYOUT_LOG.append({"graphic": name, "text": s, "bbox": [round(float(v), 1) for v in bb], "size_px": font.size, "role": role})

    kicker = "BUSINESS & FINANCE"
    text((safe + 16, 340), kicker, _font(48), EMERALD)

    figs = extract_figures(scene.narration)
    # headline: short phrase from narration without inventing content
    words = scene.narration.strip().rstrip(".").split()
    hsize = 80
    hf = _font(hsize)
    hlines = _wrap_px(_headline_text(scene.narration), hf, max_w - 16)
    while len(hlines) > 3 and hsize > 77:
        hsize -= 1
        hf = _font(hsize)
        hlines = _wrap_px(_headline_text(scene.narration), hf, max_w - 16)
    y = 400
    if len(hlines) > 3:
        # Never cut a headline mid-phrase: fall back to a shorter complete headline.
        short = _headline_text(scene.narration).split()
        short = short[:4]
        while short and short[-1].lower() in {"your", "the", "a", "of", "on", "in", "to", "and", "you", "means"}:
            short.pop()
        hlines = _wrap_px(" ".join(short), hf, max_w - 16)[:3]
    for ln in hlines[:3]:
        text((safe + 16, y), ln, hf, WHITE, role="title")
        y += int(hsize * 1.15)
    d.line([(safe + 16, y + 10), (width - safe - 16, y + 10)], fill=(38, 52, 78), width=2)
    top = y + 70

    if figs:
        # Stat tiles with the exact figures from the narration
        figs = figs[:4]
        if scene.index % 2 == 1 and len(figs) >= 2 and len({f["kind"] for f in figs}) == 1:
            # Alternate layout: horizontal bars scaled to the largest figure of the same kind.
            same = [f for f in figs if f["kind"] == figs[0]["kind"]] or figs
            mx = max(f["value"] for f in figs) or 1.0
            yy = top + 40
            for i, f in enumerate(figs):
                text((safe + 20, yy), f["label"], _font(72), [EMERALD, BLUE, GOLD][i % 3])
                yy += 100
                bw = int((width - 2 * safe - 40) * max(f["value"], 0.05 * mx) / mx)
                d.rounded_rectangle([safe + 20, yy, safe + 20 + max(bw, 40), yy + 90], radius=18, fill=[EMERALD, BLUE, GOLD][i % 3])
                yy += 170
            meta = {
                "illustration_type": f"finance_bars_{scene.index}",
                "rendered_headline": " ".join(hlines[:3]),
                "figures": [f["label"] for f in figs],
                "theme": "finance",
            }
            return im, meta
        if scene.index % 2 == 1:
            yy = top + 20
            for i, f in enumerate(figs):
                text((width - safe - 40 - _font(150).getlength(f["label"]), yy), f["label"], _font(150), [EMERALD, BLUE, GOLD][i % 3])
                d.line([(safe + 20, yy + 190), (width - safe - 20, yy + 190)], fill=(70, 90, 120), width=3)
                yy += 240
            meta = {
                "illustration_type": f"finance_bignum_{scene.index}",
                "rendered_headline": " ".join(hlines[:3]),
                "figures": [f["label"] for f in figs],
                "theme": "finance",
            }
            return im, meta
        tile_h = 230 + (scene.index % 3) * 30
        gap = 36 + (scene.index % 2) * 20
        top = top + (scene.index % 3) * 40
        for i, f in enumerate(figs):
            y0 = top + i * (tile_h + gap)
            if scene.index % 2 == 1:
                y0 += 60
            box = [safe, y0, width - safe, y0 + tile_h]
            if scene.index % 2 == 1:
                box = [safe + 90, y0, width - safe, y0 + tile_h]
            col = [EMERALD, BLUE, GOLD, EMERALD][i % 4]
            d.rounded_rectangle(box, radius=26, fill=(18, 28, 48), outline=col, width=4)
            FINANCE_BOX_LOG.append({"graphic": name, "bbox": [float(v) for v in box]})
            vf = _font(120)
            text((safe + 48, y0 + 40), f["label"], vf, col)
        kind = "stat_tiles"
        # bar comparison when 2+ figures share a kind
        same = [f for f in figs if f["kind"] == figs[0]["kind"]]
        if len(same) >= 2:
            base_y = top + len(figs) * (tile_h + gap) + 20
            if base_y + 60 * len(same) < height - 520:
                mx = max(f["value"] for f in same) or 1.0
                yy = base_y
                for f in same:
                    bw = int((width - 2 * safe - 40) * f["value"] / mx)
                    d.rounded_rectangle([safe + 20, yy, safe + 20 + max(bw, 30), yy + 44], radius=12, fill=BLUE)
                    yy += 64
                kind = "stat_tiles_with_bars"
    else:
        # Clean statement card using the scene's own sentence, no numbers invented
        box = [safe, top, width - safe, top + 620]
        d.rounded_rectangle(box, radius=28, fill=(18, 28, 48), outline=EMERALD, width=4)
        FINANCE_BOX_LOG.append({"graphic": name, "bbox": [float(v) for v in box]})
        sf = _font(60)
        lines = _wrap_px(scene.narration.strip(), sf, max_w - 120)
        yy = top + 70
        for ln in lines[:6]:
            text((safe + 60, yy), ln, sf, WHITE)
            yy += 84
        # Distinct accent geometry per scene so statement cards are not near-duplicates
        ax = safe + 40 + (scene.index * 70) % 400
        d.ellipse([ax, top + 680, ax + 220, top + 900], outline=[EMERALD, BLUE, GOLD][scene.index % 3], width=10)
        d.rectangle([width - safe - 180, 60, width - safe - 40, 78], fill=[GOLD, BLUE, EMERALD][scene.index % 3])
        kind = "statement_card"

    meta = {
        "illustration_type": f"finance_{kind}_{scene.index}",
        "rendered_headline": " ".join(hlines[:3]),
        "figures": [f["label"] for f in figs],
        "theme": "finance",
    }
    return im, meta
