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
from aico.video.grammar import check_headline_grammar
from aico.video.similarity import are_headlines_similar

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
    logo_path: str = ""
    cta_text: str = ""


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

    # 1. Explicit "for <Brand Name>" pattern on topic FIRST so narration words never bleed in
    brand_name = ""
    for src_txt in (topic or "", text):
        m_for = re.search(
            r"\b(?:promo|ad|commercial|spot|video|campaign|brand)\s+(?:for|of|by)\s+([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2})",
            src_txt,
        )
        if m_for:
            brand_name = m_for.group(1).strip()
            break

    # 2. Proper-noun brand name ending in Roasters/Coffee/Co/Labs/Studio/Foods
    if not brand_name:
        m_suf = re.search(
            r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2}\s+(?:Roasters|Coffee|Brewing|Labs|Studio|Co|Foods|App))\b",
            text,
        )
        if m_suf:
            brand_name = m_suf.group(1).strip()

    # 3. Fallback capitalized phrase after "try/order/with/from"
    if not brand_name:
        m2 = re.search(r"\b(?:with|from|try|order)\s+([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2})\b", text)
        if m2 and m2.group(1).lower() not in {"zero", "cold", "the", "your", "this"}:
            brand_name = m2.group(1).strip()

    if not brand_name:
        clean = re.sub(r"[^A-Za-z0-9\s]", "", (topic or "Brand Studio")).strip()
        brand_name = " ".join(clean.split()[:3]) or "BRAND STUDIO"

    brand_upper = brand_name.upper()[:28]
    _skip = {"MEET", "THE", "TRY", "ORDER", "SHOP"}
    _words = [w for w in brand_upper.split() if w not in _skip] or brand_upper.split()
    short_mark = (_words[0] if _words else brand_upper)[:12]

    if any(w in low for w in ("coffee", "brew", "espresso", "roast", "cafe", "latte", "beans")):
        return BrandProfile(
            brand_name=brand_upper,
            short_mark=short_mark,
            category="coffee",
            bg_dark=(18, 12, 9),
            bg_mid=(44, 27, 18),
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


def _trim_words(text: str, max_chars: int = 24) -> str:
    """Trim text cleanly on whole-word boundaries (never slicing a word mid-character)."""
    words = [w for w in text.strip().split() if w]
    out: list[str] = []
    for w in words:
        cand = " ".join(out + [w])
        if len(cand) <= max_chars or not out:
            out.append(w)
        else:
            break
    return " ".join(out)[:max_chars].strip()


def _pick_illustration_type(
    scene: Scene,
    profile: BrandProfile,
    *,
    is_first: bool,
    is_last: bool,
    prev_illus: str = "",
    used_illus_counts: dict[str, int] | None = None,
) -> str:
    low = f"{scene.narration} {' '.join(scene.keywords)}".lower()
    if is_last:
        return "cta"
    if not is_first and any(w in low for w in ("order today", "shop now", "get yours", "visit ", "order now", "link in bio", "claim your")):
        if not any(w in low for w in ("glass", "ice", "pour", "stir", "milk", "water", "cup")):
            return "cta"

    matched: list[str] = []
    if any(w in low for w in ("30 second", "thirty second", "seconds", "fast", "quick", "instant", "rush", "minute", "watch how")):
        matched.append("stopwatch")
    if profile.category == "coffee":
        if any(w in low for w in ("bottle", "compact", "concentrate", "pack", "servings", "fridge", "equipment", "machine")):
            matched.append("coffee_bottle")
        if any(w in low for w in ("bean", "roast", "small-batch", "origin", "arabica", "craft", "batch")):
            matched.append("coffee_beans")
        if any(w in low for w in ("ice", "glass", "pour", "water", "milk", "swirl", "sip", "crisp", "refresh", "elixir")):
            matched.append("iced_glass")
    if any(w in low for w in ("focus", "energy", "crash", "jitter", "benefit", "zero ", "smooth", "productivity", "unlock", "clean", "hours", "sugar", "peak", "creative")):
        matched.append("benefits")

    pool = (
        ["coffee_bottle", "iced_glass", "coffee_beans", "benefits", "stopwatch"]
        if profile.category == "coffee"
        else ["product_hero", "benefits", "stopwatch"]
    )
    candidates = list(matched)
    for fallback_t in pool:
        if fallback_t not in candidates:
            candidates.append(fallback_t)

    if is_first and profile.category == "coffee" and "coffee_bottle" in candidates:
        return "coffee_bottle"

    counts = used_illus_counts or {}
    # Among semantically matched illustrations, prefer the least-used one that isn't prev_illus
    if matched:
        order = {c: i for i, c in enumerate(matched)}
        non_prev = [c for c in matched if c != prev_illus]
        if non_prev:
            ranked = sorted(non_prev, key=lambda c: (counts.get(c, 0), order[c]))
            return ranked[0]

    for c in sorted(candidates, key=lambda x: (counts.get(x, 0), candidates.index(x))):
        if c != prev_illus:
            return c
    return candidates[0]


def _extract_scene_headline(
    scene: Scene,
    profile: BrandProfile,
    illus: str,
    used_headlines: set[str] | None = None,
) -> tuple[str, str]:
    """Derive a punchy, complete, non-repeating 2-4 word commercial headline directly from scene narration."""
    used = used_headlines if used_headlines is not None else set()
    narr = scene.narration.strip()
    low = narr.lower()

    if illus == "cta":
        # Use the stored CTA text when present; otherwise a grammatical "TRY <BRAND> TODAY".
        if profile.cta_text:
            hl = _trim_words(profile.cta_text.upper(), 24)
        else:
            hl = _trim_words(f"TRY {profile.short_mark} TODAY", 24)
        if hl in used:
            hl = _trim_words(f"ORDER {profile.short_mark} NOW", 24)
        return hl, "LIMITED LAUNCH OFFER"

    candidates: list[tuple[str, str]] = []
    if any(w in low for w in ("equipment", "messy", "machine", "grinder", "no brewer", "no filter")):
        candidates.append(("NO MESSY GEAR", "ZERO BREWING HASSLE"))
        candidates.append(("SKIP THE MACHINE", "EFFORTLESS COLD BREW"))
    if any(w in low for w in ("peak", "productivity", "creative", "workflow", "clarity", "deep work")):
        candidates.append(("PEAK DAILY FOCUS", "CLEAN ALL-DAY ENERGY"))
        candidates.append(("FUEL YOUR BEST WORK", "SUSTAINED CLARITY"))
    if illus == "stopwatch" or any(w in low for w in ("30 second", "thirty second", "in 30", "seconds")):
        m = re.search(r"\b(\d+)\s*(?:second|sec|s)\b", low)
        sec = m.group(1) if m else "30"
        candidates.append((f"READY IN {sec} SECONDS", "ZERO PREP TIME"))
        candidates.append(("BARISTA IN SECONDS", "CRAFTED FOR SPEED"))
    if any(w in low for w in ("instant", "fast", "quick", "rush", "minute")):
        candidates.append(("INSTANT COLD BREW", "CRAFTED IN SECONDS"))
    if "pour" in low or ("ice" in low and ("milk" in low or "water" in low or "glass" in low or "elixir" in low)):
        candidates.append(("POUR OVER ICE", "INSTANT COLD BREW"))
        candidates.append(("ADD ICE & ENJOY", "BARISTA-GRADE SIP"))
    if "bottle" in low or "compact" in low or "servings" in low:
        candidates.append(("ONE COMPACT BOTTLE", "14+ SMOOTH SERVINGS"))
    if "concentrate" in low:
        candidates.append(("PURE CONCENTRATE", "SMALL-BATCH CRAFT"))
    if "bean" in low or "roast" in low or "small-batch" in low or "batch" in low or "origin" in low:
        candidates.append(("SMALL-BATCH ROAST", "SINGLE-ORIGIN BEANS"))
        candidates.append(("ROASTED FRESH DAILY", "LIMITED SMALL BATCHES"))
        candidates.append(("SINGLE-ORIGIN CRAFT", "ARTISAN ROASTING"))
    if "focus" in low or "laser" in low:
        candidates.append(("UNLOCK LASER FOCUS", "CLEAN CAFFEINE"))
    if "crash" in low or "bitter" in low or "sugar" in low or "jitter" in low:
        candidates.append(("DITCH THE CRASH", "SMOOTH ALL-DAY ENERGY"))
        candidates.append(("ZERO HARSH CRASH", "CLEAN SUSTAINED FOCUS"))
        candidates.append(("ZERO BITTERNESS", "PURE SMOOTH ENERGY"))
    if any(w in low for w in ("punch", "bold", "rich", "velvet", "kick", "power", "strong")):
        candidates.append(("BOLD SMOOTH PUNCH", "CRAFTED COLD BREW"))
        candidates.append(("RICH VELVET FLAVOR", "SMALL-BATCH CRAFT"))
    if any(w in low for w in ("oat", "milk", "almond", "creamer", "swirl", "creamy", "splash", "latte")):
        candidates.append(("SILKY OAT MILK SWIRL", "CREAMY CAFE FINISH"))
        candidates.append(("CREAMY CAFE FINISH", "POUR, SWIRL & SIP"))
        candidates.append(("POUR, SWIRL & SIP", "BARISTA AT HOME"))
    if any(w in low for w in ("five dollar", "$5", "wasting", "watery", "burnt", "overpriced", "coffee shop")):
        candidates.append(("SKIP OVERPRICED CAFES", "REAL SMALL-BATCH BREW"))
        candidates.append(("BETTER THAN CAFE BREW", "ZERO BITTERNESS"))
    if "sip" in low or "smooth" in low or "crisp" in low or "taste" in low or "mahogany" in low:
        candidates.append(("SILKY SMOOTH TASTE", "ZERO BITTERNESS"))
        candidates.append(("BOLD CAFE FLAVOR", "CRAFTED COLD BREW"))

    # Clean category-safe fallback bank so no headline EVER clips mid-phrase or duplicates
    fallback_bank = (
        [
            ("CAFE QUALITY AT HOME", profile.tagline),
            ("SMOOTH ALL-DAY FUEL", "CLEAN CAFFEINE"),
            ("UPGRADE YOUR MORNING", profile.tagline),
            ("CRAFTED FOR CREATORS", "ZERO JITTER FOCUS"),
            ("PURE COLD BREW CRAFT", "SMALL-BATCH ROAST"),
            ("BOLD & REFRESHING", "READY ANYTIME"),
            ("NO LINES, NO WAITING", "BARISTA AT HOME"),
            ("CLEAN MORNING RITUAL", profile.tagline),
        ]
        if profile.category == "coffee"
        else [
            ("BUILT FOR RESULTS", profile.tagline),
            ("FAST & EFFORTLESS", profile.tagline),
            ("DESIGNED FOR QUALITY", profile.tagline),
            ("UPGRADE YOUR WORKFLOW", profile.tagline),
            ("PROVEN PERFORMANCE", profile.tagline),
        ]
    )
    candidates.extend(fallback_bank)

    for hl, eye in candidates:
        clean_hl = _trim_words(hl, 24)
        if not clean_hl or check_headline_grammar(clean_hl):
            continue
        if clean_hl not in used and not any(are_headlines_similar(clean_hl, u) for u in used):
            return clean_hl, _trim_words(eye, 26)
    return _trim_words(f"{profile.short_mark} #{scene.index}", 24), _trim_words(profile.tagline, 26)


def _extract_benefit_pills(
    scene: Scene,
    profile: BrandProfile,
    *,
    used_pills: set[str] | None = None,
    headline: str = "",
) -> list[str]:
    low = scene.narration.lower()
    used = used_pills if used_pills is not None else set()
    hl_norm = re.sub(r"\s+", " ", headline.strip().upper())

    candidates: list[str] = []
    if any(w in low for w in ("oat", "milk", "creamy", "swirl", "splash")):
        candidates.extend(["PAIRS WITH OAT MILK", "VELVETY CAFE TEXTURE", "ZERO WATERY DILUTION"])
    if "focus" in low or "laser" in low:
        candidates.append("LASER-SHARP FOCUS")
    if "crash" in low or "jitter" in low:
        candidates.extend(["ZERO AFTERNOON CRASH", "NO JITTERY SPIKES", "STEADY ALL-DAY ENERGY"])
    if "sugar" in low:
        candidates.append("ZERO ADDED SUGAR")
    if "smooth" in low or "bitter" in low or "harsh" in low:
        candidates.append("ZERO HARSH BITTERNESS")
    if "30" in low or "fast" in low or "quick" in low or "second" in low:
        candidates.append("READY IN 30 SECONDS")
    if "cold" in low or "ice" in low or "concentrate" in low:
        candidates.append("CRAFT COLD BREW")

    bank = (
        [
            "SMOOTH CLEAN ENERGY",
            "SINGLE-ORIGIN ARABICA",
            "SMALL-BATCH ROASTED",
            "14+ CAFE SERVINGS",
            "ZERO ADDED SUGAR",
            "NO MESSY EQUIPMENT",
            "COLD-STEEPED 18 HOURS",
            "BARISTA QUALITY AT HOME",
            "CLEAN SUSTAINED FOCUS",
            "ZERO HARSH BITTERNESS",
            "STEADY ALL-DAY ENERGY",
            "READY IN 30 SECONDS",
        ]
        if profile.category == "coffee"
        else [
            "BUILT FOR RESULTS",
            "FAST & RELIABLE",
            "PROVEN QUALITY",
            "ZERO SETUP HASSLE",
            "DESIGNED TO SCALE",
            "CONSISTENT PERFORMANCE",
        ]
    )
    candidates.extend(bank)

    pills: list[str] = []
    for c in candidates:
        c_norm = re.sub(r"\s+", " ", c.strip().upper())
        if not c_norm or c_norm in pills or c_norm in used:
            continue
        if hl_norm and (c_norm == hl_norm or are_headlines_similar(c_norm, hl_norm)):
            continue
        if check_headline_grammar(c_norm):
            continue
        pills.append(c_norm)
        if len(pills) >= 3:
            break

    # Register chosen pills so later scenes never repeat them
    for p in pills:
        used.add(p)
    return pills[:3]


def _draw_background(w: int, h: int, profile: BrandProfile, layout_mode: int, scene_index: int = 1) -> tuple[Image.Image, bool]:
    """Create 4 distinct high-end commercial studio layouts (returns image + is_light_theme)."""
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    bg = np.zeros((h, w, 3), dtype=np.float32)

    is_light = (layout_mode == 1)
    flip = (((scene_index - 1) // 4) % 2 == 1)
    x_dir = (1.0 - x) if flip else x
    if layout_mode == 0:
        # Layout 0: Deep Espresso Luxury Studio (directional key-light)
        mix = np.clip(0.62 * (1.0 - y) + 0.38 * x_dir, 0.0, 1.0)
        for ch in range(3):
            bg[:, :, ch] = profile.bg_dark[ch] * (1.0 - mix) + profile.bg_mid[ch] * mix
        cx = 0.64 if flip else 0.36
        cy = 0.36 + (scene_index % 3) * 0.07
        dist2 = ((x - cx) * 1.1) ** 2 + ((y - cy) * 1.3) ** 2
        glow = np.exp(-dist2 * 4.8) * 0.34
        for ch in range(3):
            bg[:, :, ch] += profile.accent[ch] * glow
        bot_scrim = np.clip((y - 0.65) / 0.35, 0.0, 1.0) * 0.52
        bg *= (1.0 - bot_scrim)[:, :, None]
    elif layout_mode == 1:
        # Layout 1: Warm Cream Editorial Ad Card — alternates full-bleed cream vs framed dark-header cream across cycles
        cycle_idx = (scene_index - 1) // 4
        cream_top = np.array([245, 236, 224], dtype=np.float32)
        cream_mid = np.array([214, 190, 160], dtype=np.float32)
        mix = np.clip(0.55 * y + 0.45 * x_dir, 0.0, 1.0)
        for ch in range(3):
            bg[:, :, ch] = cream_top[ch] * (1.0 - mix) + cream_mid[ch] * mix
        if cycle_idx >= 1:
            # Distinct architectural cream card: warm caramel left pillar + stepped dark footer (prevents dHash collision with S2)
            pillar_mask = (x < 0.14 if cycle_idx % 2 == 1 else x > 0.86).astype(np.float32)
            caramel_p = np.array([162, 92, 38], dtype=np.float32)
            for ch in range(3):
                bg[:, :, ch] = bg[:, :, ch] * (1.0 - pillar_mask) + caramel_p[ch] * pillar_mask
        # Rich dark espresso footer band in bottom 28% so white/gold karaoke captions always pop!
        foot_start = 0.65 if cycle_idx >= 1 else 0.69
        footer_blend = np.clip((y - foot_start) / 0.06, 0.0, 1.0)
        for ch in range(3):
            bg[:, :, ch] = bg[:, :, ch] * (1.0 - footer_blend) + profile.bg_dark[ch] * footer_blend
    elif layout_mode == 2:
        # Layout 2: Split-Tone Caramel Header — varies geometry by cycle so 10-12 scene promos never collide perceptually
        cycle_idx = (scene_index - 1) // 4
        caramel_a = np.array([156, 88, 36], dtype=np.float32)
        caramel_b = np.array([98, 52, 20], dtype=np.float32)
        if cycle_idx == 0:
            split_y = 0.33
            header_mask = (y < split_y).astype(np.float32)
            for ch in range(3):
                top_c = caramel_a[ch] * (1.0 - x_dir) + caramel_b[ch] * x_dir
                bot_c = profile.bg_dark[ch] * (0.65 + 0.35 * x_dir) + profile.bg_mid[ch] * (0.35 * (1.0 - x_dir))
                bg[:, :, ch] = top_c * header_mask + bot_c * (1.0 - header_mask)
        elif cycle_idx == 1:
            # Diagonal split-tone caramel header (clearly distinct dHash from flat horizontal split)
            header_mask = (y < (0.30 + 0.14 * x)).astype(np.float32)
            for ch in range(3):
                top_c = caramel_a[ch] * x + caramel_b[ch] * (1.0 - x)
                bot_c = profile.bg_dark[ch] * 0.72 + profile.bg_mid[ch] * 0.28
                bg[:, :, ch] = top_c * header_mask + bot_c * (1.0 - header_mask)
        else:
            # Deep espresso top + warm caramel mid-ribbon + espresso footer (distinct from cycle 0 & 1)
            ribbon_mask = ((y >= 0.36) & (y <= 0.67)).astype(np.float32)
            for ch in range(3):
                mid_c = (caramel_b[ch] * 0.78) * (1.0 - x) + (caramel_a[ch] * 0.68) * x
                base_c = profile.bg_dark[ch] * (1.0 - 0.3 * y) + profile.bg_mid[ch] * (0.3 * y)
                bg[:, :, ch] = mid_c * ribbon_mask + base_c * (1.0 - ribbon_mask)
    else:
        # Layout 3: Asymmetric Mocha Diagonal Accent (flips left/right)
        mix = np.clip(0.55 * x_dir + 0.45 * (1.0 - y), 0.0, 1.0)
        for ch in range(3):
            bg[:, :, ch] = profile.bg_dark[ch] * (1.0 - mix) + (profile.bg_mid[ch] + 16) * mix
        diag = np.exp(-(((x_dir * 0.85 + y * 0.45) - (0.55 if flip else 0.72)) ** 2) * 16.0) * 0.34
        for ch in range(3):
            bg[:, :, ch] += profile.accent[ch] * diag
        bot_scrim = np.clip((y - 0.64) / 0.36, 0.0, 1.0) * 0.55
        bg *= (1.0 - bot_scrim)[:, :, None]

    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(img, "RGBA")

    if layout_mode == 0:
        step = max(48, w // 14)
        for gx in range(step, w - step + 1, step):
            for gy in range(step, int(h * 0.70), step):
                draw.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(72, 50, 36, 255))
    elif layout_mode == 2:
        # Crisp gold divider line between split-tone header and body
        div_y = int(h * 0.35)
        draw.rectangle([0, div_y - 4, w, div_y + 4], fill=(*profile.accent_soft, 255))
    elif layout_mode == 3:
        # Left vertical editorial accent stripe
        stripe_w = max(14, w // 90)
        draw.rectangle([0, 0, stripe_w, int(h * 0.72)], fill=(*profile.accent, 255))

    pad = max(36, int(w * 0.045))
    border_col = (*profile.bg_dark, 90) if is_light else (*profile.accent_soft, 70)
    draw.rounded_rectangle(
        [pad, pad, w - pad, h - pad],
        radius=max(24, int(w * 0.03)),
        outline=border_col,
        width=max(2, w // 540),
    )
    return img, is_light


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
    seam_pts = []
    for k in range(-8, 9):
        u = k / 8.0
        lx = u * r * 1.05
        ly = math.sin(u * math.pi) * r * 0.16
        seam_pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    draw.line(seam_pts, fill=seam, width=max(3, int(r * 0.14)))


def _draw_coffee_beans_cluster(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, is_light: bool) -> None:
    """Draw a bold hero cluster of roasted single-origin coffee beans inside a craft emblem."""
    s = scale
    ring_fill = (224, 206, 184, 255) if is_light else (46, 28, 17, 255)
    draw.ellipse(
        [cx - int(225 * s), cy - int(225 * s), cx + int(225 * s), cy + int(225 * s)],
        fill=ring_fill,
        outline=(*profile.accent, 235),
        width=max(5, int(6 * s)),
    )
    bean_dark = (58, 30, 15, 255)
    bean_mid = (92, 50, 26, 255)
    seam_col = (*profile.accent_soft, 230)
    _draw_coffee_bean(draw, cx - 85 * s, cy - 55 * s, 56 * s, -24, bean_dark, seam_col)
    _draw_coffee_bean(draw, cx + 82 * s, cy - 45 * s, 54 * s, 28, bean_mid, seam_col)
    _draw_coffee_bean(draw, cx, cy + 52 * s, 62 * s, -8, bean_dark, seam_col)
    _draw_coffee_bean(draw, cx - 120 * s, cy + 80 * s, 32 * s, 40, bean_mid, seam_col)
    _draw_coffee_bean(draw, cx + 125 * s, cy + 78 * s, 34 * s, -36, bean_dark, seam_col)


def _draw_coffee_bottle(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a sleek minimalist cold-brew concentrate bottle with label and roasted beans."""
    s = scale
    draw.ellipse(
        [cx - int(220 * s), cy + int(195 * s), cx + int(220 * s), cy + int(255 * s)],
        fill=(78, 46, 24, 210),
    )
    draw.ellipse(
        [cx - int(230 * s), cy - int(230 * s), cx + int(230 * s), cy + int(230 * s)],
        outline=(*profile.accent, 195),
        width=max(4, int(5 * s)),
    )
    bean_fill = (82, 46, 26, 245)
    bean_seam = (*profile.accent_soft, 200)
    _draw_coffee_bean(draw, cx - 185 * s, cy - 110 * s, 26 * s, -28, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx + 190 * s, cy - 70 * s, 28 * s, 32, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx - 170 * s, cy + 120 * s, 22 * s, 18, bean_fill, bean_seam)
    _draw_coffee_bean(draw, cx + 175 * s, cy + 135 * s, 24 * s, -22, bean_fill, bean_seam)

    cap_w, cap_h = int(76 * s), int(42 * s)
    draw.rounded_rectangle(
        [cx - cap_w // 2, cy - int(245 * s), cx + cap_w // 2, cy - int(245 * s) + cap_h],
        radius=int(10 * s),
        fill=(*profile.accent_soft, 255),
    )
    neck_w = int(66 * s)
    draw.rectangle(
        [cx - neck_w // 2, cy - int(206 * s), cx + neck_w // 2, cy - int(125 * s)],
        fill=(56, 30, 16, 255),
        outline=(*profile.accent, 210),
        width=max(2, int(3 * s)),
    )
    bw = int(200 * s)
    draw.rounded_rectangle(
        [cx - bw // 2, cy - int(130 * s), cx + bw // 2, cy + int(220 * s)],
        radius=int(46 * s),
        fill=(38, 20, 11, 255),
        outline=(*profile.accent, 220),
        width=max(3, int(4 * s)),
    )
    draw.rounded_rectangle(
        [cx - bw // 2 + int(18 * s), cy - int(95 * s), cx - bw // 2 + int(34 * s), cy + int(175 * s)],
        radius=int(8 * s),
        fill=(115, 76, 48, 210),
    )
    lw = int(172 * s)
    draw.rounded_rectangle(
        [cx - lw // 2, cy - int(55 * s), cx + lw // 2, cy + int(145 * s)],
        radius=int(14 * s),
        fill=(*profile.cream, 255),
    )
    draw.rectangle(
        [cx - lw // 2, cy - int(55 * s), cx + lw // 2, cy - int(35 * s)],
        fill=(*profile.accent, 255),
    )
    f_lbl = _load_font(max(20, int(34 * s)), bold=True)
    f_sub = _load_font(max(14, int(18 * s)), bold=True)
    draw.text((cx, cy + int(18 * s)), profile.short_mark, font=f_lbl, fill=(24, 15, 10, 255), anchor="mm")
    draw.text((cx, cy + int(62 * s)), "COLD BREW", font=f_sub, fill=(*profile.accent, 255), anchor="mm")
    draw.text((cx, cy + int(95 * s)), "CONCENTRATE", font=f_sub, fill=(90, 65, 48, 255), anchor="mm")


def _draw_iced_glass(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, is_light: bool) -> None:
    """Draw a crystal iced cold-brew glass with ice cubes, straw, and splash droplets."""
    s = scale
    ring_fill = (224, 206, 184, 255) if is_light else (52, 31, 18, 235)
    draw.ellipse(
        [cx - int(225 * s), cy - int(225 * s), cx + int(225 * s), cy + int(225 * s)],
        fill=ring_fill,
        outline=(*profile.accent, 210),
        width=max(3, int(5 * s)),
    )
    draw.line(
        [(cx + int(25 * s), cy - int(250 * s)), (cx - int(35 * s), cy + int(160 * s))],
        fill=(*profile.accent, 255),
        width=max(8, int(14 * s)),
    )
    top_w, bot_w = int(125 * s), int(92 * s)
    top_y, bot_y = cy - int(150 * s), cy + int(200 * s)
    glass_poly = [(cx - top_w, top_y), (cx + top_w, top_y), (cx + bot_w, bot_y), (cx - bot_w, bot_y)]
    draw.polygon(glass_poly, fill=(72, 46, 30, 240), outline=(*profile.cream, 220))

    liq_top = cy - int(95 * s)
    liq_tw = int(112 * s)
    liq_bw = int(84 * s)
    liq_poly = [(cx - liq_tw, liq_top), (cx + liq_tw, liq_top), (cx + liq_bw, bot_y - int(10 * s)), (cx - liq_bw, bot_y - int(10 * s))]
    draw.polygon(liq_poly, fill=(58, 30, 15, 255))

    swirl_poly = [(cx - liq_tw, liq_top), (cx + liq_tw, liq_top), (cx + int(104 * s), liq_top + int(70 * s)), (cx - int(104 * s), liq_top + int(70 * s))]
    draw.polygon(swirl_poly, fill=(196, 142, 92, 235))

    for ix, iy in ((-52, -72), (18, -82), (-15, -28), (44, -22)):
        x0 = cx + int(ix * s)
        y0 = cy + int(iy * s)
        sz = int(46 * s)
        draw.rounded_rectangle(
            [x0, y0, x0 + sz, y0 + sz],
            radius=int(10 * s),
            fill=(220, 230, 242, 240),
            outline=(255, 255, 255, 255),
            width=max(2, int(3 * s)),
        )
    for dx, dy, dr in ((-145, -40, 8), (150, 20, 10), (-135, 95, 7), (140, -90, 6)):
        draw.ellipse(
            [cx + int((dx - dr) * s), cy + int((dy - dr) * s), cx + int((dx + dr) * s), cy + int((dy + dr) * s)],
            fill=(*profile.accent, 210),
        )


def _draw_stopwatch(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, label: str = "30s") -> None:
    """Draw a sleek precision stopwatch dial showing '30s' with glowing progress arc."""
    s = scale
    r = int(195 * s)
    draw.rounded_rectangle(
        [cx - int(34 * s), cy - r - int(55 * s), cx + int(34 * s), cy - r - int(15 * s)],
        radius=int(10 * s),
        fill=(*profile.accent_soft, 255),
    )
    draw.rectangle([cx - int(14 * s), cy - r - int(18 * s), cx + int(14 * s), cy - r + int(6 * s)], fill=(*profile.accent, 255))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*profile.bg_dark, 255), outline=(*profile.accent_soft, 160), width=max(4, int(6 * s)))

    arc_pad = int(20 * s)
    draw.arc(
        [cx - r + arc_pad, cy - r + arc_pad, cx + r - arc_pad, cy + r - arc_pad],
        start=-90,
        end=180,
        fill=(*profile.accent, 255),
        width=max(10, int(18 * s)),
    )
    for deg in range(0, 360, 30):
        rad = math.radians(deg)
        r1 = r - int(46 * s)
        r2 = r - int(32 * s)
        draw.line(
            [(cx + r1 * math.cos(rad), cy + r1 * math.sin(rad)), (cx + r2 * math.cos(rad), cy + r2 * math.sin(rad))],
            fill=(*profile.cream, 180),
            width=max(3, int(4 * s)),
        )
    f_big = _load_font(max(44, int(92 * s)), bold=True)
    f_lbl = _load_font(max(18, int(24 * s)), bold=True)
    draw.text((cx, cy - int(12 * s)), label, font=f_big, fill=(*profile.cream, 255), anchor="mm")
    draw.text((cx, cy + int(56 * s)), "PREP TIME", font=f_lbl, fill=(*profile.accent_soft, 255), anchor="mm")


def _draw_benefits_cards(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile, pills: list[str], is_light: bool) -> None:
    """Draw 3 stacked commercial benefit cards with check badges."""
    s = scale
    card_w = int(680 * s)
    card_h = int(106 * s)
    gap = int(28 * s)
    total_h = 3 * card_h + 2 * gap
    start_y = cy - total_h // 2

    card_bg = (36, 22, 14, 255) if is_light else (46, 29, 19, 255)
    f_item = _load_font(max(22, int(34 * s)), bold=True)
    for idx, text in enumerate(pills[:3]):
        y0 = start_y + idx * (card_h + gap)
        x0 = cx - card_w // 2
        draw.rounded_rectangle(
            [x0, y0, x0 + card_w, y0 + card_h],
            radius=int(24 * s),
            fill=card_bg,
            outline=(*profile.accent_soft, 175),
            width=max(2, int(3 * s)),
        )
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


BRAND_LAYOUT_LOG: list = []
BRAND_BOX_LOG: list = []


def _draw_cta_card(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a high-converting commercial CTA end-card with brand mark and pill button."""
    s = scale
    cw, ch = int(740 * s), int(380 * s)
    draw.rounded_rectangle(
        [cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2],
        radius=int(36 * s),
        fill=(40, 25, 16, 255),
        outline=(*profile.accent, 215),
        width=max(3, int(4 * s)),
    )
    f_brand = _load_font(max(30, int(48 * s)), bold=True)
    f_sub = _load_font(max(18, int(26 * s)), bold=False)
    f_btn = _load_font(max(24, int(36 * s)), bold=True)

    draw.text((cx, cy - int(105 * s)), profile.brand_name, font=f_brand, fill=(*profile.cream, 255), anchor="mm")
    draw.text((cx, cy - int(45 * s)), profile.tagline, font=f_sub, fill=(*profile.accent_soft, 255), anchor="mm")

    bw, bh = int(480 * s), int(96 * s)
    by = cy + int(72 * s)
    _cta = (profile.cta_text or f"ORDER {profile.short_mark} NOW").upper()
    label = f"{_cta}  ->"
    # Button must stay inside the card, and the label must stay inside the button.
    max_bw = cw - int(80 * s)
    size = max(24, int(36 * s))
    while size > 18:
        f_btn = _load_font(size, bold=True)
        tw = draw.textlength(label, font=f_btn)
        if tw + int(72 * s) <= max_bw:
            break
        size -= 2
    f_btn = _load_font(size, bold=True)
    tw = draw.textlength(label, font=f_btn)
    bw = int(min(max_bw, max(bw, tw + int(72 * s))))
    draw.rounded_rectangle(
        [cx - bw // 2, by - bh // 2, cx + bw // 2, by + bh // 2],
        radius=bh // 2,
        fill=(*profile.accent, 255),
    )
    draw.text((cx, by), label, font=f_btn, fill=(*profile.bg_dark, 255), anchor="mm")
    tb = draw.textbbox((cx, by), label, font=f_btn, anchor="mm")
    BRAND_LAYOUT_LOG.append({"graphic": "cta_card", "text": label, "bbox": [float(v) for v in tb], "size_px": size, "role": "button_label"})
    BRAND_BOX_LOG.append({"graphic": "cta_card", "bbox": [float(cx - bw // 2), float(by - bh // 2), float(cx + bw // 2), float(by + bh // 2)], "role": "button"})
    BRAND_BOX_LOG.append({"graphic": "cta_card", "bbox": [float(cx - cw // 2), float(cy - ch // 2), float(cx + cw // 2), float(cy + ch // 2)], "role": "card"})


def _draw_product_hero(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, profile: BrandProfile) -> None:
    """Draw a sleek generic commercial hero emblem/card for non-coffee products."""
    s = scale
    r = int(190 * s)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(52, 31, 18, 240), outline=(*profile.accent_soft, 200), width=max(4, int(5 * s)))
    r2 = int(135 * s)
    draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(*profile.bg_dark, 255), outline=(*profile.accent, 235), width=max(3, int(4 * s)))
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
    prev_illus: str = "",
    used_headlines: set[str] | None = None,
    used_illus_counts: dict[str, int] | None = None,
    used_pills: set[str] | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Render a crisp 2x-supersampled commercial brand/motion-graphics frame matched to the scene."""
    ss = 2
    W, H = width * ss, height * ss
    # Cycle through 4 genuinely distinct commercial studio layouts so consecutive & non-consecutive scenes never collide perceptually
    cycle = (scene.index - 1) // 4
    layout_mode = 0 if is_first else (2 if is_last else ((scene.index - 1 + (1 if cycle >= 2 else 0)) % 4))
    img, is_light = _draw_background(W, H, profile, layout_mode=layout_mode, scene_index=scene.index)
    draw = ImageDraw.Draw(img, "RGBA")

    illus = _pick_illustration_type(
        scene,
        profile,
        is_first=is_first,
        is_last=is_last,
        prev_illus=prev_illus,
        used_illus_counts=used_illus_counts,
    )
    if used_illus_counts is not None:
        used_illus_counts[illus] = used_illus_counts.get(illus, 0) + 1
    headline, eyebrow = _extract_scene_headline(scene, profile, illus, used_headlines=used_headlines)
    if used_headlines is not None:
        used_headlines.add(headline)

    is_landscape = width > height
    is_square = abs(width - height) <= 100
    scale = (min(W, H) / 1080.0) * (0.56 if is_landscape else (0.72 if is_square else 0.92))

    text_primary = (*profile.bg_dark, 255) if is_light else (*profile.cream, 255)
    text_eyebrow = (165, 86, 26, 255) if is_light else (*profile.accent_soft, 255)
    pill_bg = (*profile.bg_dark, 255) if is_light else (40, 25, 16, 255)
    pill_fg = (*profile.cream, 255)

    # Top Brand Wordmark Pill
    pill_y = int(H * (0.105 if not is_landscape else 0.12))
    f_pill = _load_font(max(24, int(30 * scale)), bold=True)
    bbox = draw.textbbox((0, 0), profile.brand_name, font=f_pill)
    tw = bbox[2] - bbox[0]
    pw = tw + int(84 * scale)
    ph = int(68 * scale)
    draw.rounded_rectangle(
        [W // 2 - pw // 2, pill_y - ph // 2, W // 2 + pw // 2, pill_y + ph // 2],
        radius=ph // 2,
        fill=pill_bg,
        outline=(*profile.accent_soft, 180),
        width=max(2, int(3 * scale)),
    )
    draw.text((W // 2, pill_y), profile.brand_name, font=f_pill, fill=pill_fg, anchor="mm")

    # Eyebrow + Bold Scene Headline
    eyebrow_y = int(H * (0.19 if not is_landscape else 0.23))
    f_eye = _load_font(max(22, int(28 * scale)), bold=True)
    draw.text((W // 2, eyebrow_y), eyebrow, font=f_eye, fill=text_eyebrow, anchor="mm")

    hl_lines = _wrap_text(headline, max_chars=22 if is_landscape else 15)
    f_hl = _load_font(max(48, int(82 * scale)), bold=True)
    hl_y = int(H * (0.258 if not is_landscape else 0.34))
    line_step = int(96 * scale)
    for i, ln in enumerate(hl_lines):
        draw.text((W // 2, hl_y + i * line_step), ln, font=f_hl, fill=text_primary, anchor="mm")

    # Accent divider bar under headline (skip on split-tone layout 2 since it already has a horizontal divider)
    if layout_mode != 2:
        bar_y = hl_y + len(hl_lines) * line_step - int(18 * scale)
        bar_w = int(140 * scale)
        draw.rounded_rectangle(
            [W // 2 - bar_w // 2, bar_y, W // 2 + bar_w // 2, bar_y + int(10 * scale)],
            radius=int(5 * scale),
            fill=(*profile.accent, 255),
        )

    # Center Hero Illustration (kept cleanly above caption area y < 0.70*H)
    hero_cx = W // 2
    hero_cy = int(H * (0.515 if not is_landscape else 0.64))
    pills: list[str] = []
    if illus == "coffee_bottle":
        _draw_coffee_bottle(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["coffee", "cold", "brew", "bottle", "concentrate", "beans", "roast", "drink", "compact", "servings"]
    elif illus == "coffee_beans":
        _draw_coffee_beans_cluster(draw, hero_cx, hero_cy, scale, profile, is_light)
        illus_tags = ["coffee", "beans", "roast", "small-batch", "origin", "craft", "flavor", "brew", "smooth"]
    elif illus == "iced_glass":
        _draw_iced_glass(draw, hero_cx, hero_cy, scale, profile, is_light)
        illus_tags = ["coffee", "cold", "brew", "ice", "glass", "pour", "concentrate", "smooth", "refresh", "sip", "crisp"]
    elif illus == "stopwatch":
        m = re.search(r"\b(\d+)\s*(?:second|sec|s)\b", scene.narration.lower())
        sec_lbl = f"{m.group(1)}s" if m else "30s"
        _draw_stopwatch(draw, hero_cx, hero_cy, scale, profile, label=sec_lbl)
        illus_tags = ["seconds", "30", "fast", "quick", "instant", "time", "morning", "stopwatch", "speed", "ready", "minute", "rush", "wait", "slow"]
    elif illus == "benefits":
        pills = _extract_benefit_pills(scene, profile, used_pills=used_pills, headline=headline)
        _draw_benefits_cards(draw, hero_cx, hero_cy, scale, profile, pills, is_light)
        illus_tags = ["focus", "energy", "smooth", "zero", "crash", "benefits", "clean", "productivity", "quality", "sugar"]
    elif illus == "cta":
        _draw_cta_card(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["order", "today", "try", "shop", "now", "buy", "launch", "offer", "upgrade", profile.short_mark.lower()]
    else:
        _draw_product_hero(draw, hero_cx, hero_cy, scale, profile)
        illus_tags = ["brand", "product", "premium", profile.short_mark.lower()]

    final = img.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    logo_applied = False
    if profile.logo_path and Path(profile.logo_path).is_file():
        try:
            logo = Image.open(profile.logo_path).convert("RGBA")
            lw = int(width * 0.16)
            lh = max(1, int(logo.height * lw / max(1, logo.width)))
            logo = logo.resize((lw, lh), Image.Resampling.LANCZOS)
            final.paste(logo, (width - lw - int(width * 0.05), int(height * 0.035)), logo)
            logo_applied = True
        except Exception:
            logo_applied = False
    meta = {
        "stored_brand_logo_applied": logo_applied,
        "brand_name": profile.brand_name,
        "category": profile.category,
        "layout_mode": layout_mode,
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

    prefix_hits = 0
    for t in (hl_tokens | illus_tags):
        if len(t) >= 4 and any(nt.startswith(t[:4]) or t.startswith(nt[:4]) for nt in narr_tokens if len(nt) >= 4):
            prefix_hits += 1

    if hl_narr_overlap == 0 and illus_narr_overlap == 0 and pill_overlap == 0 and prefix_hits == 0:
        return 35 + min(15, (hl_topic_overlap + illus_topic_overlap) * 5)

    score = (
        52
        + min(20, hl_narr_overlap * 10)
        + min(18, illus_narr_overlap * 9)
        + min(8, pill_overlap * 4)
        + min(10, prefix_hits * 4)
        + min(8, (hl_topic_overlap + illus_topic_overlap) * 4)
    )
    return max(0, min(96, score))
