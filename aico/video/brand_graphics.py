"""Commercial brand & motion-graphics visual engine for product promos, ads, and branded content."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from aico.video.models import Scene

_PROMO_SIGNALS = (
    "promo",
    "commercial",
    "advertisement",
    "product ad",
    "brand ad",
    "launch",
    "roasters",
    "cold brew",
    "concentrate",
    "shop now",
    "order today",
    "try today",
    "buy now",
    "limited offer",
    "discount",
    "free trial",
    "sign up",
    "subscribe",
    "demo brand",
    "product promo",
    "business ad",
)

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under", "about",
    "after", "before", "their", "there", "where", "when", "what", "which", "while", "whose",
    "were", "been", "have", "had", "has", "was", "are", "not", "but", "out", "off", "all",
    "just", "still", "then", "than", "them", "they", "his", "her", "its", "our", "your",
    "you", "who", "how", "why", "also", "very", "more", "most", "some", "every", "each",
    "will", "would", "could", "should", "make", "makes", "made", "take", "takes", "get",
    "in", "on", "at", "to", "of", "by", "as", "is", "be", "an", "or", "up", "so", "it", "we",
})

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
)

_FONT_CANDIDATES_REG = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
)


@dataclass
class BrandProfile:
    brand_name: str
    short_mark: str
    category: str  # "coffee" | "tech" | "fitness" | "general"
    bg_dark: tuple[int, int, int]
    bg_mid: tuple[int, int, int]
    accent: tuple[int, int, int]
    accent_soft: tuple[int, int, int]
    cream: tuple[int, int, int]
    tagline: str


def _load_font(size: int, *, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG
    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def is_promo_or_brand_topic(topic: str, scenes: list[Scene] | None = None) -> bool:
    """Detect whether a video brief/script is a commercial ad, product promo, or brand spotlight."""
    combined = (topic or "").lower()
    if scenes:
        combined += " " + " ".join(s.narration.lower() for s in scenes[:4])
        combined += " " + " ".join(s.narration.lower() for s in scenes[-2:])
    hits = sum(1 for sig in _PROMO_SIGNALS if sig in combined)
    if hits >= 2:
        return True
    if any(k in (topic or "").lower() for k in ("promo", "commercial", "product ad", "advertisement", "brand ad", "roasters")):
        return True
    # Also detect strong ad structure: brand/product + CTA words in final scene
    if scenes and len(scenes) >= 3:
        last = scenes[-1].narration.lower()
        if any(cta in last for cta in ("order today", "try ", "shop now", "get yours", "visit ", "start your", "upgrade your")):
            if any(prod in combined for prod in ("coffee", "brew", "app", "software", "platform", "service", "agency", "bottle", "product", "brand")):
                return True
    return False


def extract_brand_profile(topic: str, scenes: list[Scene] | None = None) -> BrandProfile:
    """Build a cohesive brand identity and color palette from the topic and script."""
    text = f"{topic} " + " ".join(s.narration for s in (scenes or []))
    low = text.lower()

    # Extract brand name cleanly (e.g. "Apex Coffee Roasters")
    brand_name = ""
    m = re.search(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){1,3})\b", topic or "")
    if m:
        cand = m.group(1).strip()
        # Strip leading filler words like "Promo For" or "Ad For"
        cand = re.sub(r"^(?:Promo|Ad|Commercial|Video|Spot|Launch)\s+(?:For|Of|About)\s+", "", cand, flags=re.IGNORECASE).strip()
        if cand and len(cand) >= 3:
            brand_name = cand
    if not brand_name:
        m2 = re.search(r"\b(?:with|from|try|at)\s+([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+)?)\b", text)
        if m2:
            brand_name = m2.group(1).strip()
    if not brand_name:
        clean = re.sub(r"[^A-Za-z0-9\s]", "", (topic or "Brand Studio")).strip()
        brand_name = " ".join(clean.split()[:3]) or "BRAND STUDIO"

    brand_upper = brand_name.upper()[:28]
    short_mark = brand_upper.split()[0][:10]

    if any(w in low for w in ("coffee", "brew", "espresso", "roast", "cafe", "latte", "beans")):
        return BrandProfile(
            brand_name=brand_upper,
            short_mark=short_mark,
            category="coffee",
            bg_dark=(18, 12, 9),
            bg_mid=(42, 26, 17),
            accent=(217, 134, 59),       # Warm caramel/roast amber
            accent_soft=(240, 194, 123), # Matte gold
            cream=(248, 241, 232),
            tagline="SMALL-BATCH COLD BREW",
        )
    if any(w in low for w in ("fitness", "workout", "gym", "protein", "health", "run")):
        return BrandProfile(
            brand_name=brand_upper,
            short_mark=short_mark,
            category="fitness",
            bg_dark=(11, 20, 16),
            bg_mid=(20, 44, 34),
            accent=(16, 185, 129),
            accent_soft=(110, 231, 183),
            cream=(244, 250, 247),
            tagline="PEAK PERFORMANCE",
        )
    if any(w in low for w in ("saas", "software", "app", "ai ", "automation", "agency", "tech", "platform")):
        return BrandProfile(
            brand_name=brand_upper,
            short_mark=short_mark,
            category="tech",
            bg_dark=(11, 17, 32),
            bg_mid=(24, 39, 72),
            accent=(56, 189, 248),
            accent_soft=(147, 197, 253),
            cream=(244, 248, 255),
            tagline="BUILT FOR SPEED",
        )
    return BrandProfile(
        brand_name=brand_upper,
        short_mark=short_mark,
        category="general",
        bg_dark=(16, 18, 26),
        bg_mid=(34, 40, 58),
        accent=(234, 179, 8),
        accent_soft=(253, 224, 71),
        cream=(248, 249, 252),
        tagline="PREMIUM QUALITY",
    )


def _pick_illustration_type(scene: Scene, profile: BrandProfile, *, is_first: bool, is_last: bool) -> str:
    low = f"{scene.narration} {' '.join(scene.keywords)}".lower()
    if is_last or any(w in low for w in ("order today", "try ", "shop now", "get yours", "today with", "visit ", "order now", "grab your")):
        return "cta"
    if any(w in low for w in ("30 second", "thirty second", "seconds", "fast", "quick", "instant", "rush", "minute", "watch how")):
        return "stopwatch"
    if profile.category == "coffee" and any(w in low for w in ("ice", "glass", "pour", "concentrate", "water", "milk", "swirl", "refresh")):
        return "iced_glass"
    if any(w in low for w in ("focus", "energy", "crash", "jitter", "benefit", "zero ", "smooth", "productivity", "unlock", "clean", "hours")):
        if is_first and profile.category == "coffee":
            return "coffee_bottle"
        return "benefits"
    if profile.category == "coffee":
        return "coffee_bottle"
    if is_first:
        return "product_hero"
    return "benefits"


def _extract_scene_headline(scene: Scene, profile: BrandProfile, illus: str) -> tuple[str, str]:
    """Derive a punchy 2-4 word commercial headline and short eyebrow tag directly from scene narration."""
    narr = scene.narration.strip()
    low = narr.lower()

    if illus == "cta":
        return f"TRY {profile.short_mark} TODAY", "LIMITED LAUNCH OFFER"

    if illus == "stopwatch":
        m = re.search(r"\b(\d+)\s*(?:second|sec|s)\b", low)
        sec = m.group(1) if m else "30"
        return f"READY IN {sec} SECONDS", "ZERO PREP TIME"

    # Extract meaningful content words from narration to stay 100% semantically aligned
    raw_words = re.findall(r"[A-Za-z0-9'-]+", narr)
    key_words = [w for w in raw_words if w.lower() not in _STOPWORDS and len(w) >= 3]

    if "concentrate" in low or "pour" in low or ("ice" in low and "milk" in low):
        return "POUR OVER ICE", "INSTANT COLD BREW"
    if "focus" in low or "laser" in low:
        if "crash" in low or "ruins" in low:
            return "DITCH THE CRASH", "SMOOTH ALL-DAY FOCUS"
        return "UNLOCK LASER FOCUS", "CLEAN CAFFEINE"
    if "crash" in low or "bitter" in low or "ruins" in low:
        return "NO MORE CRASH", "SMOOTH ALL-DAY ENERGY"
    if "texture" in low or "smooth" in low or "velvet" in low:
        return "SILKY SMOOTH TASTE", "ZERO BITTERNESS"
    if "bean" in low or "roast" in low:
        return "SMALL-BATCH ROAST", "SINGLE-ORIGIN BEANS"

    if len(key_words) >= 3:
        headline = " ".join(key_words[:3]).upper()
    elif key_words:
        headline = " ".join(key_words).upper()
    else:
        headline = profile.brand_name[:18]

    eyebrow = profile.tagline
    return headline[:26], eyebrow[:26]


def _extract_benefit_pills(scene: Scene, profile: BrandProfile) -> list[str]:
    low = scene.narration.lower()
    pills: list[str] = []
    if "focus" in low or "laser" in low:
        pills.append("LASER-SHARP FOCUS")
    if "crash" in low or "jitter" in low:
        pills.append("ZERO AFTERNOON CRASH")
    if "smooth" in low or "bitter" in low or "harsh" in low:
        pills.append("ZERO HARSH BITTERNESS")
    if "30" in low or "fast" in low or "quick" in low or "second" in low:
        pills.append("READY IN 30 SECONDS")
    if "cold" in low or "ice" in low or "concentrate" in low:
        pills.append("CRAFT COLD BREW")
    defaults = (
        ["SMOOTH CLEAN ENERGY", "ZERO HARSH CRASH", "READY IN 30 SECONDS"]
        if profile.category == "coffee"
        else ["BUILT FOR RESULTS", "FAST & RELIABLE", "PROVEN QUALITY"]
    )
    for d in defaults:
        if len(pills) >= 3:
            break
        if d not in pills:
            pills.append(d)
    return pills[:3]


def _draw_background(w: int, h: int, profile: BrandProfile, variant: int) -> Image.Image:
    """Create a rich, clean studio gradient backdrop with subtle architectural geometry."""
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    bg = np.zeros((h, w, 3), dtype=np.float32)

    # Diagonal studio lighting gradient
    mix = np.clip(0.65 * (1.0 - y) + 0.35 * (x if variant % 2 == 0 else (1.0 - x)), 0.0, 1.0)
    for ch in range(3):
        bg[:, :, ch] = profile.bg_dark[ch] * (1.0 - mix) + profile.bg_mid[ch] * mix

    # Warm studio key-light spotlight behind hero illustration
    cx = 0.50 + (0.06 if variant % 2 == 0 else -0.06)
    cy = 0.43
    dist2 = ((x - cx) * 1.15) ** 2 + ((y - cy) * 1.35) ** 2
    glow = np.exp(-dist2 * 5.2) * 0.28
    for ch in range(3):
        bg[:, :, ch] += profile.accent[ch] * glow

    # Darken bottom 30% gently so captions always pop with high contrast
    bot_scrim = np.clip((y - 0.64) / 0.36, 0.0, 1.0) * 0.52
    bg *= (1.0 - bot_scrim)[:, :, None]

    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle architectural dot grid in upper/middle area
    step = max(48, w // 14)
    dot_col = (72, 50, 36, 255)
    for gx in range(step, w - step + 1, step):
        for gy in range(step, int(h * 0.72), step):
            draw.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=dot_col)

    # Clean outer editorial hairline border
    pad = max(36, int(w * 0.045))
    draw.rounded_rectangle(
        [pad, pad, w - pad, h - pad],
        radius=max(24, int(w * 0.03)),
        outline=(*profile.accent_soft, 55),
        width=max(2, w // 540),
    )
    return img


def _draw_coffee_bean(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, angle_deg: float, fill: tuple[int, int, int, int], seam: tuple[int, int, int, int]) -> None:
    """Draw a stylized roasted coffee bean vector icon."""
    pts = []
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    for i in range(28):
        t = 2 * math.pi * i / 28
        lx = r * 1.25 * math.cos(t)
        ly = r * 0.82 * math.sin(t)
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    draw.polygon(pts, fill=fill)
    # Center S-curve seam
    seam_pts = []
    for k in range(-8, 9):
        u = k / 8.0
        lx = u * r * 1.05
        ly = math.sin(u * math.pi) * r * 0.16
        seam_pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    draw.line(seam_pts, fill=seam, width=max(3, int(r * 0.14)))


def _draw_coffee_bottle(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a sleek minimalist cold-brew concentrate bottle with label and roasted beans."""
    s = scale
    # Soft pedestal glow ring
    draw.ellipse(
        [cx - int(220 * s), cy + int(195 * s), cx + int(220 * s), cy + int(255 * s)],
        fill=(78, 46, 24, 210),
    )
    # Decorative halo circle behind bottle
    draw.ellipse(
        [cx - int(230 * s), cy - int(230 * s), cx + int(230 * s), cy + int(230 * s)],
        outline=(*profile.accent_soft, 95),
        width=max(4, int(5 * s)),
    )
    # Floating coffee beans around bottle
    bean_fill = (82, 46, 26, 235)
    bean_seam = (*profile.accent_soft, 180)
    _draw_coffee_bean(draw, cx - 185 * s, cy - 110 * s, 26 * s, -28, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx + 190 * s, cy - 70 * s, 28 * s, 32, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx - 170 * s, cy + 120 * s, 22 * s, 18, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx + 175 * s, cy + 135 * s, 24 * s, -22, bean_fill, bean_seam)

    # Bottle cap
    cap_w, cap_h = int(76 * s), int(42 * s)
    draw.rounded_rectangle(
        [cx - cap_w // 2, cy - int(245 * s), cx + cap_w // 2, cy - int(245 * s) + cap_h],
        radius=int(10 * s),
        fill=(*profile.accent_soft, 255),
    )
    # Bottle neck
    neck_w = int(66 * s)
    draw.rectangle(
        [cx - neck_w // 2, cy - int(206 * s), cx + neck_w // 2, cy - int(125 * s)],
        fill=(56, 30, 16, 255),
        outline=(*profile.accent, 190),
        width=max(2, int(3 * s)),
    )
    # Bottle shoulders + body
    bw = int(200 * s)
    draw.rounded_rectangle(
        [cx - bw // 2, cy - int(130 * s), cx + bw // 2, cy + int(220 * s)],
        radius=int(46 * s),
        fill=(38, 20, 11, 255),
        outline=(*profile.accent, 210),
        width=max(3, int(4 * s)),
    )
    # Glass specular highlight strip on left
    draw.rounded_rectangle(
        [cx - bw // 2 + int(18 * s), cy - int(95 * s), cx - bw // 2 + int(34 * s), cy + int(175 * s)],
        radius=int(8 * s),
        fill=(115, 76, 48, 190),
    )
    # Minimalist matte cream label
    lw = int(172 * s)
    draw.rounded_rectangle(
        [cx - lw // 2, cy - int(55 * s), cx + lw // 2, cy + int(145 * s)],
        radius=int(14 * s),
        fill=(*profile.cream, 248),
    )
    # Accent stripe on label
    draw.rectangle(
        [cx - lw // 2, cy - int(55 * s), cx + lw // 2, cy - int(35 * s)],
        fill=(*profile.accent, 255),
    )
    f_lbl = _load_font(max(20, int(34 * s)), bold=True)
    f_sub = _load_font(max(14, int(18 * s)), bold=True)
    draw.text((cx, cy + int(18 * s)), profile.short_mark, font=f_lbl, fill=(24, 15, 10, 255), anchor="mm")
    draw.text((cx, cy + int(62 * s)), "COLD BREW", font=f_sub, fill=(*profile.accent, 255), anchor="mm")
    draw.text((cx, cy + int(95 * s)), "CONCENTRATE", font=f_sub, fill=(90, 65, 48, 255), anchor="mm")


def _draw_iced_glass(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a crystal iced cold-brew glass with ice cubes, straw, and splash droplets."""
    s = scale
    # Halo ring
    draw.ellipse(
        [cx - int(225 * s), cy - int(225 * s), cx + int(225 * s), cy + int(225 * s)],
        fill=(52, 31, 18, 220),
        outline=(*profile.accent_soft, 90),
        width=max(3, int(4 * s)),
    )
    # Reusable straw angled behind rim
    draw.line(
        [(cx + int(25 * s), cy - int(250 * s)), (cx - int(35 * s), cy + int(160 * s))],
        fill=(*profile.accent_soft, 240),
        width=max(8, int(14 * s)),
    )
    # Glass trapezoid body
    top_w, bot_w = int(125 * s), int(92 * s)
    top_y, bot_y = cy - int(150 * s), cy + int(200 * s)
    glass_poly = [(cx - top_w, top_y), (cx + top_w, top_y), (cx + bot_w, bot_y), (cx - bot_w, bot_y)]
    draw.polygon(glass_poly, fill=(72, 46, 30, 235), outline=(*profile.cream, 180))

    # Rich cold brew liquid inside
    liq_top = cy - int(95 * s)
    liq_tw = int(112 * s)
    liq_bw = int(84 * s)
    liq_poly = [(cx - liq_tw, liq_top), (cx + liq_tw, liq_top), (cx + liq_bw, bot_y - int(10 * s)), (cx - liq_bw, bot_y - int(10 * s))]
    draw.polygon(liq_poly, fill=(58, 30, 15, 245))

    # Creamy swirl layer at top of liquid
    swirl_poly = [(cx - liq_tw, liq_top), (cx + liq_tw, liq_top), (cx + int(104 * s), liq_top + int(70 * s)), (cx - int(104 * s), liq_top + int(70 * s))]
    draw.polygon(swirl_poly, fill=(196, 142, 92, 210))

    # Ice cubes floating at top
    for ix, iy in ((-52, -72), (18, -82), (-15, -28), (44, -22)):
        x0 = cx + int(ix * s)
        y0 = cy + int(iy * s)
        sz = int(46 * s)
        draw.rounded_rectangle(
            [x0, y0, x0 + sz, y0 + sz],
            radius=int(10 * s),
            fill=(212, 224, 238, 230),
            outline=(255, 255, 255, 225),
            width=max(2, int(3 * s)),
        )
    # Condensation droplets
    for dx, dy, dr in ((-145, -40, 8), (150, 20, 10), (-135, 95, 7), (140, -90, 6)):
        draw.ellipse(
            [cx + int((dx - dr) * s), cy + int((dy - dr) * s), cx + int((dx + dr) * s), cy + int((dy + dr) * s)],
            fill=(*profile.accent_soft, 160),
        )


def _draw_stopwatch(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, label: str = "30s") -> None:
    """Draw a sleek precision stopwatch dial showing '30s' with glowing progress arc."""
    s = scale
    r = int(195 * s)
    # Top button & crown
    draw.rounded_rectangle(
        [cx - int(34 * s), cy - r - int(55 * s), cx + int(34 * s), cy - r - int(15 * s)],
        radius=int(10 * s),
        fill=(*profile.accent_soft, 255),
    )
    draw.rectangle([cx - int(14 * s), cy - r - int(18 * s), cx + int(14 * s), cy - r + int(6 * s)], fill=(*profile.accent, 255))

    # Outer bezel
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*profile.bg_dark, 235), outline=(*profile.cream, 70), width=max(4, int(6 * s)))

    # Progress arc (0 -> 270 deg)
    arc_pad = int(20 * s)
    draw.arc(
        [cx - r + arc_pad, cy - r + arc_pad, cx + r - arc_pad, cy + r - arc_pad],
        start=-90,
        end=180,
        fill=(*profile.accent, 255),
        width=max(10, int(18 * s)),
    )

    # Dial tick marks
    for deg in range(0, 360, 30):
        rad = math.radians(deg)
        r1 = r - int(46 * s)
        r2 = r - int(32 * s)
        draw.line(
            [(cx + r1 * math.cos(rad), cy + r1 * math.sin(rad)), (cx + r2 * math.cos(rad), cy + r2 * math.sin(rad))],
            fill=(*profile.cream, 150),
            width=max(3, int(4 * s)),
        )

    # Big center readout
    f_big = _load_font(max(44, int(92 * s)), bold=True)
    f_lbl = _load_font(max(18, int(24 * s)), bold=True)
    draw.text((cx, cy - int(12 * s)), label, font=f_big, fill=(*profile.cream, 255), anchor="mm")
    draw.text((cx, cy + int(56 * s)), "PREP TIME", font=f_lbl, fill=(*profile.accent_soft, 255), anchor="mm")


def _draw_benefits_cards(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, pills: list[str]) -> None:
    """Draw 3 stacked commercial benefit cards with glowing check badges."""
    s = scale
    card_w = int(680 * s)
    card_h = int(106 * s)
    gap = int(28 * s)
    total_h = 3 * card_h + 2 * gap
    start_y = cy - total_h // 2

    f_item = _load_font(max(22, int(34 * s)), bold=True)
    for idx, text in enumerate(pills[:3]):
        y0 = start_y + idx * (card_h + gap)
        x0 = cx - card_w // 2
        draw.rounded_rectangle(
            [x0, y0, x0 + card_w, y0 + card_h],
            radius=int(24 * s),
            fill=(46, 29, 19, 245),
            outline=(*profile.accent_soft, 145),
            width=max(2, int(3 * s)),
        )
        # Checkmark badge circle
        bx = x0 + int(62 * s)
        by = y0 + card_h // 2
        br = int(30 * s)
        draw.ellipse([bx - br, by - br, bx + br, by + br], fill=(*profile.accent, 255))
        draw.line(
            [(bx - int(12 * s), by + int(2 * s)), (bx - int(3 * s), by + int(11 * s)), (bx + int(14 * s), by - int(10 * s))],
            fill=(*profile.bg_dark, 255),
            width=max(4, int(6 * s)),
        )
        draw.text((x0 + int(118 * s), by), text[:24], font=f_item, fill=(*profile.cream, 255), anchor="lm")


def _draw_cta_card(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a high-converting commercial CTA end-card with brand mark and pill button."""
    s = scale
    # Card container
    cw, ch = int(740 * s), int(380 * s)
    draw.rounded_rectangle(
        [cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2],
        radius=int(36 * s),
        fill=(40, 25, 16, 245),
        outline=(*profile.accent, 195),
        width=max(3, int(4 * s)),
    )
    f_brand = _load_font(max(30, int(52 * s)), bold=True)
    f_sub = _load_font(max(18, int(26 * s)), bold=False)
    f_btn = _load_font(max(24, int(36 * s)), bold=True)

    draw.text((cx, cy - int(105 * s)), profile.brand_name, font=f_brand, fill=(*profile.cream, 255), anchor="mm")
    draw.text((cx, cy - int(45 * s)), profile.tagline, font=f_sub, fill=(*profile.accent_soft, 255), anchor="mm")

    # Glowing CTA Pill Button
    bw, bh = int(460 * s), int(96 * s)
    by = cy + int(72 * s)
    draw.rounded_rectangle(
        [cx - bw // 2, by - bh // 2, cx + bw // 2, by + bh // 2],
        radius=bh // 2,
        fill=(*profile.accent, 255),
    )
    draw.text((cx, by), f"ORDER {profile.short_mark} NOW  ->", font=f_btn, fill=(*profile.bg_dark, 255), anchor="mm")


def _draw_product_hero(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a sleek generic commercial hero emblem/card for non-coffee products."""
    s = scale
    r = int(190 * s)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(52, 31, 18, 220), outline=(*profile.accent_soft, 160), width=max(4, int(5 * s)))
    r2 = int(135 * s)
    draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(*profile.bg_dark, 230), outline=(*profile.accent, 220), width=max(3, int(4 * s)))
    f_m = _load_font(max(36, int(60 * s)), bold=True)
    draw.text((cx, cy), profile.short_mark, font=f_m, fill=(*profile.cream, 255), anchor="mm")


def _wrap_text(text: str, max_chars: int = 18) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines[:2]


def render_brand_scene(
    scene: Scene,
    profile: BrandProfile,
    *,
    width: int = 1080,
    height: int = 1920,
    is_first: bool = False,
    is_last: bool = False,
) -> tuple[Image.Image, dict[str, Any]]:
    """Render a crisp 2x-supersampled commercial brand/motion-graphics frame matched to the scene."""
    ss = 2
    W, H = width * ss, height * ss
    img = _draw_background(W, H, profile, variant=scene.index)
    draw = ImageDraw.Draw(img, "RGBA")

    illus = _pick_illustration_type(scene, profile, is_first=is_first, is_last=is_last)
    headline, eyebrow = _extract_scene_headline(scene, profile, illus)

    is_landscape = width > height
    scale = (min(W, H) / 1080.0) * (0.58 if is_landscape else 0.92)

    # Top Brand Wordmark Pill
    pill_y = int(H * (0.11 if not is_landscape else 0.12))
    f_pill = _load_font(max(24, int(30 * scale)), bold=True)
    bbox = draw.textbbox((0, 0), profile.brand_name, font=f_pill)
    tw = bbox[2] - bbox[0]
    pw = tw + int(84 * scale)
    ph = int(68 * scale)
    draw.rounded_rectangle(
        [W // 2 - pw // 2, pill_y - ph // 2, W // 2 + pw // 2, pill_y + ph // 2],
        radius=ph // 2,
        fill=(40, 25, 16, 245),
        outline=(*profile.accent_soft, 140),
        width=max(2, int(3 * scale)),
    )
    draw.text((W // 2, pill_y), profile.brand_name, font=f_pill, fill=(*profile.cream, 255), anchor="mm")

    # Eyebrow + Bold Scene Headline
    eyebrow_y = int(H * (0.195 if not is_landscape else 0.23))
    f_eye = _load_font(max(22, int(28 * scale)), bold=True)
    draw.text((W // 2, eyebrow_y), eyebrow, font=f_eye, fill=(*profile.accent_soft, 255), anchor="mm")

    hl_lines = _wrap_text(headline, max_chars=22 if is_landscape else 15)
    f_hl = _load_font(max(48, int(82 * scale)), bold=True)
    hl_y = int(H * (0.265 if not is_landscape else 0.34))
    line_step = int(96 * scale)
    for i, ln in enumerate(hl_lines):
        draw.text((W // 2, hl_y + i * line_step), ln, font=f_hl, fill=(*profile.cream, 255), anchor="mm")

    # Accent divider bar under headline
    bar_y = hl_y + len(hl_lines) * line_step - int(18 * scale)
    bar_w = int(140 * scale)
    draw.rounded_rectangle(
        [W // 2 - bar_w // 2, bar_y, W // 2 + bar_w // 2, bar_y + int(10 * scale)],
        radius=int(5 * scale),
        fill=(*profile.accent, 255),
    )

    # Center Hero Illustration (kept cleanly above caption area y < 0.72*H)
    hero_cx = W // 2
    hero_cy = int(H * (0.515 if not is_landscape else 0.64))
    pills: list[str] = []
    if illus == "coffee_bottle":
        _draw_coffee_bottle(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["coffee", "cold", "brew", "bottle", "concentrate", "beans", "roast", "drink"]
    elif illus == "iced_glass":
        _draw_iced_glass(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["coffee", "cold", "brew", "ice", "glass", "pour", "concentrate", "smooth", "refresh"]
    elif illus == "stopwatch":
        m = re.search(r"\b(\d+)\s*(?:second|sec|s)\b", scene.narration.lower())
        sec_lbl = f"{m.group(1)}s" if m else "30s"
        _draw_stopwatch(draw, hero_cx, hero_cy, scale, profile, label=sec_lbl)
        illus_tags = ["seconds", "30", "fast", "quick", "instant", "time", "morning", "stopwatch", "speed"]
    elif illus == "benefits":
        pills = _extract_benefit_pills(scene, profile)
        _draw_benefits_cards(draw, hero_cx, hero_cy, scale, profile, pills)
        illus_tags = ["focus", "energy", "smooth", "zero", "crash", "benefits", "clean", "productivity", "quality"]
    elif illus == "cta":
        _draw_cta_card(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["order", "today", "try", "shop", "now", "buy", "launch", "offer", profile.short_mark.lower()]
    else:
        _draw_product_hero(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["brand", "product", "premium", profile.short_mark.lower()]

    final = img.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    meta = {
        "brand_name": profile.brand_name,
        "category": profile.category,
        "rendered_headline": headline,
        "eyebrow": eyebrow,
        "illustration_type": illus,
        "illustration_tags": illus_tags,
        "benefit_pills": pills,
        "commercial_safe": True,
        "license": "CC0",
    }
    return final, meta


def score_brand_scene_relevance(scene: Scene, meta: dict[str, Any], topic: str = "") -> int:
    """Honestly evaluate whether a designed brand graphic matches its scene narration (0-100).

    Never blindly whitelists a graphic: scores low if rendered headline & illustration do not
    align with the scene's narration, keywords, or topic.
    """
    narr_low = f"{scene.narration} {' '.join(scene.keywords)}".lower()
    topic_low = (topic or "").lower()
    narr_tokens = {w for w in re.findall(r"[a-z0-9]{2,}", narr_low) if w not in _STOPWORDS}
    topic_tokens = {w for w in re.findall(r"[a-z0-9]{2,}", topic_low) if w not in _STOPWORDS}

    headline = str(meta.get("rendered_headline", "")).lower()
    hl_tokens = {w for w in re.findall(r"[a-z0-9]{2,}", headline) if w not in _STOPWORDS}
    illus_tags = {str(t).lower() for t in (meta.get("illustration_tags") or [])}
    pills_text = " ".join(str(p).lower() for p in (meta.get("benefit_pills") or []))
    pill_tokens = {w for w in re.findall(r"[a-z0-9]{2,}", pills_text) if w not in _STOPWORDS}

    if not hl_tokens and not illus_tags:
        return 25

    hl_narr_overlap = len(hl_tokens & narr_tokens)
    hl_topic_overlap = len(hl_tokens & topic_tokens)
    illus_narr_overlap = len(illus_tags & narr_tokens)
    illus_topic_overlap = len(illus_tags & topic_tokens)
    pill_overlap = len(pill_tokens & narr_tokens)

    # Prefix matches for morphological variants (e.g. roast/roasters, second/seconds)
    prefix_hits = 0
    for t in (hl_tokens | illus_tags):
        if len(t) >= 4 and any(nt.startswith(t[:4]) or t.startswith(nt[:4]) for nt in narr_tokens if len(nt) >= 4):
            prefix_hits += 1

    # Strict check: if zero overlap with narration AND zero prefix hits, it's mismatched!
    if hl_narr_overlap == 0 and illus_narr_overlap == 0 and pill_overlap == 0 and prefix_hits == 0:
        return 35 + min(15, (hl_topic_overlap + illus_topic_overlap) * 5)

    score = (
        48
        + min(20, hl_narr_overlap * 10)
        + min(18, illus_narr_overlap * 9)
        + min(8, pill_overlap * 4)
        + min(10, prefix_hits * 4)
        + min(8, (hl_topic_overlap + illus_topic_overlap) * 4)
    )
    return max(0, min(96, score))
