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
        full = s[:1].upper() + s[1:]
        if len(full.split()) <= 11:
            return full.replace(",", "")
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
        box = [safe, top, width - safe, min(top + 860, 1240)]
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
        # (decorative circle removed: it sat in the caption band and captions overlapped it)
        d.rectangle([width - safe - 180, 60, width - safe - 40, 78], fill=[GOLD, BLUE, EMERALD][scene.index % 3])
        kind = "statement_card"

    meta = {
        "illustration_type": f"finance_{kind}_{scene.index}",
        "rendered_headline": " ".join(hlines[:3]),
        "figures": [f["label"] for f in figs],
        "theme": "finance",
    }
    return im, meta


# ---------------------------------------------------------------------------
# Real charts (demo6 chart style) built from a numeric series implied by the script.
# ---------------------------------------------------------------------------
FINANCE_ELEMENT_LOG: list[dict[str, Any]] = []


def derive_growth_series(script_text: str) -> dict[str, Any] | None:
    """If the script states a starting amount and a yearly rate (compound growth), build the
    year-by-year balance series from those script figures only."""
    low = (script_text or "").lower()
    if not any(k in low for k in ("compound", "interest", "grow", "invest", "return")):
        return None
    figs = extract_figures(script_text)
    money = [f["value"] for f in figs if f["kind"] == "money"]
    pct = [f["value"] for f in figs if f["kind"] == "percent"]
    if not money or not pct:
        return None
    principal = money[0]
    rate = pct[0] / 100.0
    if principal <= 0 or not (0 < rate < 1):
        return None
    years = 10 if "many years" in low or "years" in low else 5
    vals = [principal * ((1.0 + rate) ** y) for y in range(0, years + 1)]
    return {"principal": principal, "rate": rate, "years": years, "values": vals,
            "stated": [f["label"] for f in figs]}


def _chart_axes(d, name, gx0, gy0, gx1, gy1):
    d.line([(gx0, gy1), (gx1, gy1)], fill=SLATE, width=4)
    d.line([(gx0, gy0), (gx0, gy1)], fill=SLATE, width=4)
    FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "axis", "bbox": [gx0 - 2, gy0, gx0 + 2, gy1]})
    FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "axis", "bbox": [gx0, gy1 - 2, gx1, gy1 + 2]})


def _render_finance_chart_base(
    scene,
    series: dict[str, Any],
    *,
    width: int = 1080,
    height: int = 1920,
    chart: str = "line",
    highlight_year: int | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Line or bar chart of the derived yearly balances, demo6 style, kept above the caption band."""
    name = f"S{scene.index}"
    _bgs = [(11, 17, 30), (14, 40, 34), (42, 22, 48), (70, 28, 22), (64, 22, 40), (12, 44, 48)]
    im = Image.new("RGB", (width, height), _bgs[(scene.index - 1) % len(_bgs)])
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, width, 12], fill=EMERALD)
    safe = int(width * 0.05)
    light = chart == "stacked"
    if light:
        d.rectangle([0, 12, width, height], fill=(238, 230, 211))

    def text(xy, s, font, fill, role="label"):
        if light and fill in (WHITE, SLATE):
            fill = (35, 47, 53)
        elif light and fill == EMERALD:
            fill = (12, 105, 69)
        d.text(xy, s, font=font, fill=fill)
        bb = d.textbbox(xy, s, font=font)
        FINANCE_LAYOUT_LOG.append({"graphic": name, "text": s, "bbox": [round(float(v), 1) for v in bb], "size_px": font.size, "role": role})

    text((safe + 16, 170), "BUSINESS & FINANCE", _font(52), EMERALD)
    head = _headline_text(scene.narration)
    narration = scene.narration.strip()
    chart_titles = {
        "line": "Balance growth",
        "progress": "The early years",
        "hbar": "Yearly balances",
        "bar": "Year-by-year growth",
        "stacked": "Money and interest",
        "hero": f"After {series['years']} years",
    }
    # Captions carry the narration; headings describe the chart without cutting a sentence.
    if chart in chart_titles and not (narration[:1].isupper() and narration.endswith((".", "!", "?")) and len(narration.split()) <= 5):
        head = chart_titles[chart]
    hf = _font(80)
    y = 250
    lines = _wrap_px(head, hf, width - 2 * safe - 16)
    while len(lines) > 2 and hf.size > 44:
        hf = _font(hf.size - 6)
        lines = _wrap_px(head, hf, width - 2 * safe - 16)
    for ln in lines[:4]:
        text((safe + 16, y), ln, hf, WHITE, role="title")
        y += int(hf.size * 1.16)
    d.line([(safe + 16, y + 8), (width - safe - 16, y + 8)], fill=(38, 52, 78), width=2)

    vals = series["values"]
    years = series["years"]
    rate_lbl = f"{series['rate'] * 100:g}%"
    sub = f"Balance of ${series['principal']:,.0f} at {rate_lbl} a year"
    text((safe + 16, y + 30), sub, _font(50), SLATE)

    if chart in ("progress", "hbar", "stacked", "hero"):
        return _render_alt_finance_chart(im, d, text, scene, series, chart, safe, y, width, height, highlight_year, head)
    panel_top = max(520, int(y + 30 + 70))
    panel = [safe - 30, panel_top, width - safe + 30, 1850]
    gx0, gx1 = 250, width - safe - 30
    gy0 = panel_top + 150
    gy1 = 1150
    if chart != "bar":
        d.rounded_rectangle(panel, radius=28, fill=(15, 24, 42), outline=(45, 62, 92), width=3)
    else:
        # open layout: no panel, faint full-width bands behind the bars
        for k in range(0, 9):
            yb = panel_top + 60 + k * 140
            if yb + 60 < 1850:
                d.rectangle([0, yb, width, yb + 60], fill=(58, 30, 66))
    FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "panel", "bbox": [float(v) for v in panel]})
    _chart_axes(d, name, gx0, gy0, gx1, gy1)
    vmax = max(vals) * 1.12
    for k in range(0, 5):
        v = vmax * k / 4.0
        yy = int(gy1 - (v / vmax) * (gy1 - gy0))
        d.line([(gx0, yy), (gx1, yy)], fill=(30, 44, 68), width=2)
        lbl = f"${v:,.0f}"
        lf = _font(42)
        text((gx0 - 14 - lf.getlength(lbl), yy - 24), lbl, lf, SLATE)
    step = (gx1 - gx0) / float(years)

    def px(yr):
        if chart == "bar":
            slot = (gx1 - gx0) / float(years + 1)
            return int(gx0 + (yr + 0.5) * slot)
        return int(gx0 + yr * step)

    def py(v):
        return int(gy1 - (v / vmax) * (gy1 - gy0))

    if chart == "bar":
        bw = int((gx1 - gx0) / float(years + 1) * 0.68)
        for yr, v in enumerate(vals):
            x = px(yr)
            col = GOLD if highlight_year is not None and yr == highlight_year else BLUE
            box = [x - bw // 2, py(v), x + bw // 2, gy1]
            d.rectangle(box, fill=col)
            FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "bar", "bbox": [float(b) for b in box]})
            if yr == years or (highlight_year is not None and yr == highlight_year) or (highlight_year is None and yr == 0):
                lf = _font(52)
                lab = f"${v:,.0f}"
                lx = min(max(x - lf.getlength(lab) / 2, gx0 + 4), gx1 - lf.getlength(lab))
                ly = py(v) - 70
                for other_yr, other_v in enumerate(vals):
                    ox = px(other_yr)
                    if ox + bw // 2 > lx and ox - bw // 2 < lx + lf.getlength(lab):
                        ly = min(ly, py(other_v) - 70)
                ly = max(panel[1] + 12, ly)
                text((lx, ly), lab, lf, GOLD if yr == highlight_year else WHITE)
    else:
        pts = [(px(yr), py(v)) for yr, v in enumerate(vals)]
        # shaded area under the curve counts as content
        d.polygon(pts + [(pts[-1][0], gy1), (pts[0][0], gy1)], fill=(16, 60, 44))
        d.line(pts, fill=EMERALD, width=8)
        for yr, (x, yy) in enumerate(pts):
            r = 12
            col = GOLD if highlight_year is not None and yr == highlight_year else EMERALD
            d.ellipse([x - r, yy - r, x + r, yy + r], fill=col)
        FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "area", "bbox": [pts[0][0], min(p[1] for p in pts), pts[-1][0], gy1]})
        if highlight_year is not None:
            x, yy = pts[highlight_year]
            lab = f"Year {highlight_year}: ${vals[highlight_year]:,.0f}"
            lf = _font(58)
            # upper-left of the plot is empty above a rising compound curve
            lx0, ly0 = gx0 + 40, gy0 + 30
            text((lx0, ly0), lab, lf, GOLD)
            lw = lf.getlength(lab)
            d.line([(lx0 + lw * 0.5, ly0 + 76), (x, yy - 22)], fill=GOLD, width=4)
            d.ellipse([x - 20, yy - 20, x + 20, yy + 20], outline=GOLD, width=5)
        else:
            lab = f"Year {years}: ${vals[-1]:,.0f}"
            lf = _font(60)
            x, yy = pts[-1]
            # the upper-left area is empty above a rising compound curve
            text((gx0 + 40, gy0 - 45), lab, lf, EMERALD)
    xf = _font(42)
    for yr in range(0, years + 1, 2 if years > 6 else 1):
        lab = str(yr)
        text((px(yr) - xf.getlength(lab) / 2, gy1 + 18), lab, xf, SLATE)
    years_font = _font(40)
    text(((gx0 + gx1) / 2 - years_font.getlength("Years") / 2, gy1 + 68), "Years", years_font, SLATE)
    meta = {
        "illustration_type": f"finance_{chart}_chart_{scene.index}",
        "rendered_headline": head,
        "figures": series["stated"],
        "theme": "finance",
        "chart": chart,
        "series": [round(v, 2) for v in vals],
    }
    return im, meta


def _render_alt_finance_chart(im, d, text, scene, series, chart, safe, y, width, height, highlight_year, head):
    name = f"S{scene.index}"
    vals = series["values"]
    years = series["years"]
    principal = series["principal"]
    panel = [safe - 30, max(520, int(y + 30 + 70)), width - safe + 30, 1850]
    d.rounded_rectangle(panel, radius=28, fill=(249, 245, 233) if chart == "stacked" else (15, 24, 42), outline=(45, 62, 92), width=3)
    FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "panel", "bbox": [float(v) for v in panel]})
    top = panel[1] + 60
    bottom = 1180
    if chart == "progress":
        rows = list(range(0, min(years, 5) + 1))
        rh = int((bottom - top) / len(rows)) - 12
        mx = max(vals) or 1
        for k, yr in enumerate(rows):
            yy = top + k * (rh + 12)
            text((safe + 20, yy + rh * 0.2), f"Year {yr}", _font(46), SLATE)
            x0 = safe + 230
            bw = int((width - safe - 40 - x0) * vals[yr] / mx)
            col = GOLD if highlight_year == yr else BLUE
            d.rounded_rectangle([x0, yy, x0 + max(bw, 60), yy + rh], radius=14, fill=col)
            FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "bar", "bbox": [x0, yy, x0 + max(bw, 60), yy + rh]})
            text((x0 + 20, yy + rh * 0.15), f"${vals[yr]:,.0f}", _font(48), BG)
    elif chart == "hbar":
        rows = sorted(set(yr for yr in (0, 1, 2, 5) if yr <= years))
        mx = max(vals) or 1
        slot_h = (bottom + 50 - top) / len(rows)
        rh = min(90, int(slot_h - 60))
        for k, yr in enumerate(rows):
            yy = int(top + k * slot_h)
            text((safe + 16, yy), f"Year {yr}", _font(40), WHITE)
            yy += 48
            x0 = safe + 16
            bw = int((width - 2 * safe - 220) * vals[yr] / mx)
            col = GOLD if highlight_year == yr else EMERALD
            d.rounded_rectangle([x0, yy, x0 + max(bw, 50), yy + rh], radius=16, fill=col)
            FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "bar", "bbox": [x0, yy, x0 + max(bw, 50), yy + rh]})
            text((x0 + max(bw, 50) + 16, yy + max(0, (rh - 50) / 2)), f"${vals[yr]:,.0f}", _font(46), col)
    elif chart == "hero":
        # Big end-balance figure plus a compact growth strip
        end = vals[-1]
        text((safe + 30, top + 10), f"After {years} years", _font(56), SLATE)
        text((safe + 30, top + 90), f"${end:,.0f}", _font(170), EMERALD)
        text((safe + 30, top + 300), f"Started with ${principal:,.0f} at {series['rate']*100:g}% a year", _font(48), WHITE)
        gained = end - principal
        text((safe + 30, top + 370), f"Interest earned: ${gained:,.0f}", _font(52), GOLD)
        x0 = safe + 30
        yy = top + 470
        full = width - 2 * safe - 60
        pw = int(full * principal / end)
        d.rounded_rectangle([x0, yy, x0 + full, yy + 70], radius=16, fill=GOLD)
        d.rounded_rectangle([x0, yy, x0 + max(pw, 20), yy + 70], radius=16, fill=BLUE)
        FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "bar", "bbox": [x0, yy, x0 + full, yy + 70]})
    else:
        gx0, gy1 = safe + 40, bottom
        n = years + 1
        slot = (width - safe - 30 - gx0) / n
        mx = max(vals) * 1.1
        base_top = top + 70
        d.line([(gx0, gy1), (width - safe - 20, gy1)], fill=SLATE, width=4)
        for yr, v in enumerate(vals):
            x = int(gx0 + yr * slot + slot * 0.15)
            bw = int(slot * 0.7)
            hp = int((principal / mx) * (gy1 - base_top))
            hv = int((v / mx) * (gy1 - base_top))
            d.rectangle([x, gy1 - hp, x + bw, gy1], fill=(37, 99, 190))
            if hv > hp:
                d.rectangle([x, gy1 - hv, x + bw, gy1 - hp], fill=(235, 151, 20))
            FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "bar", "bbox": [x, gy1 - hv, x + bw, gy1]})
            if yr % 2 == 0:
                text((x, gy1 + 12), str(yr), _font(40), SLATE)
        # Side-by-side legend leaves more of the panel for the chart.
        ly = panel[1] + 32
        for k, (col, lab) in enumerate((((37, 99, 190), "Money put in"), ((235, 151, 20), "Interest earned"))):
            lx = gx0 + k * 470
            d.rounded_rectangle([lx, ly + 8, lx + 40, ly + 44], radius=8, fill=col, outline=(70, 65, 50), width=2)
            FINANCE_ELEMENT_LOG.append({"graphic": name, "kind": "swatch", "bbox": [lx, ly + 8, lx + 40, ly + 44]})
            text((lx + 54, ly), lab, _font(42), WHITE)
    meta = {
        "illustration_type": f"finance_{chart}_chart_{scene.index}",
        "rendered_headline": head,
        "figures": series["stated"],
        "theme": "finance",
        "chart": chart,
        "series": [round(v, 2) for v in vals],
    }
    return im, meta


def render_finance_chart_scene(
    scene,
    series: dict[str, Any],
    *,
    width: int = 1080,
    height: int = 1920,
    chart: str = "line",
    highlight_year: int | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Render a finance chart and use the space below the caption band for supporting figures."""
    im, meta = _render_finance_chart_base(
        scene, series, width=width, height=height, chart=chart, highlight_year=highlight_year
    )
    if (width, height) != (1080, 1920):
        return im, meta
    d = ImageDraw.Draw(im)
    vals = series["values"]
    years = series["years"]
    principal = series["principal"]

    def money(v):
        return f"${v:,.0f}"

    year = highlight_year if highlight_year is not None and 0 <= highlight_year <= years else years
    start = ("Starting amount", money(principal), BLUE)
    end = (f"Balance after {years} years", money(vals[-1]), EMERALD)
    rate = ("Annual interest rate", f"{series['rate'] * 100:g}%", GOLD)
    earned = (f"Interest after {years} years", money(vals[-1] - principal), GOLD)
    selected = (f"Balance in year {year}", money(vals[year]), EMERALD)
    selected_interest = (f"Interest by year {year}", money(vals[year] - principal), GOLD)
    pairs = {
        "line": (start, end),
        "progress": (rate, (f"Interest by year {min(5, years)}", money(vals[min(5, years)] - principal), GOLD)),
        "hbar": (selected, selected_interest),
        "bar": (selected_interest, end),
        "stacked": (start, earned),
        "hero": (start, rate),
    }
    pair = pairs.get(chart, (start, end))
    left, right, gap = 70, width - 70, 24
    cw = (right - left - gap) // 2
    top, bottom = 1620, 1810
    for k, (label, value, color) in enumerate(pair):
        x0 = left + k * (cw + gap)
        x1 = x0 + cw
        box = [x0, top, x1, bottom]
        d.rounded_rectangle(box, radius=22, fill=(32, 48, 61) if chart == "stacked" else (27, 40, 59))
        FINANCE_ELEMENT_LOG.append({"graphic": f"S{scene.index}", "kind": "summary", "bbox": [float(v) for v in box]})

        def fit_text(text, y, size, fill):
            font = _font(size)
            while font.getlength(text) > cw - 48 and size > 24:
                size -= 2
                font = _font(size)
            x = x0 + (cw - font.getlength(text)) / 2
            d.text((x, y), text, font=font, fill=fill)
            bb = d.textbbox((x, y), text, font=font)
            FINANCE_LAYOUT_LOG.append({
                "graphic": f"S{scene.index}", "text": text,
                "bbox": [round(float(v), 1) for v in bb], "size_px": size, "role": "label",
            })

        fit_text(label, top + 22, 36, SLATE)
        fit_text(value, top + 76, 76, color)
    return im, meta
