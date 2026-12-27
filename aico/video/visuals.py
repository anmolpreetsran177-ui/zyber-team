"""Visual acquisition & 1080x1920 vertical scene preparation (no watermarks, no stretching)."""

from __future__ import annotations

import hashlib
import io
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from aico.logutil import get_logger
from aico.video.models import Scene
from aico.video.brand_graphics import (
    extract_brand_profile,
    is_promo_or_brand_topic,
    render_brand_scene,
    score_brand_scene_relevance,
)
from aico.video.editorial_cards import render_archival_editorial_card
from aico.video.semantic import (
    EraContext,
    check_era_and_artifacts,
    check_subject_attribution,
    compute_dhash,
    detect_story_era,
    inspect_image_with_gemini_vision,
    is_perceptual_duplicate,
    normalize_source_key,
    score_metadata_relevance,
    verify_commercial_license,
    write_credits_manifest,
)
from aico.video.similarity import (
    ImageFingerprint,
    compare_fingerprints,
    compute_image_fingerprint,
    normalize_series_key,
)

log = get_logger("aico.video.visuals")

WIKIMEDIA_USER_AGENT = "ZyberVideoStudio/2.0 (https://github.com/anmolpreetsran177-ui/zyber-team)"
ALLOWED_WIKIMEDIA_LICENSES = ("public domain", "cc0", "cc by", "cc-by", "pd")

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under", "about",
    "after", "before", "their", "there", "where", "when", "what", "which", "while", "whose",
    "were", "been", "have", "had", "has", "was", "are", "not", "but", "out", "off", "all",
    "one", "two", "three", "four", "five", "single", "only", "never", "ever", "more", "most",
    "very", "just", "still", "then", "than", "them", "they", "his", "her", "him", "she",
    "man", "men", "woman", "people", "years", "later", "minutes", "days", "time", "story",
    "unsolved", "mystery", "true", "crime", "secret", "cinematic", "dramatic", "lighting",
    "vertical", "photography", "moody", "noir", "ultra", "detailed", "text", "watermark",
    "vintage", "scene", "style", "shot", "close", "view", "dark", "deep",
})

_REJECT_TITLE_TOKENS = (
    "screenshot", "logo", "icon", "generic", "diagram", "chart", "wikipedia", "wiki",
    "coat of arms", "flag of", "seal of", "emblem", "stamp", "book cover", "poster",
    "flyer", "meme", "svg", "button", "banner", "signature", "autograph", "map of",
    "locator map", "schematic", "graph", "table", "infographic", "collage", "plaque",
    "historical marker", "grave", "gravestone", "tombstone", "cemetery", "headstone",
    "volunteer fire", "fire department", "fire station", "firehouse", "courthouse",
    "city hall", "post office", "high school", "elementary school", "church of",
    "headshot", "selfie", "mugshot",
    "ad for", "advertisement", "advert", "commercial ad", "newspaper", "nytimes",
    "gazette", "headline", "magazine", "front page", "page scan", "document",
    "washing machine", "appliance", "football", "soccer", "crest", "emblem", "500px", "lifeguard", "bikini", "selfie", "krasnojarsk",
    "cartoon", "comic", "clipart", "vector", "infographic", "brochure", "catalog",
    "catalogue", "menu", "receipt", "ticket stub", "postage", "postcard", "trading card",
    "album cover", "dvd", "vhs", "thumbnail", "oyster bar", "hotel", "motel", "restaurant", "cafe", "storefront", "supermarket",
    "cookies", "cookie", "baking", "pastry", "cupcake", "cake", "recipe", "dessert", "candy", "chocolate", "ice cream",
    "terracotta", "potted", "pots", "planter", "wall shelves", "shelves", "diy", "craft", "parchment", "rossell",
    "tea", "coffee cup", "mug", "plate", "dish", "salad", "pasta", "pizza", "burger", "bread",
    "hallway", "shutters", "bedroom", "kitchen", "bathroom", "living room", "couch", "sofa", "curtain", "pillow",
    "furniture", "decor", "decoration", "colorful", "ceramic", "pottery", "vase", "garden", "gardening",
    "wedding", "birthday", "bouquet", "flower", "flowers", "cat", "dog", "puppy", "kitten",
    "toy", "toys", "lego", "plush", "doll", "fashion", "makeup", "cosmetic", "jewelry",
    "retail", "shopping", "market stall", "classroom", "laptop", "smartphone", "iphone", "disneyland", "disney", "theme park", "amusement park",
)

_BIOPORTRAIT_CAT_TOKENS = (
    "living people", "births", "deaths", "portraits of", "people from", "actors",
    "politicians", "psychologists", "writers", "scientists", "athletes", "musicians",
)

_AMBIGUOUS_SINGLE_WORDS = frozenset({
    "money", "note", "case", "file", "line", "hand", "time", "back", "side", "name",
    "life", "work", "part", "turn", "left", "right", "high", "long", "real", "open",
    "cold", "dead", "lost", "last", "next", "made", "took", "went", "came", "found",
    "mystery", "crime", "secret", "evidence", "story", "truth", "shadow", "shadows",
})


@dataclass
class _CandidatePhoto:
    url: str
    title: str
    description: str
    categories: str
    credit: str
    width: int
    height: int
    source: str  # "wikipedia" | "openverse" | "wikimedia"
    tags: list[str] = field(default_factory=list)
    license: str = ""
    author: str = ""


def _tokenize(text: str) -> set[str]:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    words = re.findall(r"[a-z0-9]{3,}", clean.lower())
    return {w for w in words if w not in _STOPWORDS}


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def _aspect_ok(width: int, height: int) -> bool:
    if width < 450 or height < 350:
        return False
    ratio = width / float(height)
    return 0.35 <= ratio <= 2.65


def _is_rejected_photo(cand: _CandidatePhoto, allowed_context: str) -> bool:
    """Reject off-topic signs, fire departments, logos, diagrams, and unrelated human portraits."""
    ctx_low = allowed_context.lower()
    title_low = cand.title.lower()
    desc_low = cand.description.lower()
    cats_low = cand.categories.lower()
    combined = f"{title_low} {desc_low}"

    if cand.source == "openverse":
        if re.search(r"[\U0001F300-\U0001FAFF]", cand.title):
            return True
        if re.match(r"^(?:dsc|img|dscf|dscn|p10)[_\-]?\d+", title_low):
            return True
    ctx_tokens = _tokenize(ctx_low)
    for bad in _REJECT_TITLE_TOKENS:
        if bad in title_low and bad not in ctx_low:
            bad_toks = _tokenize(bad)
            if bad_toks and (bad_toks & ctx_tokens):
                continue
            return True
        if bad in ("volunteer fire", "fire department", "fire station", "screenshot", "diagram", "infographic"):
            if bad in combined and bad not in ctx_low:
                return True

    # Reject biographical portraits of unrelated people (e.g., "John Money" when searching "money")
    if cand.source != "wikipedia":
        is_bio = any(tok in cats_low for tok in _BIOPORTRAIT_CAT_TOKENS)
        if is_bio:
            # Allow only if a proper name word from the title appears in the scene/topic context
            title_stem = re.sub(r"^file:", "", title_low)
            title_stem = re.sub(r"\.[a-z0-9]+$", "", title_stem)
            name_words = [w for w in re.findall(r"[a-z]{4,}", title_stem) if w not in _STOPWORDS and w not in _AMBIGUOUS_SINGLE_WORDS]
            if not name_words or not all(w in ctx_low for w in name_words[:2]):
                return True
        # Also catch Wikimedia "First Last (YYYY)" portrait naming patterns
        if re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+\s*\(\d{4}\)", cand.title):
            title_stem = re.sub(r"^File:", "", cand.title)
            m = re.search(r"\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\s*\(\d{4}\)", title_stem)
            if m and (m.group(1).lower() not in ctx_low or m.group(2).lower() not in ctx_low):
                return True
    return False


def _score_candidate(cand: _CandidatePhoto, scene: Scene, topic: str = "") -> float:
    """Compute relevance score of a candidate photo for a specific scene."""
    context = f"{topic} {scene.narration} {scene.visual_prompt} {' '.join(scene.keywords)}"
    if _is_rejected_photo(cand, context):
        return -10.0

    kw_tokens = _tokenize(" ".join(scene.keywords))
    topic_tokens = _tokenize(topic)
    scene_tokens = _tokenize(f"{scene.narration} {scene.visual_prompt}")
    context_tokens = kw_tokens | scene_tokens | topic_tokens

    clean_title = re.sub(r"^file:", "", cand.title, flags=re.IGNORECASE)
    clean_title = re.sub(r"\.(?:jpe?g|png|webp)$", "", clean_title, flags=re.IGNORECASE)
    cand_title_tokens = _tokenize(clean_title)
    cand_all_tokens = _tokenize(f"{clean_title} {cand.description} {' '.join(cand.tags)} {cand.categories}")

    kw_title_overlap = len(kw_tokens & cand_title_tokens)
    kw_all_overlap = len(kw_tokens & cand_all_tokens)
    scene_overlap = len(scene_tokens & cand_all_tokens)
    topic_overlap = len(topic_tokens & cand_all_tokens)

    # For Openverse stock photos, enforce title precision so unrelated objects don't sneak in
    if cand.source == "openverse":
        matched_title = cand_title_tokens & context_tokens
        unmatched_title = cand_title_tokens - context_tokens
        if not (cand_title_tokens & (kw_tokens | topic_tokens)):
            return -5.0
        precision = len(matched_title) / max(1, len(cand_title_tokens))
        if len(cand_title_tokens) >= 3 and precision < 0.40:
            return -5.0

    score = (
        kw_title_overlap * 3.5
        + kw_all_overlap * 2.0
        + scene_overlap * 0.9
        + topic_overlap * 1.8
    )

    if cand.source == "openverse":
        unmatched_title = cand_title_tokens - context_tokens
        score -= len(unmatched_title) * 1.4
    elif cand.source == "wikimedia":
        unmatched_title = cand_title_tokens - context_tokens
        # Allow up to 2 extra filename tokens (year/place/photographer), penalize off-topic clutter
        score -= max(0, len(unmatched_title) - 2) * 0.8

    # Wikipedia & Commons Category archival photos from the exact topic get a strong base bonus
    if cand.source in ("wikipedia", "commons_category"):
        score += 4.5

    # Prefer portrait or balanced photos for 9:16 vertical crop (less cropping loss)
    if cand.height >= cand.width:
        score += 0.8
    elif cand.width / max(1, cand.height) <= 1.6:
        score += 0.4

    # Prefer higher resolution
    if cand.width >= 900 and cand.height >= 700:
        score += 0.5
    return score


def _apply_cinematic_grade(img: Image.Image, width: int = 1080, height: int = 1920, mood: str = "mystery") -> Image.Image:
    """Center-crop to exact 9:16 without stretching and apply subtle cinema grade + caption scrim."""
    fitted = ImageOps.fit(img.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
    if mood == "mystery":
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        fitted = ImageEnhance.Color(fitted).enhance(0.88)
        fitted = ImageEnhance.Brightness(fitted).enhance(0.92)
    else:
        fitted = ImageEnhance.Contrast(fitted).enhance(1.06)

    arr = np.asarray(fitted, dtype=np.float32)
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    x = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :, None]
    top_scrim = np.clip((0.18 - y) / 0.18, 0.0, 1.0) * 0.42
    bot_scrim = np.clip((y - 0.58) / 0.42, 0.0, 1.0) * 0.58
    rad = np.clip((x * x + (y * 2.0 - 1.0) ** 2 - 0.45) * 0.25, 0.0, 0.30)
    darkness = np.clip(1.0 - (top_scrim + bot_scrim + rad), 0.22, 1.0)
    graded = np.clip(arr * darkness, 0, 255).astype(np.uint8)
    return Image.fromarray(graded, mode="RGB")


def _is_valid_visual(img: Image.Image) -> bool:
    if img.width < 350 or img.height < 350:
        return False
    small = img.convert("RGB").resize((240, 240))
    arr = np.asarray(small, dtype=np.float32)
    if float(np.std(arr)) < 12.0:
        return False

    # Reject scanned newspaper pages / black-and-white ads / white-background text graphics
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    sat = np.max(arr, axis=2) - np.min(arr, axis=2)
    bright_paper_frac = float(np.mean((lum > 185.0) & (sat < 28.0)))
    high_contrast_text_edges = float(np.mean(np.abs(np.diff(lum, axis=1)) > 55.0))
    if bright_paper_frac > 0.42 and high_contrast_text_edges > 0.11:
        return False
    if bright_paper_frac > 0.65 and float(np.mean(sat)) < 22.0:
        return False

    # Reject screenshots / white-bordered collages (flat pure-white vertical or horizontal bands)
    white_cols = float(np.mean((np.mean(lum, axis=0) > 235.0) & (np.std(lum, axis=0) < 18.0)))
    white_rows = float(np.mean((np.mean(lum, axis=1) > 235.0) & (np.std(lum, axis=1) < 18.0)))
    if white_cols > 0.08 or white_rows > 0.12:
        return False

    # Reject near-black / severely underexposed night photos (e.g. pitch-black frame with one tiny lamp)
    mean_lum = float(np.mean(lum))
    dark_frac = float(np.mean(lum < 28.0))
    if mean_lum < 26.0 or (dark_frac > 0.72 and mean_lum < 42.0):
        return False
    return True


def _crop_pollinations_watermark(img: Image.Image) -> Image.Image:
    """Trim the bottom 9% strip where Pollinations stamps its corner logo."""
    cut_h = max(300, int(round(img.height * 0.91)))
    return img.crop((0, 0, img.width, cut_h))


def _fetch_pollinations(
    prompt: str,
    seed: int,
    *,
    timeout: float = 40.0,
    state: dict[str, Any] | None = None,
) -> Image.Image | None:
    """Fetch AI visual from Pollinations, cropping bottom watermark and short-circuiting on HTTP 402."""
    if state is not None and state.get("pollinations_blocked"):
        return None
    encoded = urllib.parse.quote(prompt[:280], safe="")
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=768&height=1440&nologo=true&seed={seed}"
    )
    for attempt in range(2):
        try:
            if attempt > 0:
                time.sleep(2.5)
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(url, headers={"User-Agent": WIKIMEDIA_USER_AGENT})
            if resp.status_code == 200 and "image" in resp.headers.get("content-type", ""):
                img = Image.open(io.BytesIO(resp.content))
                img.load()
                img = _crop_pollinations_watermark(img)
                if _is_valid_visual(img):
                    return img
            elif resp.status_code in (401, 402, 403):
                log.info("Pollinations returned HTTP %d; disabling for remaining scenes", resp.status_code)
                if state is not None:
                    state["pollinations_blocked"] = True
                return None
            elif resp.status_code in (429, 502, 503, 504):
                continue
            else:
                return None
        except Exception as exc:
            log.warning("Pollinations fetch failed (attempt %d): %s", attempt + 1, exc)
    return None


def _clean_wiki_search_query(topic: str) -> str:
    """Remove generic filler words so Wikipedia finds the actual subject article."""
    words = [w for w in re.findall(r"[A-Za-z0-9.\-']+", topic) if w.lower() not in {
        "the", "unsolved", "mystery", "mysteries", "story", "true", "crime", "secret",
        "secrets", "of", "about", "a", "an", "famous", "real", "short", "video", "make",
    }]
    return " ".join(words).strip() or topic.strip()


def _wikimedia_get(client: httpx.Client, url: str, params: dict[str, Any] | None = None) -> httpx.Response | None:
    """GET with Wikimedia-compliant User-Agent and polite 429 retry."""
    for attempt in range(3):
        try:
            resp = client.get(url, params=params, headers={"User-Agent": WIKIMEDIA_USER_AGENT})
            if resp.status_code == 200:
                return resp
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "2.5") or "2.5")
                time.sleep(min(6.0, max(1.5, retry_after)))
                continue
            return resp
        except Exception as exc:
            log.warning("HTTP GET failed (%s): %s", url[:60], exc)
            time.sleep(1.0)
    return None


def _fetch_wikipedia_topic_media(
    topic: str,
    wiki_topic: str = "",
    *,
    timeout: float = 15.0,
) -> list[_CandidatePhoto]:
    """Fetch curated, license-verified archival photographs from the topic's Wikipedia article."""
    query = (wiki_topic or "").strip() or _clean_wiki_search_query(topic)
    if not query or len(query) < 3:
        return []

    candidates: list[_CandidatePhoto] = []
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            slug = ""
            if wiki_topic.strip():
                slug = wiki_topic.strip().replace(" ", "_")
            else:
                sr = _wikimedia_get(
                    client,
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "srlimit": "4",
                        "format": "json",
                    },
                )
                if not sr or sr.status_code != 200:
                    return []
                hits = sr.json().get("query", {}).get("search", [])
                q_tokens = _tokenize(query)
                for h in hits:
                    t = str(h.get("title", ""))
                    t_low = t.lower()
                    if t_low.startswith(("list of ", "category:", "template:")) or "disambiguation" in t_low or "episodes" in t_low:
                        continue
                    if not q_tokens or (q_tokens & _tokenize(t)):
                        slug = t.replace(" ", "_")
                        break
            if not slug:
                return []

            mr = _wikimedia_get(
                client,
                f"https://en.wikipedia.org/api/rest_v1/page/media-list/{urllib.parse.quote(slug, safe='()_.-')}",
            )
            if not mr or mr.status_code != 200:
                return []
            items = [i for i in mr.json().get("items", []) if i.get("type") == "image"]
            captions_by_title: dict[str, str] = {}
            file_titles: list[str] = []
            for item in items:
                ft = str(item.get("title", ""))
                ft_low = ft.lower()
                if not ft_low.startswith("file:") or not ft_low.endswith((".jpg", ".jpeg", ".png")):
                    continue
                if any(bad in ft_low for bad in _REJECT_TITLE_TOKENS):
                    continue
                cap = _strip_html((item.get("caption") or {}).get("text", ""))
                captions_by_title[ft.replace("_", " ")] = cap
                file_titles.append(ft)
                if len(file_titles) >= 15:
                    break

            if not file_titles:
                return []

            # Batch-fetch licenses, URLs, and sizes in ONE Wikimedia API call
            info_resp = _wikimedia_get(
                client,
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "titles": "|".join(file_titles),
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata|size",
                    "iiurlwidth": "1200",
                    "format": "json",
                },
            )
            if not info_resp or info_resp.status_code != 200:
                return []
            pages = (info_resp.json().get("query") or {}).get("pages") or {}
            for page in pages.values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                meta = info.get("extmetadata") or {}
                lic_raw = str((meta.get("LicenseShortName") or {}).get("value", ""))
                ok_lic, lic_clean = verify_commercial_license(lic_raw)
                if not ok_lic:
                    continue
                author = _strip_html(str((meta.get("Artist") or {}).get("value", "")))[:80]
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                if not _aspect_ok(w, h):
                    continue
                img_url = info.get("thumburl") or info.get("url") or ""
                if not img_url:
                    continue
                title = str(page.get("title", "File"))
                desc = _strip_html(str((meta.get("ImageDescription") or {}).get("value", "")))
                cap = captions_by_title.get(title, "")
                cats = _strip_html(str((meta.get("Categories") or {}).get("value", "")))
                candidates.append(
                    _CandidatePhoto(
                        url=img_url,
                        title=title,
                        description=f"{cap} {desc}".strip(),
                        categories=cats,
                        credit=f"Wikipedia/Wikimedia Commons: {title} ({lic_clean})",
                        width=w,
                        height=h,
                        source="wikipedia",
                        license=lic_clean,
                        author=author,
                    )
                )
    except Exception as exc:
        log.warning("Wikipedia topic media fetch failed: %s", exc)
    return candidates


def _fetch_commons_category_media(
    topic: str,
    wiki_topic: str = "",
    *,
    timeout: float = 15.0,
) -> list[_CandidatePhoto]:
    """Fetch curated archival paintings, engravings, maps, and photos from Wikimedia Commons Category:<Subject>."""
    query = (wiki_topic or "").strip() or _clean_wiki_search_query(topic)
    if not query or len(query) < 3:
        return []

    candidates: list[_CandidatePhoto] = []
    seen_keys: set[str] = set()
    cat_title = f"Category:{query.replace(' ', '_')}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = _wikimedia_get(
                client,
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "categorymembers",
                    "gcmtitle": cat_title,
                    "gcmnamespace": "6",
                    "gcmtype": "file",
                    "gcmlimit": "25",
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata|size",
                    "iiurlwidth": "1200",
                    "format": "json",
                },
            )
            if not resp or resp.status_code != 200:
                return []
            pages = (resp.json().get("query") or {}).get("pages") or {}
            for page in pages.values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                title = str(page.get("title", ""))
                t_low = title.lower()
                if not t_low.endswith((".jpg", ".jpeg", ".png")):
                    continue
                if any(bad in t_low for bad in _REJECT_TITLE_TOKENS):
                    continue
                skey = normalize_source_key(title=title)
                if skey and skey in seen_keys:
                    continue
                meta = info.get("extmetadata") or {}
                lic_raw = str((meta.get("LicenseShortName") or {}).get("value", ""))
                ok_lic, lic_clean = verify_commercial_license(lic_raw)
                if not ok_lic:
                    continue
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                if not _aspect_ok(w, h):
                    continue
                img_url = info.get("thumburl") or info.get("url") or ""
                if not img_url:
                    continue
                author = _strip_html(str((meta.get("Artist") or {}).get("value", "")))[:80]
                desc = _strip_html(str((meta.get("ImageDescription") or {}).get("value", "")))
                cats = _strip_html(str((meta.get("Categories") or {}).get("value", "")))
                if skey:
                    seen_keys.add(skey)
                candidates.append(
                    _CandidatePhoto(
                        url=img_url,
                        title=title,
                        description=desc,
                        categories=cats,
                        credit=f"Wikimedia Commons ({cat_title}): {title} ({lic_clean})",
                        width=w,
                        height=h,
                        source="commons_category",
                        license=lic_clean,
                        author=author,
                    )
                )
    except Exception as exc:
        log.warning("Commons category media fetch failed for '%s': %s", cat_title, exc)
    return candidates


def _fetch_commons_categories_list(
    category_titles: list[str],
    *,
    per_cat_limit: int = 12,
    timeout: float = 15.0,
) -> list[_CandidatePhoto]:
    """Fetch commercial-safe archival images from a curated list of Wikimedia Commons categories ($0)."""
    candidates: list[_CandidatePhoto] = []
    seen_keys: set[str] = set()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for idx, cat_title in enumerate(category_titles):
                if idx > 0:
                    time.sleep(0.35)
                resp = _wikimedia_get(
                    client,
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "categorymembers",
                        "gcmtitle": cat_title,
                        "gcmnamespace": "6",
                        "gcmtype": "file",
                        "gcmlimit": str(per_cat_limit),
                        "prop": "imageinfo",
                        "iiprop": "url|extmetadata|size",
                        "iiurlwidth": "1200",
                        "format": "json",
                    },
                )
                if not resp or resp.status_code != 200:
                    continue
                pages = (resp.json().get("query") or {}).get("pages") or {}
                for page in pages.values():
                    infos = page.get("imageinfo") or []
                    if not infos:
                        continue
                    info = infos[0]
                    title = str(page.get("title", ""))
                    t_low = title.lower()
                    if not t_low.endswith((".jpg", ".jpeg", ".png")):
                        continue
                    if any(bad in t_low for bad in _REJECT_TITLE_TOKENS):
                        continue
                    skey = normalize_source_key(title=title)
                    if skey and skey in seen_keys:
                        continue
                    meta = info.get("extmetadata") or {}
                    lic_raw = str((meta.get("LicenseShortName") or {}).get("value", ""))
                    ok_lic, lic_clean = verify_commercial_license(lic_raw)
                    if not ok_lic:
                        continue
                    w = int(info.get("width") or 0)
                    h = int(info.get("height") or 0)
                    if not _aspect_ok(w, h):
                        continue
                    img_url = info.get("thumburl") or info.get("url") or ""
                    if not img_url:
                        continue
                    author = _strip_html(str((meta.get("Artist") or {}).get("value", "")))[:80]
                    desc = _strip_html(str((meta.get("ImageDescription") or {}).get("value", "")))
                    cats = _strip_html(str((meta.get("Categories") or {}).get("value", "")))
                    if skey:
                        seen_keys.add(skey)
                    candidates.append(
                        _CandidatePhoto(
                            url=img_url,
                            title=title,
                            description=desc,
                            categories=cats or cat_title,
                            credit=f"Wikimedia Commons ({cat_title}): {title} ({lic_clean})",
                            width=w,
                            height=h,
                            source="commons_category",
                            license=lic_clean,
                            author=author,
                        )
                    )
    except Exception as exc:
        log.warning("Contextual Commons category fetch failed: %s", exc)
    return candidates


def _fetch_loc_public_domain_media(
    queries: list[str],
    *,
    per_query: int = 8,
    timeout: float = 15.0,
) -> list[_CandidatePhoto]:
    """Fetch verified Public Domain historical engravings, maps & photos from Library of Congress ($0, no API key)."""
    candidates: list[_CandidatePhoto] = []
    seen_urls: set[str] = set()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for idx, q in enumerate(queries[:3]):
                if idx > 0:
                    time.sleep(0.35)
                resp = client.get(
                    "https://www.loc.gov/pictures/search/",
                    params={"q": q, "fo": "json", "c": str(per_query)},
                    headers={"User-Agent": WIKIMEDIA_USER_AGENT},
                )
                if resp.status_code != 200:
                    continue
                items = resp.json().get("results") or []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    title = str(it.get("title") or "").strip()
                    t_low = title.lower()
                    if not title or any(bad in t_low for bad in _REJECT_TITLE_TOKENS):
                        continue
                    img_obj = it.get("image") or {}
                    img_url = str(img_obj.get("full") or img_obj.get("thumb") or "").strip()
                    if not img_url:
                        continue
                    if img_url.startswith("//"):
                        img_url = "https:" + img_url
                    if not img_url.startswith("http") or img_url in seen_urls:
                        continue
                    if img_url.lower().endswith((".svg", ".gif", ".tif", ".tiff")):
                        continue
                    seen_urls.add(img_url)
                    creator = str(it.get("creator") or "Library of Congress").strip()[:80]
                    subjects = " ".join(str(s) for s in (it.get("subjects") or [])[:5])
                    candidates.append(
                        _CandidatePhoto(
                            url=img_url,
                            title=title[:140],
                            description=subjects[:240],
                            categories="Library of Congress Public Domain",
                            credit=f"Library of Congress Prints & Photographs: {title[:90]} (Public Domain)",
                            width=1024,
                            height=768,
                            source="loc_pd",
                            license="Public Domain",
                            author=creator,
                        )
                    )
    except Exception as exc:
        log.warning("Library of Congress fetch failed: %s", exc)
    return candidates


def _contextual_archival_sources(full_story_text: str, era: EraContext) -> tuple[list[str], list[str]]:
    """Return (commons_categories, loc_queries) tailored to a historical documentary's subject & era."""
    low = full_story_text.lower()
    cats: list[str] = []
    loc_qs: list[str] = []
    if any(w in low for w in ("mary celeste", "brigantine", "atlantic", "ship", "sailor", "maritime", "voyage", "azores", "gibraltar")):
        cats.extend(
            [
                "Category:Brigantines",
                "Category:Old_maps_of_the_Atlantic_Ocean",
                "Category:Maps_of_the_Azores",
                "Category:Old_maps_of_Gibraltar",
                "Category:Ship_logbooks",
                "Category:Barrels_in_art",
                "Category:19th-century_maritime_paintings",
            ]
        )
        loc_qs.extend(["brigantine sailing ship 19th century", "atlantic ocean nautical chart 1870", "wooden barrels cargo ship"])
    elif any(w in low for w in ("alcatraz", "prison", "escape", "inmate")):
        cats.extend(["Category:Alcatraz_Island", "Category:Alcatraz_Federal_Penitentiary"])
        loc_qs.extend(["alcatraz prison", "alcatraz island"])
    elif era.is_historical:
        cats.extend(["Category:19th-century_paintings", "Category:Old_maps"])
        loc_qs.append("19th century historical engraving")
    return cats, loc_qs


def _create_detail_recrop(
    img: Image.Image,
    variant: int,
    *,
    width: int = 1080,
    height: int = 1920,
    mood: str = "mystery",
) -> Image.Image:
    """Create a distinct Ken Burns documentary detail crop from an already-approved on-topic archival image."""
    rgb = img.convert("RGB")
    iw, ih = rgb.size
    # 4 distinct framing regions (upper-left, lower-right, upper-right, lower-left dramatic zoom)
    boxes = (
        (0.00, 0.00, 0.64, 0.64),
        (0.36, 0.34, 1.00, 1.00),
        (0.34, 0.00, 1.00, 0.66),
        (0.00, 0.32, 0.66, 1.00),
    )
    x0f, y0f, x1f, y1f = boxes[variant % len(boxes)]
    crop_box = (
        int(round(iw * x0f)),
        int(round(ih * y0f)),
        max(int(round(iw * x0f)) + 200, int(round(iw * x1f))),
        max(int(round(ih * y0f)) + 200, int(round(ih * y1f))),
    )
    cropped = rgb.crop(crop_box)
    return _apply_cinematic_grade(cropped, width=width, height=height, mood=mood)


def _build_scene_queries(scene: Scene) -> list[str]:
    """Generate clean 2-word photographic search queries (never a bare ambiguous noun)."""
    queries: list[str] = []
    seen: set[str] = set()

    def _add(q: str) -> None:
        cleaned = " ".join(q.split())[:55].strip()
        words = cleaned.split()
        if not cleaned or cleaned.lower() in seen:
            return
        if len(words) == 1 and words[0].lower() in _AMBIGUOUS_SINGLE_WORDS:
            return
        seen.add(cleaned.lower())
        queries.append(cleaned)

    # 1. Multi-word keywords directly (best signal)
    for kw in scene.keywords:
        if len(kw.split()) >= 2:
            _add(kw)

    # 2. Pairs of single-word keywords (never ambiguous lone words)
    single_kws = [kw.strip() for kw in scene.keywords if len(kw.split()) == 1 and len(kw.strip()) >= 3]
    if len(single_kws) >= 2:
        _add(f"{single_kws[0]} {single_kws[1]}")
    if len(single_kws) >= 3:
        _add(f"{single_kws[0]} {single_kws[2]}")

    # 3. Concrete noun pairs extracted from visual_prompt
    prompt_words = [
        w for w in re.findall(r"[a-z]{4,}", scene.visual_prompt.lower())
        if w not in _STOPWORDS and w not in _AMBIGUOUS_SINGLE_WORDS
    ]
    if len(prompt_words) >= 2:
        _add(f"{prompt_words[0]} {prompt_words[1]}")
    if len(prompt_words) >= 4:
        _add(f"{prompt_words[2]} {prompt_words[3]}")

    # 4. Safe concrete single keyword only if not ambiguous
    for kw in single_kws:
        if kw.lower() not in _AMBIGUOUS_SINGLE_WORDS:
            _add(kw)

    return queries[:4]


def _fetch_openverse_pool(
    scenes: list[Scene],
    *,
    max_requests: int = 4,
    timeout: float = 15.0,
) -> list[_CandidatePhoto]:
    """Fetch a shared pool of CC0/PD/CC-BY photographs from Openverse (stays under anonymous rate limit)."""
    pool: list[_CandidatePhoto] = []
    seen_urls: set[str] = set()
    queries: list[str] = []
    seen_q: set[str] = set()

    # Pick diverse queries spread across scenes
    step = max(1, len(scenes) // max(1, max_requests))
    ordered_scenes = scenes[::step] + [s for s in scenes if s not in scenes[::step]]
    for scene in ordered_scenes:
        for q in _build_scene_queries(scene):
            ql = q.lower()
            if ql not in seen_q:
                seen_q.add(ql)
                queries.append(q)
                break
        if len(queries) >= max_requests:
            break

    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for idx, q in enumerate(queries):
                if idx > 0:
                    time.sleep(0.5)
                resp = client.get(
                    "https://api.openverse.org/v1/images/",
                    params={
                        "q": q,
                        "page_size": "20",
                        "license_type": "commercial,modification",
                        "category": "photograph",
                    },
                    headers={"User-Agent": WIKIMEDIA_USER_AGENT},
                )
                if resp.status_code == 429:
                    log.info("Openverse rate-limited after %d request(s); continuing with pool", idx)
                    break
                if resp.status_code != 200:
                    continue
                for item in resp.json().get("results", []):
                    img_url = str(item.get("url") or "")
                    if not img_url or img_url in seen_urls:
                        continue
                    w = int(item.get("width") or 0)
                    h = int(item.get("height") or 0)
                    if not _aspect_ok(w, h):
                        continue
                    lic_raw = str(item.get("license") or "")
                    ok_lic, lic_clean = verify_commercial_license(lic_raw)
                    if not ok_lic:
                        continue
                    src = str(item.get("source") or "openverse")
                    author = str(item.get("creator") or "").strip()[:80]
                    title = str(item.get("title") or q)
                    tags = [str(t.get("name", "")) for t in (item.get("tags") or []) if isinstance(t, dict)]
                    seen_urls.add(img_url)
                    pool.append(
                        _CandidatePhoto(
                            url=img_url,
                            title=title,
                            description=f"{title} {' '.join(tags)}".strip(),
                            categories="",
                            credit=f"Openverse/{src}: {title[:60]} ({lic_clean})",
                            width=w,
                            height=h,
                            source="openverse",
                            tags=tags,
                            license=lic_clean,
                            author=author,
                        )
                    )
    except Exception as exc:
        log.warning("Openverse pool fetch failed: %s", exc)
    return pool


def _search_wikimedia_candidates(
    client: httpx.Client,
    query: str,
    *,
    limit: int = 12,
) -> list[_CandidatePhoto]:
    """Search Wikimedia Commons for licensed high-res photos with full metadata for scoring."""
    resp = _wikimedia_get(
        client,
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size",
            "iiurlwidth": "1200",
            "format": "json",
        },
    )
    if not resp or resp.status_code != 200:
        return []
    pages = (resp.json().get("query") or {}).get("pages") or {}
    out: list[_CandidatePhoto] = []
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        meta = info.get("extmetadata") or {}
        lic_raw = str((meta.get("LicenseShortName") or {}).get("value", ""))
        ok_lic, lic_clean = verify_commercial_license(lic_raw)
        if not ok_lic:
            continue
        author = _strip_html(str((meta.get("Artist") or {}).get("value", "")))[:80]
        title = str(page.get("title", ""))
        if not title.lower().endswith((".jpg", ".jpeg")):
            continue
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if not _aspect_ok(w, h):
            continue
        img_url = info.get("thumburl") or info.get("url") or ""
        if not img_url:
            continue
        desc = _strip_html(str((meta.get("ImageDescription") or {}).get("value", "")))
        obj_name = _strip_html(str((meta.get("ObjectName") or {}).get("value", "")))
        cats = _strip_html(str((meta.get("Categories") or {}).get("value", "")))
        out.append(
            _CandidatePhoto(
                url=img_url,
                title=title,
                description=f"{obj_name} {desc}".strip(),
                categories=cats,
                credit=f"Wikimedia Commons: {title} ({lic_clean})",
                width=w,
                height=h,
                source="wikimedia",
                license=lic_clean,
                author=author,
            )
        )
    return out


def _download_photo(client: httpx.Client, url: str) -> Image.Image | None:
    resp = _wikimedia_get(client, url)
    if not resp or resp.status_code != 200:
        return None
    try:
        img = Image.open(io.BytesIO(resp.content))
        img.load()
        if _is_valid_visual(img):
            return img
    except Exception:
        return None
    return None


def _fetch_wikimedia(
    keywords: list[str],
    used_urls: set[str],
    timeout: float = 15.0,
    *,
    scene: Scene | None = None,
    topic: str = "",
    used_titles: set[str] | None = None,
    min_score: float = 2.5,
    extra_queries: list[str] | None = None,
) -> tuple[Image.Image | None, str]:
    """Scored Wikimedia Commons photo fetcher (backwards-compatible signature)."""
    dummy = scene or Scene(index=1, narration=" ".join(keywords), visual_prompt=" ".join(keywords), keywords=keywords)
    queries = list(extra_queries or []) + (_build_scene_queries(dummy) or [" ".join(keywords[:2]) or "night landscape"])
    seen_q: set[str] = set()
    dedup_queries: list[str] = []
    for q in queries:
        ql = q.strip().lower()
        if ql and ql not in seen_q:
            seen_q.add(ql)
            dedup_queries.append(q.strip())
    titles_seen = used_titles if used_titles is not None else set()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for qi, q in enumerate(dedup_queries[:2]):
                if qi > 0:
                    time.sleep(0.8)
                cands = _search_wikimedia_candidates(client, q, limit=12)
                scored = [
                    (_score_candidate(c, dummy, topic=topic), c)
                    for c in cands
                    if c.url not in used_urls and c.title.strip().lower() not in titles_seen
                ]
                scored.sort(key=lambda pair: pair[0], reverse=True)
                for score, cand in scored:
                    if score < min_score:
                        continue
                    img = _download_photo(client, cand.url)
                    if img is not None:
                        used_urls.add(cand.url)
                        titles_seen.add(cand.title.strip().lower())
                        return img, cand.credit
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
    """Create a sleek, minimal dark cinema backdrop (no cheap badges or circles) as an offline $0 fallback."""
    palettes = {
        "mystery": [
            ((10, 15, 26), (34, 18, 28), (218, 165, 72)),
            ((12, 20, 26), (18, 38, 48), (185, 130, 65)),
            ((18, 12, 24), (44, 20, 34), (225, 180, 90)),
            ((10, 14, 24), (26, 36, 56), (200, 145, 70)),
        ],
        "upbeat": [
            ((16, 22, 48), (64, 32, 86), (255, 196, 78)),
            ((14, 36, 52), (28, 78, 98), (255, 210, 90)),
        ],
        "documentary": [
            ((16, 20, 28), (38, 48, 64), (210, 175, 110)),
            ((22, 18, 16), (54, 44, 36), (220, 185, 120)),
        ],
    }
    group = palettes.get(mood, palettes["mystery"])
    c1, c2, accent = group[(scene.index - 1) % len(group)]

    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    angle = ((scene.index * 53) % 360) * (np.pi / 180.0)
    wx = float(np.cos(angle))
    wy = float(np.sin(angle))
    raw_mix = wx * (x - 0.5) + wy * (y - 0.5) + 0.5
    # Add distinct subtle wave/horizon light band per scene index so scenes never repeat perceptually
    band = 0.22 * np.sin((x * (2.0 + (scene.index % 3)) + y * (1.5 + (scene.index % 4))) * np.pi + scene.index * 1.1)
    mix = np.clip(raw_mix + band, 0.0, 1.0)
    bg = np.zeros((height, width, 3), dtype=np.float32)
    for ch in range(3):
        bg[:, :, ch] = c1[ch] * (1.0 - mix) + c2[ch] * mix

    cx = 0.32 + 0.36 * ((scene.index * 37) % 100) / 100.0
    cy = 0.28 + 0.22 * ((scene.index * 53) % 100) / 100.0
    dist2 = (x - cx) ** 2 + ((y - cy) * 1.35) ** 2
    glow = np.exp(-dist2 * 5.5) * 0.38
    for ch in range(3):
        bg[:, :, ch] += accent[ch] * glow

    rng = np.random.default_rng(scene.index * 1009 + 42)
    grain = rng.normal(0.0, 4.5, size=(height, width, 1)).astype(np.float32)
    bg = np.clip(bg + grain, 0, 255).astype(np.uint8)
    img = Image.fromarray(bg, mode="RGB")

    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([52, 84, width - 52, height - 84], outline=(accent[0], accent[1], accent[2], 42), width=2)
    return _apply_cinematic_grade(img, width=width, height=height, mood=mood)


def _verify_candidate_semantically(
    img: Image.Image,
    cand: _CandidatePhoto,
    scene: Scene,
    *,
    topic: str,
    era: EraContext,
    used_dhashes: list[int],
    used_fingerprints: list[ImageFingerprint] | None = None,
    verify_vision: bool = True,
    min_vision_relevance: int = 62,
    vision_cache: dict[str, Any] | None = None,
    vision_rejected_keys: set[str] | None = None,
    is_promo: bool = False,
    story_text: str = "",
) -> tuple[bool, dict[str, Any]]:
    """Hard semantic gate: commercial license + pHash dedup + era check + optional Gemini Vision inspection."""
    ok_lic, lic_clean = verify_commercial_license(cand.license or cand.credit)
    if not ok_lic:
        log.info("Scene %d rejected candidate '%s': non-commercial/unverified license '%s'", scene.index, cand.title[:50], cand.license)
        return False, {}

    fp = compute_image_fingerprint(img, with_orb=True)
    dhash = fp.dhash
    is_dup, min_dist = is_perceptual_duplicate(dhash, used_dhashes, max_distance=10)
    if is_dup:
        log.info("Scene %d rejected candidate '%s': perceptual duplicate (d=%d)", scene.index, cand.title[:50], min_dist)
        return False, {}
    if used_fingerprints:
        for prev_fp in used_fingerprints:
            sim = compare_fingerprints(fp, prev_fp)
            if sim.is_similar:
                log.info("Scene %d rejected candidate '%s': visual similarity duplicate (%s)", scene.index, cand.title[:50], sim.reason)
                return False, {}

    meta_score, era_ok, flags = score_metadata_relevance(
        scene,
        title=cand.title,
        description=f"{cand.description} {' '.join(cand.tags)}".strip(),
        categories=cand.categories,
        topic=topic,
        era=era,
    )
    if era_ok and story_text:
        from aico.video.subject import domain_conflict
        conflict = domain_conflict(story_text, f"{cand.title} {cand.description} {' '.join(cand.tags)} {cand.categories}")
        if conflict:
            era_ok = False
            flags = list(flags) + [f"off_topic_domain:{conflict}"]
    if era_ok and story_text and era.is_historical and not is_promo:
        from aico.video.subject import archival_subject_reject, subject_candidates as _sc
        _reason = archival_subject_reject(
            story_text,
            f"{cand.title} {' '.join(cand.tags)} {cand.categories} ||desc|| {cand.description}",
            _sc(story_text),
            scene_text=getattr(scene, "narration", "") or "",
        )
        if _reason:
            era_ok = False
            flags = list(flags) + [f"subject_relevance:{_reason}"]
    if era_ok and story_text and not is_promo and not era.is_historical:
        _st = story_text.lower()
        if any(w in _st for w in ("photosynthesis", "chlorophyll", "plants make", "plant uses")):
            _cm = f"{cand.title} {cand.description} {' '.join(cand.tags)} {cand.categories}".lower()
            if not any(k in _cm for k in ("plant", "leaf", "leaves", "photosynth", "chloroph", "tree", "flower", "seedling", "botan", "foliage")):
                era_ok = False
                flags = list(flags) + ["subject_relevance:no_plant_subject"]
    if not era_ok:
        log.info("Scene %d rejected candidate '%s': era/artifact/attribution flags=%s", scene.index, cand.title[:50], flags)
        if vision_rejected_keys is not None:
            skey_rej = normalize_source_key(title=cand.title, url=cand.url)
            if skey_rej:
                vision_rejected_keys.add(skey_rej)
            if cand.url:
                vision_rejected_keys.add(cand.url)
        return False, {}

    vision_verified = False
    final_rel = meta_score
    depicted = cand.title[:120]
    if verify_vision:
        cache_key = f"{scene.index}:{cand.url}"
        verdict = vision_cache.get(cache_key) if vision_cache is not None else None
        if verdict is None:
            time.sleep(0.35)
            verdict = inspect_image_with_gemini_vision(
                img,
                scene_narration=scene.narration,
                visual_prompt=scene.visual_prompt,
                topic=topic,
                era_label=era.label,
                min_relevance=min_vision_relevance,
                is_promo=is_promo,
            )
            if vision_cache is not None and verdict is not None:
                vision_cache[cache_key] = verdict
        if verdict is not None:
            vision_verified = True
            final_rel = verdict.relevance_score
            depicted = verdict.depicted or depicted
            if not verdict.accepted:
                log.info(
                    "Scene %d Vision REJECTED '%s' (rel=%d, era=%s, clean=%d): %s",
                    scene.index,
                    cand.title[:50],
                    verdict.relevance_score,
                    verdict.era_match,
                    verdict.visual_cleanliness,
                    verdict.reject_reason,
                )
                if vision_rejected_keys is not None and (verdict.relevance_score <= 45 or not verdict.era_match):
                    skey_rej = normalize_source_key(title=cand.title, url=cand.url)
                    if skey_rej:
                        vision_rejected_keys.add(skey_rej)
                    if cand.url:
                        vision_rejected_keys.add(cand.url)
                return False, {}
        elif cand.source in ("wikipedia", "commons_category", "loc_pd") and meta_score >= 48:
            # Curated archival image from the exact subject's Wikipedia article / Commons category
            final_rel = min(84, max(72, meta_score + 18))
        elif (
            not era.is_historical
            and meta_score >= 42
            and any(w in (story_text or "").lower() for w in ("photosynthesis", "chlorophyll", "plants"))
            and any(k in f"{cand.title} {cand.categories}".lower() for k in ("plant", "leaf", "leaves", "blätter", "blatter", "photosynth", "chloroph", "foliage", "seedling"))
        ):
            final_rel = max(80, meta_score)
        elif is_promo and meta_score >= 50 and any(
            k in f"{cand.title} {cand.description}".lower() for k in ("coffee", "espresso", "latte", "cappuccino", "cold brew", "cafe")
        ):
            # Product promo: licensed product-category photo whose title names the product category.
            final_rel = max(80, meta_score)
        elif meta_score < 84:
            # Vision was unavailable (e.g. 429 quota/offline) — strictly refuse unverified loose metadata matches!
            log.info("Scene %d rejected unverified candidate '%s' (meta_score=%d < 84)", scene.index, cand.title[:50], meta_score)
            return False, {}

    # Post-vision subject attribution check (catches e.g. Arthur Conan Doyle portrait even if Vision scored it >= 62)
    attr_ok, attr_flags = check_subject_attribution(
        scene,
        topic=topic,
        title=cand.title,
        description=f"{cand.description} {' '.join(cand.tags)}",
        categories=cand.categories,
        depicted=depicted,
    )
    if not attr_ok:
        log.info("Scene %d rejected candidate '%s': subject attribution mismatch %s", scene.index, cand.title[:50], attr_flags)
        if vision_rejected_keys is not None:
            skey_rej = normalize_source_key(title=cand.title, url=cand.url)
            if skey_rej:
                vision_rejected_keys.add(skey_rej)
            if cand.url:
                vision_rejected_keys.add(cand.url)
        return False, {}

    skey = normalize_source_key(title=cand.title, url=cand.url)
    ser_key = normalize_series_key(title=cand.title, url=cand.url)
    used_dhashes.append(dhash)
    if used_fingerprints is not None:
        used_fingerprints.append(fp)
    return True, {
        "source": cand.source,
        "source_title": cand.title,
        "source_key": skey,
        "series_key": ser_key,
        "license": lic_clean,
        "commercial_safe": True,
        "url": cand.url,
        "author": cand.author,
        "relevance_score": final_rel,
        "era_match": True,
        "vision_verified": vision_verified,
        "depicted": depicted,
        "dhash": f"{dhash:016x}",
        "is_recrop": False,
        "is_fallback": False,
    }


def acquire_scene_visuals(
    scenes: list[Scene],
    out_dir: Path,
    *,
    source: str = "auto",
    mood: str = "mystery",
    width: int = 1080,
    height: int = 1920,
    topic: str = "",
    wiki_topic: str = "",
    verify_vision: bool = True,
    max_card_ratio: float | None = None,
    stored_brand: dict | None = None,
    genre: str = "",
    client_media: list | None = None,
) -> list[str]:
    """Fetch or generate visuals for each scene with hard semantic, era, pHash, source-key, and commercial license gates."""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        from aico.video import finance_graphics as _fg0
        from aico.video import brand_graphics as _bg0
        for _lg in ("FINANCE_LAYOUT_LOG", "FINANCE_BOX_LOG", "FINANCE_ELEMENT_LOG"):
            getattr(_fg0, _lg).clear()
        for _lg in ("BRAND_LAYOUT_LOG", "BRAND_BOX_LOG"):
            getattr(_bg0, _lg).clear()
    except Exception:
        pass
    credits: list[str] = []
    used_urls: set[str] = set()
    used_titles: set[str] = set()
    used_source_keys: set[str] = set()
    used_series_keys: set[str] = set()
    used_dhashes: list[int] = []
    used_fingerprints: list[ImageFingerprint] = []
    used_editorial_headlines: set[str] = set()
    editorial_card_seq = 0
    vision_cache: dict[str, Any] = {}
    vision_rejected_keys: set[str] = set()
    state: dict[str, Any] = {"pollinations_blocked": False}

    full_story_text = f"{topic} {wiki_topic} " + " ".join(s.narration for s in scenes)
    era = detect_story_era(full_story_text)
    genre = (genre or "").strip().lower()
    if genre in ("historical_doc", "crime_mystery") and not era.is_historical:
        from aico.video.semantic import EraContext
        era = EraContext(is_historical=True, year=era.year, label=f"archival ({genre})", forbidden_terms=())
    from aico.video.subject import subject_candidates, domain_conflict, extract_subject_entities
    subject_list = subject_candidates(full_story_text)
    subject_entities = extract_subject_entities(full_story_text, limit=8)
    promo_mode = source == "brand" or (source == "auto" and is_promo_or_brand_topic(topic, scenes))
    if genre == "product_promo":
        promo_mode = True
    if stored_brand and source in ("auto", "brand"):
        promo_mode = True
    log.info("Detected story era: %s | promo_brand_mode=%s", era.label, promo_mode)

    # Build separated pools upfront: curated Wikipedia + Commons Category archival photos vs Openverse
    wiki_pool: list[_CandidatePhoto] = []
    openverse_pool: list[_CandidatePhoto] = []
    archival_pool: list[_CandidatePhoto] = []
    if not promo_mode and source in ("auto", "wikimedia") and (topic or wiki_topic):
        search_topic = topic
        if not (wiki_topic or "").strip() and len((topic or "").split()) > 12 and subject_list:
            search_topic = subject_list[0]
        wiki_cands = _fetch_wikipedia_topic_media(search_topic, wiki_topic=wiki_topic)
        if not wiki_cands and not (wiki_topic or "").strip():
            for alt in subject_list[1:4]:
                wiki_cands = _fetch_wikipedia_topic_media(alt)
                if wiki_cands:
                    search_topic = alt
                    break
        if subject_list and genre in ("historical_doc", "crime_mystery", ""):
            for extra_q in (subject_list[0], f"{subject_list[0]} escape", f"{subject_list[0]} prison"):
                try:
                    extra = _fetch_wikipedia_topic_media(extra_q)
                except Exception:
                    extra = []
                have = {c.title for c in wiki_cands}
                wiki_cands = list(wiki_cands) + [c for c in extra if c.title not in have]
        if wiki_cands:
            log.info("Loaded %d archival photos from Wikipedia for '%s'", len(wiki_cands), wiki_topic or search_topic)
            wiki_pool.extend(wiki_cands)
        cat_cands = _fetch_commons_category_media(search_topic, wiki_topic=wiki_topic)
        if cat_cands:
            existing_keys = {normalize_source_key(title=c.title, url=c.url) for c in wiki_pool}
            added_cat = [c for c in cat_cands if normalize_source_key(title=c.title, url=c.url) not in existing_keys]
            if added_cat:
                log.info("Loaded %d additional archival files from Commons Category for '%s'", len(added_cat), wiki_topic or topic)
                wiki_pool.extend(added_cat)
        if genre == "crime_mystery" or "alcatraz" in full_story_text.lower():
            cell_cands = _fetch_commons_categories_list(
                ["Category:Interior of Alcatraz Federal Penitentiary", "Category:Prison cells in Alcatraz", "Category:Alcatraz Federal Penitentiary"],
                per_cat_limit=80,
            )
            if cell_cands:
                have = {c.title for c in wiki_pool}
                wiki_pool.extend(c for c in cell_cands if c.title not in have)
                log.info("Loaded %d Alcatraz interior/cell candidates", len(cell_cands))
        if genre == "educational" and any(w in full_story_text.lower() for w in ("photosynthesis", "chlorophyll", "plants")):
            plant_cands = _fetch_commons_categories_list(
                ["Category:Leaves", "Category:Green leaves", "Category:Photosynthesis", "Category:Chlorophyll"],
                per_cat_limit=12,
            )
            if plant_cands:
                log.info("Loaded %d plant/leaf photos from Commons categories", len(plant_cands))
                wiki_pool.extend(plant_cands)
        if era.is_historical:
            ctx_cats, loc_qs = _contextual_archival_sources(full_story_text, era)
            if ctx_cats:
                ctx_cands = _fetch_commons_categories_list(ctx_cats, per_cat_limit=30)
                if ctx_cands:
                    log.info("Loaded %d contextual archival images from %d Commons categories", len(ctx_cands), len(ctx_cats))
                    archival_pool.extend(ctx_cands)
            if loc_qs:
                loc_cands = _fetch_loc_public_domain_media(loc_qs, per_query=6)
                if loc_cands:
                    log.info("Loaded %d public-domain archival images from Library of Congress", len(loc_cands))
                    archival_pool.extend(loc_cands)

    if source in ("auto", "openverse", "brand"):
        ov_cands = _fetch_openverse_pool(scenes, max_requests=4)
        if ov_cands:
            log.info("Loaded %d CC photos from Openverse pool", len(ov_cands))
            openverse_pool.extend(ov_cands)

    clean_topic = _clean_wiki_search_query(wiki_topic or topic)
    brand_profile = extract_brand_profile(topic, scenes) if promo_mode else None
    if stored_brand:
        from dataclasses import replace as _dc_replace

        def _hex(v, fallback):
            try:
                v = str(v).lstrip("#")
                return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
            except Exception:
                return fallback

        if brand_profile is None:
            brand_profile = extract_brand_profile(topic or "brand", scenes)
        base = brand_profile
        bg = _hex(stored_brand.get("bg_color"), base.bg_dark)
        brand_profile = _dc_replace(
            base,
            bg_dark=bg,
            bg_mid=_hex(stored_brand.get("primary_color"), base.bg_mid),
            accent=_hex(stored_brand.get("accent_color"), base.accent),
            cream=_hex(stored_brand.get("text_color"), base.cream),
            tagline=(stored_brand.get("tagline") or base.tagline).upper(),
            logo_path=str(stored_brand.get("logo_path") or ""),
            cta_text=str(stored_brand.get("cta_text") or ""),
        )
        if stored_brand.get("brand_name"):
            _bn = str(stored_brand["brand_name"]).upper()[:28]
            _skip = {"MEET", "THE", "TRY", "ORDER", "SHOP"}
            _words = [w for w in _bn.split() if w not in _skip] or _bn.split()
            brand_profile = _dc_replace(brand_profile, brand_name=_bn, short_mark=(_words[0] if _words else _bn)[:12])
        log.info("Applied stored client brand profile (client_id=%s)", stored_brand.get("client_id"))

    def _is_already_used(cand: _CandidatePhoto) -> bool:
        skey = normalize_source_key(title=cand.title, url=cand.url)
        ser_key = normalize_series_key(title=cand.title, url=cand.url)
        if cand.url in used_urls or cand.title.strip().lower() in used_titles:
            return True
        if skey and (skey in used_source_keys or skey in vision_rejected_keys):
            return True
        if ser_key and ser_key in used_series_keys:
            return True
        if cand.url and cand.url in vision_rejected_keys:
            return True
        return False

    def _mark_used(cand: _CandidatePhoto) -> None:
        used_urls.add(cand.url)
        used_titles.add(cand.title.strip().lower())
        skey = normalize_source_key(title=cand.title, url=cand.url)
        ser_key = normalize_series_key(title=cand.title, url=cand.url)
        if skey:
            used_source_keys.add(skey)
        if ser_key:
            used_series_keys.add(ser_key)

    ocr_reject_log: list[str] = []

    def _ocr_brand_reject(img: Image.Image, cand: _CandidatePhoto) -> str:
        """Selection-time OCR: reject stock/archival photos showing third-party brand or label text."""
        try:
            from aico.video.pixel_qc import audit_brand_text
        except Exception:
            return ""
        import tempfile
        allowed = full_story_text
        if brand_profile is not None:
            allowed += " " + str(getattr(brand_profile, "brand_name", "")) + " " + str(getattr(brand_profile, "tagline", ""))
        if stored_brand:
            allowed += " " + str(stored_brand.get("brand_name") or "")
        try:
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                img.convert("RGB").save(tf.name, quality=90)
                res = audit_brand_text(Path(tf.name), allowed)
        except Exception as exc:
            log.debug("OCR brand gate skipped: %s", exc)
            return ""
        if res["passed"]:
            return ""
        words = ", ".join(f["word"] for f in res["flagged"])
        ocr_reject_log.append(f"{cand.title}: {words}")
        return words

    def _pick_from_pool(
        pool: list[_CandidatePhoto],
        scene: Scene,
        min_threshold: float,
        client: httpx.Client,
        top_k: int = 4,
        require_scene_match: bool = False,
    ) -> tuple[Image.Image | None, str, dict[str, Any]]:
        scene_toks = _tokenize(f"{scene.narration} {scene.visual_prompt} {' '.join(scene.keywords)}")
        scored = []
        for c in pool:
            if _is_already_used(c):
                continue
            ok_era, _ = check_era_and_artifacts(era, f"{c.title} {c.description} {' '.join(c.tags)}")
            if not ok_era:
                continue
            if require_scene_match:
                cand_toks = _tokenize(f"{c.title} {c.description} {' '.join(c.tags)}")
                if not (scene_toks & cand_toks):
                    continue
            scored.append((_score_candidate(c, scene, topic=topic), c))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for score_val, cand in scored[:top_k]:
            if score_val < min_threshold:
                break
            downloaded = _download_photo(client, cand.url)
            if downloaded is None:
                continue
            ok, audit = _verify_candidate_semantically(
                downloaded,
                cand,
                scene,
                topic=topic or wiki_topic,
                era=era,
                used_dhashes=used_dhashes,
                used_fingerprints=used_fingerprints,
                verify_vision=verify_vision,
                vision_cache=vision_cache,
                vision_rejected_keys=vision_rejected_keys,
                is_promo=promo_mode,
                story_text=full_story_text,
            )
            if ok and promo_mode and brand_profile is not None and getattr(brand_profile, "category", "") == "coffee":
                _meta = f"{cand.title} {cand.description} {' '.join(cand.tags)} {getattr(cand, 'categories', '')}".lower()
                if not any(k in _meta for k in ("coffee", "espresso", "latte", "cappuccino", "brew", "cafe", "café", "barista")):
                    log.info("Product subject gate rejected %s: no coffee subject", cand.title)
                    ok = False
            if ok and promo_mode:
                ocr_bad = _ocr_brand_reject(downloaded, cand)
                if ocr_bad:
                    log.info("OCR brand gate rejected %s: %s", cand.title, ocr_bad)
                    vision_rejected_keys.add(normalize_source_key(title=cand.title, url=cand.url))
                    ok = False
            if ok:
                _mark_used(cand)
                return downloaded, f"Scene {scene.index}: {cand.credit}", audit
        return None, "", {}

    def _search_and_verify_wikimedia(
        client: httpx.Client,
        scene: Scene,
        queries: list[str],
        min_score: float = 2.5,
    ) -> tuple[Image.Image | None, str, dict[str, Any]]:
        for qi, q in enumerate(queries[: (3 if promo_mode else 4)]):
            if qi > 0:
                time.sleep(0.5)
            cands = _search_wikimedia_candidates(client, q, limit=14)
            scored = []
            for c in cands:
                if _is_already_used(c):
                    continue
                ok_era, _ = check_era_and_artifacts(era, f"{c.title} {c.description} {c.categories}")
                if not ok_era:
                    continue
                scored.append((_score_candidate(c, scene, topic=topic), c))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            for sc, cand in scored[:3]:
                if sc < min_score:
                    break
                downloaded = _download_photo(client, cand.url)
                if downloaded is None:
                    continue
                ok, audit = _verify_candidate_semantically(
                    downloaded,
                    cand,
                    scene,
                    topic=topic or wiki_topic,
                    era=era,
                    used_dhashes=used_dhashes,
                    used_fingerprints=used_fingerprints,
                    verify_vision=verify_vision,
                    vision_cache=vision_cache,
                    vision_rejected_keys=vision_rejected_keys,
                    is_promo=promo_mode,
                    story_text=full_story_text,
                )
                if ok and promo_mode and brand_profile is not None and getattr(brand_profile, "category", "") == "coffee":
                    _meta = f"{cand.title} {cand.description} {' '.join(cand.tags)} {getattr(cand, 'categories', '')}".lower()
                    if not any(k in _meta for k in ("coffee", "espresso", "latte", "cappuccino", "brew", "cafe", "café", "barista")):
                        log.info("Product subject gate rejected %s: no coffee subject", cand.title)
                        ok = False
                if ok and promo_mode:
                    ocr_bad = _ocr_brand_reject(downloaded, cand)
                    if ocr_bad:
                        log.info("OCR brand gate rejected %s: %s", cand.title, ocr_bad)
                        vision_rejected_keys.add(normalize_source_key(title=cand.title, url=cand.url))
                        ok = False
                if ok:
                    _mark_used(cand)
                    return downloaded, f"Scene {scene.index}: {cand.credit}", audit
        return None, "", {}

    def _promo_photo_queries(scene: Scene) -> list[str]:
        low = f"{scene.narration} {' '.join(scene.keywords)}".lower()
        qs: list[str] = []
        if brand_profile and brand_profile.category == "coffee":
            if any(w in low for w in ("bean", "roast", "small-batch", "origin", "blend")):
                qs.append("roasted coffee beans")
            if any(w in low for w in ("cold brew", "ice", "glass", "pour", "concentrate", "milk", "texture", "sip")):
                qs.append("iced coffee glass")
                qs.append("cold brew coffee")
                qs.append("espresso coffee pour")
            if any(w in low for w in ("focus", "work", "desk", "laptop", "morning", "productivity")):
                qs.append("coffee cup desk")
                qs.append("latte art coffee")
            if not qs:
                qs.extend(["roasted coffee beans", "iced coffee glass", "latte art coffee"])
        return qs + _build_scene_queries(scene)

    def _should_use_brand_graphic_first(idx: int, scene: Scene) -> bool:
        if idx == 0 or idx == len(scenes) - 1:
            return True
        low = scene.narration.lower()
        if any(w in low for w in ("30 second", "seconds", "fast", "quick", "instant", "zero ", "crash", "order today", "try ", "shop now")):
            return True
        # Alternate cleanly: odd middle scenes try real B-roll photos, even scenes use designed brand motion-graphics
        return idx % 2 == 0

    client_stills: list[tuple[Image.Image, str, str]] = []
    if client_media and genre == "product_promo":
        try:
            from aico.video.footage import ingest_project_media
            shots, _rej = ingest_project_media(list(client_media), out_dir / "client_ingest")
            for sh in shots:
                try:
                    cim = Image.open(sh.keyframe_path).convert("RGB")
                except Exception:
                    continue
                client_stills.append((cim, sh.media_path.name, str(getattr(sh, "media_type", "video"))))
            log.info("Client media for product_promo: %d usable stills/keyframes", len(client_stills))
        except Exception as exc:
            log.warning("client media ingest failed: %s", exc)
    client_still_idx = 0

    prev_source_key = ""
    prev_brand_illus = ""
    used_brand_headlines: set[str] = set()
    used_brand_illus_counts: dict[str, int] = {}
    used_brand_pills: set[str] = set()
    _card_ratio = 0.25 if max_card_ratio is None else max(0.0, min(1.0, float(max_card_ratio)))
    max_editorial_cards = max(2, int(len(scenes) * _card_ratio)) if _card_ratio < 1.0 else len(scenes)

    with httpx.Client(timeout=18.0, follow_redirects=True) as client:
        for idx, scene in enumerate(scenes):
            dest = out_dir / f"scene_{scene.index:02d}.jpg"
            img: Image.Image | None = None
            final_img: Image.Image | None = None
            credit = ""
            audit: dict[str, Any] = {}

            seed = int(hashlib.sha256(f"{scene.index}:{scene.visual_prompt}".encode()).hexdigest()[:8], 16)

            # Commercial Brand / Motion-Graphics Mode (promos, ads, product launches)
            if promo_mode and brand_profile is not None:
                use_graphic = source == "brand" or _should_use_brand_graphic_first(idx, scene)
                if genre == "product_promo" and source != "brand":
                    # Product promos: licensed product-category photos first; designed card only for the closing CTA.
                    use_graphic = idx == len(scenes) - 1
                if not use_graphic and client_still_idx < len(client_stills):
                    cim, cname, ctype = client_stills[client_still_idx]
                    client_still_idx += 1
                    img = cim
                    final_img = _apply_cinematic_grade(img, width=width, height=height, mood=mood)
                    credit = f"Scene {scene.index}: Client-supplied {ctype} '{cname}' (client-supplied)"
                    audit = {
                        "source": f"client_footage_{ctype}",
                        "source_title": cname,
                        "source_key": f"client_{cname}_{client_still_idx}",
                        "license": "client-supplied",
                        "commercial_safe": True,
                        "ownership": "client-supplied",
                        "url": "",
                        "author": "client",
                        "relevance_score": 95,
                    }
                if not use_graphic and final_img is None:
                    # Try verified commercial-safe B-roll photo (Openverse -> Wikimedia)
                    if openverse_pool:
                        img, credit, audit = _pick_from_pool(openverse_pool, scene, 2.5, client, top_k=3)
                    if img is None:
                        img, credit, audit = _search_and_verify_wikimedia(
                            client,
                            scene,
                            _promo_photo_queries(scene),
                            min_score=1.0,
                        )
                    if img is None and genre == "product_promo":
                        img, credit, audit = _search_and_verify_wikimedia(
                            client, scene, ["cold brew coffee", "iced coffee glass", "roasted coffee beans", "coffee cup"], min_score=0.5,
                        )
                    if img is not None:
                        final_img = _apply_cinematic_grade(img, width=width, height=height, mood=mood)

                if final_img is None:
                    # Designed commercial motion-graphics scene matched to narration (NEVER blurry fallback!)
                    final_img, bmeta = render_brand_scene(
                        scene,
                        brand_profile,
                        width=width,
                        height=height,
                        is_first=(idx == 0),
                        is_last=(idx == len(scenes) - 1),
                        prev_illus=prev_brand_illus,
                        used_headlines=used_brand_headlines,
                        used_illus_counts=used_brand_illus_counts,
                        used_pills=used_brand_pills,
                    )
                    prev_brand_illus = str(bmeta.get("illustration_type", ""))
                    fp_br = compute_image_fingerprint(final_img, with_orb=False)
                    dhash = fp_br.dhash
                    used_dhashes.append(dhash)
                    used_fingerprints.append(fp_br)
                    rel = score_brand_scene_relevance(scene, bmeta, topic=topic)
                    credit = (
                        f"Scene {scene.index}: Zyber Brand Motion-Graphics "
                        f"({bmeta['illustration_type']}: '{bmeta['rendered_headline']}') (CC0)"
                    )
                    audit = {
                        "source": "brand_graphics",
                        "source_title": f"brand_{bmeta['illustration_type']}_{scene.index}",
                        "source_key": f"brand_{scene.index}_{bmeta['illustration_type']}",
                        "license": "CC0",
                        "commercial_safe": True,
                        "url": "",
                        "author": "Zyber Brand Studio",
                        "relevance_score": rel,
                        "era_match": True,
                        "vision_verified": False,
                        "depicted": f"Brand graphic ({bmeta['illustration_type']}): {bmeta['rendered_headline']}",
                        "brand_meta": bmeta,
                        "dhash": f"{dhash:016x}",
                        "is_recrop": False,
                        "is_fallback": False,
                    }

                final_img.save(dest, format="JPEG", quality=92)
                scene.image_path = dest
                scene.source_credit = credit
                scene.visual_audit = audit
                prev_source_key = str(audit.get("source_key", ""))
                if credit:
                    credits.append(credit)
                continue

            # Explicit pollinations mode tries Pollinations first (watermark-cropped)
            if source == "pollinations":
                img = _fetch_pollinations(scene.visual_prompt, seed=seed, state=state)
                if img is not None:
                    dhash = compute_dhash(img)
                    used_dhashes.append(dhash)
                    credit = f"Scene {scene.index}: Pollinations AI (CC0, watermark-cropped)"
                    audit = {
                        "source": "pollinations",
                        "source_key": f"pollinations_{scene.index}",
                        "license": "CC0",
                        "commercial_safe": True,
                        "url": "",
                        "author": "Pollinations AI",
                        "relevance_score": 78,
                        "era_match": True,
                        "vision_verified": False,
                        "depicted": scene.visual_prompt[:120],
                        "dhash": f"{dhash:016x}",
                        "is_recrop": False,
                        "is_fallback": False,
                    }

            # Tier 1: Strong match from exact-topic Wikipedia & Commons Category archival photos
            if img is None and source in ("auto", "wikimedia") and wiki_pool:
                img, credit, audit = _pick_from_pool(wiki_pool, scene, 5.0, client, require_scene_match=True)

            # Tier 2: Targeted paced Wikimedia Commons search for this specific scene
            if img is None and source in ("auto", "wikimedia"):
                if idx > 0:
                    time.sleep(0.5)
                scene_qs = _build_scene_queries(scene) or [" ".join(scene.keywords[:2]) or clean_topic]
                if genre == "crime_mystery" and "alcatraz" in full_story_text.lower():
                    scene_qs = ["Alcatraz penitentiary", "Alcatraz Island prison", "Alcatraz cellhouse"] + scene_qs
                    if any(w in scene.narration.lower() for w in ("bed", "beds", "cell", "cells", "dummy")):
                        scene_qs = ["Alcatraz prison cell interior", "Alcatraz cellhouse interior", "prison cell bunk", "Alcatraz cell block"] + scene_qs
                if genre == "educational" and any(w in full_story_text.lower() for w in ("photosynthesis", "chlorophyll", "plants")):
                    _nl = scene.narration.lower()
                    _pq = []
                    if "chlorophyll" in _nl or "green" in _nl:
                        _pq += ["green leaves close up", "leaf chlorophyll"]
                    if "oxygen" in _nl:
                        _pq += ["green leaves sunlight", "plant leaves"]
                    if "sunlight" in _nl or "glucose" in _nl or "photosynthesis" in _nl:
                        _pq += ["photosynthesis plant leaves", "sunlight through leaves"]
                    scene_qs = (_pq or ["green plant leaves"]) + ["green leaves", "plant leaf"] + scene_qs
                if era.is_historical:
                    # Anchor historical searches to period art/paintings/engravings rather than modern photos
                    scene_qs = [f"{q} painting" if "painting" not in q.lower() and "engraving" not in q.lower() else q for q in scene_qs[:1]] + scene_qs
                img, credit, audit = _search_and_verify_wikimedia(client, scene, scene_qs, min_score=2.5)

            # Tier 3: High-precision match from Openverse pool (skip for historical stories unless strong match)
            if img is None and source in ("auto", "openverse") and openverse_pool:
                ov_thresh = 4.5 if (source == "auto" and era.is_historical) else (3.5 if source == "auto" else 2.0)
                img, credit, audit = _pick_from_pool(openverse_pool, scene, ov_thresh, client)

            # Tier 4: Remaining archival photos from the exact Wikipedia article / Commons Category
            if img is None and source in ("auto", "wikimedia") and wiki_pool:
                img, credit, audit = _pick_from_pool(wiki_pool, scene, 3.0, client, top_k=5)

            # Tier 4b: Curated era-contextual archival pool (Commons categories + Library of Congress PD)
            if img is None and source in ("auto", "wikimedia") and era.is_historical and archival_pool:
                img, credit, audit = _pick_from_pool(archival_pool, scene, 1.8, client, top_k=5)

            # Tier 5: Topic-anchored Wikimedia Commons retry (preferring period paintings/engravings for historical topics)
            if img is None and source in ("auto", "wikimedia") and clean_topic:
                time.sleep(0.5)
                first_kw = next((kw for kw in scene.keywords if kw.strip()), "")
                if era.is_historical:
                    anchored = [f"{clean_topic} painting", f"19th century {first_kw or 'sailing ship'} painting"]
                else:
                    anchored = [f"{clean_topic} {first_kw}".strip(), clean_topic]
                img, credit, audit = _search_and_verify_wikimedia(client, scene, anchored, min_score=1.5)

            # Tier 6: Era-appropriate contextual Wikimedia search (period maps, logbooks, maritime/historical art)
            # so every scene gets a genuinely distinct, non-misleading visual instead of repeating/re-cropping earlier images.
            if img is None and source in ("auto", "wikimedia") and era.is_historical:
                low_narr = scene.narration.lower()
                ctx_queries: list[str] = []
                if any(w in low_narr for w in ("atlantic", "azores", "gibraltar", "route", "voyage", "ocean", "sea", "miles")):
                    ctx_queries.extend(["19th century atlantic ocean map", "historic nautical chart"])
                if any(w in low_narr for w in ("log", "logbook", "entry", "letter", "record", "note", "diary")):
                    ctx_queries.extend(["historic ship logbook", "19th century handwritten manuscript"])
                if any(w in low_narr for w in ("lifeboat", "boat", "abandoned", "missing", "escaped", "deck")):
                    ctx_queries.extend(["19th century wooden lifeboat painting", "sailing ship deck painting"])
                if any(w in low_narr for w in ("barrel", "cargo", "alcohol", "hold", "provisions", "supplies")):
                    ctx_queries.extend(["wooden barrels ship cargo", "historic wooden barrels"])
                if any(w in low_narr for w in ("storm", "wave", "wind", "rough", "gale", "weather")):
                    ctx_queries.extend(["19th century stormy sea painting", "tall ship storm painting"])
                if any(w in low_narr for w in ("harbor", "port", "new york", "genoa", "sailed", "depart")):
                    ctx_queries.extend(["19th century harbor painting", "historic seaport engraving"])
                if not ctx_queries:
                    ctx_queries = ["19th century maritime painting", "historic compass nautical chart"]
                time.sleep(0.5)
                img, credit, audit = _search_and_verify_wikimedia(client, scene, ctx_queries[:2], min_score=1.2)

            # Tier 6b: Curated era-contextual archival pool (Commons categories + Library of Congress PD)
            if img is None and source in ("auto", "wikimedia") and archival_pool:
                img, credit, audit = _pick_from_pool(archival_pool, scene, 1.5, client, top_k=6)

            # Tier 7: If documentary editorial card cap (~25% of scenes) is reached, relax archival pool threshold
            # so documentaries remain visual-first (>=75% authentic archival visuals) rather than a slideshow
            if img is None and source in ("auto", "wikimedia") and editorial_card_seq >= max_editorial_cards:
                if archival_pool:
                    img, credit, audit = _pick_from_pool(archival_pool, scene, 0.2, client, top_k=8)
                if img is None and wiki_pool:
                    img, credit, audit = _pick_from_pool(wiki_pool, scene, 0.5, client, top_k=6)

            if img is not None:
                final_img = _apply_cinematic_grade(img, width=width, height=height, mood=mood)
            elif source != "procedural":
                # Honest archival editorial/date/fact card — NEVER repeat or re-crop an earlier photo!
                final_img, emeta = render_archival_editorial_card(
                    scene,
                    topic=topic or wiki_topic,
                    era_label=era.label,
                    width=width,
                    height=height,
                    used_headlines=used_editorial_headlines,
                    card_seq=editorial_card_seq,
                )
                editorial_card_seq += 1
                fp_ed = compute_image_fingerprint(final_img, with_orb=False)
                dhash = fp_ed.dhash
                used_dhashes.append(dhash)
                used_fingerprints.append(fp_ed)
                rel_ed = 80 if emeta.get("eyebrow") not in ("ARCHIVAL RECORD",) else 76
                credit = f"Scene {scene.index}: Zyber Archival Editorial Card ({emeta['theme']}: '{emeta['rendered_headline']}') (CC0)"
                audit = {
                    "source": "archival_editorial",
                    "source_title": f"editorial_{emeta['theme']}_{scene.index}",
                    "source_key": f"editorial_{scene.index}_{emeta['theme']}",
                    "series_key": f"editorial_{scene.index}_{emeta['theme']}",
                    "license": "CC0",
                    "commercial_safe": True,
                    "url": "",
                    "author": "Zyber Editorial Studio",
                    "relevance_score": rel_ed,
                    "era_match": True,
                    "vision_verified": False,
                    "depicted": f"Archival editorial card ({emeta['eyebrow']}): {emeta['rendered_headline']}",
                    "editorial_meta": emeta,
                    "dhash": f"{dhash:016x}",
                    "is_recrop": False,
                    "is_fallback": False,
                }

            if final_img is None and (genre == "business_finance" or source == "procedural" and genre == "business_finance"):
                from aico.video.finance_graphics import render_finance_scene
                from aico.video.finance_graphics import derive_growth_series, render_finance_chart_scene
                _series = derive_growth_series(full_story_text)
                if _series:
                    _chart = ["line", "progress", "hbar", "bar", "stacked", "hero"][idx % 6]
                    _hy = 1 if idx == 2 else (2 if idx in (3, 4) else None)
                    final_img, fmeta = render_finance_chart_scene(
                        scene, _series, width=width, height=height, chart=_chart, highlight_year=_hy
                    )
                else:
                    final_img, fmeta = render_finance_scene(scene, width=width, height=height, topic=topic)
                dhash = compute_dhash(final_img)
                used_dhashes.append(dhash)
                credit = f"Scene {scene.index}: Zyber finance graphic ({fmeta['illustration_type']}; figures from script: {', '.join(fmeta['figures']) or 'none'}) (CC0)"
                audit = {
                    "source": "finance_graphics",
                    "source_title": fmeta["illustration_type"],
                    "source_key": f"finance_{scene.index}",
                    "series_key": f"finance_series_{scene.index}",
                    "license": "CC0",
                    "commercial_safe": True,
                    "url": "",
                    "author": "Zyber Studio",
                    "relevance_score": 88,
                    "era_match": True,
                    "vision_verified": False,
                    "depicted": fmeta["rendered_headline"],
                    "editorial_meta": {"rendered_headline": fmeta["rendered_headline"], "theme": "finance"},
                    "finance_meta": fmeta,
                    "dhash": f"{dhash:016x}",
                    "is_recrop": False,
                    "is_fallback": False,
                }
                final_img.save(dest, format="JPEG", quality=92)
                scene.image_path = dest
                scene.source_credit = credit
                scene.visual_audit = audit
                credits.append(credit)
                continue

            if final_img is None:
                final_img = generate_procedural_scene(scene, width=width, height=height, mood=mood)
                dhash = compute_dhash(final_img)
                used_dhashes.append(dhash)
                explicit_proc = source == "procedural"
                credit = f"Scene {scene.index}: Zyber procedural {'cinema' if explicit_proc else 'atmospheric'} visual (CC0)"
                audit = {
                    "source": "procedural" if explicit_proc else "procedural_fallback",
                    "source_key": f"procedural_{scene.index}",
                    "license": "CC0",
                    "commercial_safe": True,
                    "url": "",
                    "author": "Zyber Studio",
                    "relevance_score": 80 if explicit_proc else 58,
                    "era_match": True,
                    "vision_verified": False,
                    "depicted": f"Atmospheric {mood} {'cinema' if explicit_proc else 'fallback'} backdrop",
                    "dhash": f"{dhash:016x}",
                    "is_recrop": False,
                    "is_fallback": not explicit_proc,
                }

            final_img.save(dest, format="JPEG", quality=92)
            scene.image_path = dest
            scene.source_credit = credit
            scene.visual_audit = audit
            prev_source_key = str(audit.get("source_key", ""))
            if credit:
                credits.append(credit)

    if source == "procedural" and genre != "business_finance":
        write_credits_manifest(scenes, out_dir, title=topic or wiki_topic)
        return credits
    # Final similarity dedupe across the whole video: replace a later repeated frame with a distinct card.
    try:
        seen_fps: list[tuple[int, Any]] = []
        for si, sc in enumerate(scenes):
            if not sc.image_path or not Path(sc.image_path).is_file():
                continue
            fp_i = compute_image_fingerprint(Image.open(sc.image_path).convert("RGB"), with_orb=False)
            dup_of = None
            for pj, fp_j in seen_fps:
                if compare_fingerprints(fp_i, fp_j).is_similar:
                    dup_of = pj
                    break
            if dup_of is None or str((sc.visual_audit or {}).get("source")) == "finance_graphics":
                seen_fps.append((sc.index, fp_i))
                continue
            log.info("Scene %d repeats scene %d visually; replacing with a distinct card", sc.index, dup_of)
            if genre == "business_finance":
                from aico.video.finance_graphics import render_finance_scene
                new_img, fmeta = render_finance_scene(sc, width=width, height=height, topic=topic)
                new_src = "finance_graphics"
                new_hl = fmeta["rendered_headline"]
            else:
                new_img, emeta = render_archival_editorial_card(
                    sc, topic=topic or wiki_topic, era_label=era.label, width=width, height=height,
                    used_headlines=used_editorial_headlines, card_seq=editorial_card_seq,
                )
                editorial_card_seq += 1
                new_src = "archival_editorial"
                new_hl = emeta["rendered_headline"]
            new_img.save(sc.image_path, format="JPEG", quality=92)
            sc.visual_audit = dict(sc.visual_audit or {})
            sc.visual_audit.update({"source": new_src, "depicted": f"replacement card: {new_hl}", "replaced_duplicate_of": dup_of, "relevance_score": 74})
            sc.source_credit = f"Scene {sc.index}: distinct replacement card '{new_hl}' (replaced repeat of scene {dup_of}) (CC0)"
            seen_fps.append((sc.index, compute_image_fingerprint(new_img, with_orb=False)))
        credits = [s.source_credit for s in scenes if s.source_credit]
    except Exception as exc:
        log.warning("similarity dedupe pass skipped: %s", exc)

    write_credits_manifest(scenes, out_dir, title=topic or wiki_topic)
    try:
        import json as _json
        from aico.video import finance_graphics as _fg
        from aico.video import brand_graphics as _bg
        _bp_end = locals().get("brand_profile")
        layout = {
            "finance_texts": list(getattr(_fg, "FINANCE_LAYOUT_LOG", [])),
            "finance_boxes": list(getattr(_fg, "FINANCE_BOX_LOG", [])),
            "finance_elements": list(getattr(_fg, "FINANCE_ELEMENT_LOG", [])),
            "brand_texts": list(getattr(_bg, "BRAND_LAYOUT_LOG", [])),
            "brand_boxes": list(getattr(_bg, "BRAND_BOX_LOG", [])),
            "ocr_selection_rejects": list(locals().get("ocr_reject_log", [])),
            "brand_allowed_text": " ".join(
                [str(getattr(_bp_end, k, "") or "") for k in ("brand_name", "short_mark", "tagline", "cta_text")]
                + [str((stored_brand or {}).get(k) or "") for k in ("brand_name", "tagline", "cta_text")]
            ),
        }
        (out_dir / "layout_log.json").write_text(_json.dumps(layout, indent=1), encoding="utf-8")
    except Exception as exc:
        log.debug("layout log not written: %s", exc)
    return credits
