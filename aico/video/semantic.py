"""Semantic visual relevance, historical-era checking, perceptual hashing, license audit, and story/subtitle QC."""

from __future__ import annotations

import base64
import difflib
import io
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from PIL import Image

from aico.logutil import get_logger
from aico.video.models import Scene
from aico.video.similarity import (
    are_headlines_similar,
    normalize_series_key,
)

log = get_logger("aico.video.semantic")

# Commercial-safe license substrings (checked AFTER rejecting NC/ND/proprietary terms)
_FORBIDDEN_LICENSE_TERMS = (
    "non-commercial",
    "noncommercial",
    "by-nc",
    "-nc",
    " nc",
    "no-deriv",
    "noderiv",
    "by-nd",
    "-nd",
    " nd",
    "all rights reserved",
    "fair use",
    "copyrighted",
    "restricted",
    "editorial only",
    "unknown",
)

_ALLOWED_COMMERCIAL_LICENSES = (
    ("cc0", "CC0"),
    ("public domain", "Public Domain"),
    ("pdm", "Public Domain Mark"),
    ("us-pd", "Public Domain (US)"),
    ("pd-", "Public Domain"),
    ("pd", "Public Domain"),
    ("cc-by-sa", "CC-BY-SA"),
    ("cc by-sa", "CC-BY-SA"),
    ("by-sa", "CC-BY-SA"),
    ("cc-by", "CC-BY"),
    ("cc by", "CC-BY"),
    ("by", "CC-BY"),
    ("mit", "MIT"),
    ("apache", "Apache-2.0"),
    ("bsd", "BSD"),
)

# Modern/anachronistic terms that must NOT appear in pre-1950 historical stories
_MODERN_ANACHRONISM_TERMS = (
    "satellite",
    "aerial view",
    "google earth",
    "landsat",
    "nasa",
    "iss ",
    "space station",
    "destroyer",
    "aircraft carrier",
    "battleship",
    "warship",
    "frigate",
    "corvette",
    "submarine",
    "us navy",
    "royal navy",
    "naval vessel",
    "guided missile",
    "container ship",
    "cruise ship",
    "oil tanker",
    "motorboat",
    "speedboat",
    "jet ski",
    "helicopter",
    "airplane",
    "aircraft",
    "fighter jet",
    "skyscraper",
    "highway",
    "freeway",
    "neon",
    "smartphone",
    "laptop",
    "computer",
    "automobile",
    "parking lot",
    "tourist",
    "selfie",
    "plastic",
    "lifeguard",
    "bikini",
    "sunglasses",
    "marina",
    "modern harbor",
    "overgrown ruin",
)

# Non-story decorative/artifact objects that frequently pollute stock searches
_ARTIFACT_REJECT_TERMS = (
    "decorative box",
    "souvenir",
    "gift box",
    "jewelry box",
    "jewellery box",
    "music box",
    "trinket",
    "tea box",
    "tea crate",
    "cookie",
    "biscuit",
    "terracotta",
    "pottery",
    "ceramic pot",
    "flower pot",
    "model kit",
    "toy ship",
    "lego",
    "postage stamp",
    "commemorative coin",
    "medal",
    "plaque",
    "historical marker",
    "museum display",
    "display case",
    "book cover",
    "magazine cover",
    "newspaper",
    "screenshot",
    "infographic",
    "diagram",
    "locator map",
    "satellite image",
    "satellite photo",
    "chart",
    "logo",
    "coat of arms",
    "emblem",
    "crest",
    "grave",
    "tombstone",
    "gravestone",
    "headstone",
)

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under", "about",
    "after", "before", "their", "there", "where", "when", "what", "which", "while", "whose",
    "were", "been", "have", "had", "has", "was", "are", "not", "but", "out", "off", "all",
    "one", "two", "three", "four", "five", "single", "only", "never", "ever", "more", "most",
    "very", "just", "still", "then", "than", "them", "they", "his", "her", "him", "she",
    "its", "our", "your", "you", "who", "how", "why", "into", "onto", "upon", "also",
})


@dataclass
class EraContext:
    is_historical: bool = False
    year: int | None = None
    label: str = "contemporary"
    forbidden_terms: tuple[str, ...] = ()


@dataclass
class VisionVerdict:
    relevance_score: int
    era_match: bool
    visual_cleanliness: int
    depicted: str = ""
    reject_reason: str = ""
    accepted: bool = False
    method: str = "gemini_vision"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_commercial_license(license_str: str) -> tuple[bool, str]:
    """Verify a visual license is safe for commercial agency deliverables (no NC/ND/proprietary)."""
    raw = (license_str or "").strip()
    if not raw:
        return False, "unknown"
    low = f" {raw.lower()} "
    for bad in _FORBIDDEN_LICENSE_TERMS:
        if bad in low:
            return False, raw
    norm_low = raw.lower().strip()
    for token, canonical in _ALLOWED_COMMERCIAL_LICENSES:
        if token == "pd":
            if norm_low == "pd" or norm_low.startswith("pd ") or " pd " in low or "(pd)" in norm_low:
                return True, canonical
        elif token == "by":
            if norm_low in ("by", "by 4.0", "by 3.0", "by 2.0", "by 2.5") or norm_low.startswith("by "):
                return True, canonical
        elif token in norm_low:
            return True, canonical
    return False, raw


def compute_dhash(img: Any, hash_size: int = 8) -> int:
    from PIL import Image
    """Compute a 64-bit perceptual difference hash (dHash) using Pillow only."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
    bits = 0
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            left = pixels[row_start + col]
            right = pixels[row_start + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming_distance(a: int, b: int) -> int:
    """Return Hamming distance between two integer perceptual hashes."""
    return (a ^ b).bit_count()


def is_perceptual_duplicate(
    dhash: int,
    existing_hashes: list[int],
    *,
    max_distance: int = 8,
) -> tuple[bool, int]:
    """Check if dhash is a perceptual near-duplicate of any existing hash."""
    if not existing_hashes:
        return False, 64
    best = min(hamming_distance(dhash, h) for h in existing_hashes)
    return best <= max_distance, best


def normalize_source_key(title: str = "", url: str = "") -> str:
    """Normalize a Wikimedia/Openverse file title or URL into a canonical asset key for duplicate detection."""
    raw = (title or "").strip()
    if not raw and url:
        raw = url.split("?")[0].rstrip("/").split("/")[-1]
    low = raw.lower()
    low = re.sub(r"^file:", "", low)
    low = re.sub(r"\.(?:jpe?g|png|webp|gif|tif|tiff)$", "", low)
    low = re.sub(r"^\d+px-", "", low)
    low = re.sub(r"\((?:cropped|crop|detail|edit|edited|restored|version\s*\d*|\d+)\)", "", low)
    low = re.sub(r"[_\-\s]+", " ", low).strip()
    if low:
        return low
    if url:
        return url.split("?")[0].lower().strip()
    return ""


_LAST_VISION_TS: float = 0.0


def detect_story_era(text: str) -> EraContext:
    """Detect whether a script/topic is set in a historical era so anachronisms can be rejected."""
    low = (text or "").lower()
    years = [int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-2][0-9])\b", low)]
    historical_years = [y for y in years if 1000 <= y <= 1960]
    if historical_years:
        yr = min(historical_years)
        century = (yr // 100) + 1
        return EraContext(
            is_historical=True,
            year=yr,
            label=f"historical ({yr}, {century}th century)",
            forbidden_terms=_MODERN_ANACHRONISM_TERMS,
        )
    historical_cues = (
        ("ancient", "ancient historical"),
        ("medieval", "medieval historical"),
        ("renaissance", "renaissance historical"),
        ("victorian", "19th-century Victorian"),
        ("18th century", "18th century historical"),
        ("19th century", "19th century historical"),
        ("17th century", "17th century historical"),
        ("16th century", "16th century historical"),
        ("colonial", "colonial historical"),
        ("ghost ship", "19th-century maritime historical"),
    )
    for cue, label in historical_cues:
        if cue in low:
            return EraContext(
                is_historical=True,
                year=1850 if "19th" in label or "victorian" in label else None,
                label=label,
                forbidden_terms=_MODERN_ANACHRONISM_TERMS,
            )
    return EraContext(is_historical=False, year=None, label="contemporary", forbidden_terms=())


def check_era_and_artifacts(era: EraContext, candidate_text: str) -> tuple[bool, list[str]]:
    """Check candidate metadata against historical anachronisms and decorative/non-story artifacts."""
    low = (candidate_text or "").lower()
    flags: list[str] = []
    for bad in _ARTIFACT_REJECT_TERMS:
        if bad in low:
            flags.append(f"artifact:{bad}")
    if era.is_historical:
        for term in era.forbidden_terms:
            if term in low:
                flags.append(f"anachronism:{term}")
        # Check for explicit modern naval hull numbers like DDG-51, USS ... 2005, HMS ... 1998
        if re.search(r"\b(ddg|cvn|ffg|lhd|ssn)-?\d+\b", low):
            flags.append("anachronism:modern_hull_number")
        # Reject 20th/21st-century ocean liners, tourist ferries, motorboats, and museum display exhibits in pre-1920 stories
        for mod_term in (
            "ss united states", "ssus-", "ocean liner", "cruise ship", "dining saloon",
            "ferry", "motorboat", "tour boat", "excursion boat", "speedboat",
            "museum exhibit", "display case", "exhibition", "museum display",
        ):
            if mod_term in low:
                flags.append(f"anachronism:{mod_term}")
                break
        # Reject modern Flickr digital camera uploads (8-12 digit Flickr ID in filename) unless clearly period art/map
        if re.search(r"\(\d{8,12}\)\.(?:jpg|jpeg|png)", low):
            if not any(art_w in low for art_w in ("painting", "engraving", "lithograph", "watercolor", "map", "chart", "manuscript", "19th century")):
                flags.append("anachronism:modern_flickr_photo")
    return len(flags) == 0, flags


def _content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z]{3,}", (text or "").lower())
    return {w for w in words if w not in _STOPWORDS}



_AUTHOR_OR_STORYTELLER_TERMS = (
    "arthur conan doyle",
    "conan doyle",
    "novelist",
    "playwright",
    "biographer",
    "screenwriter",
    "film director",
    "storyteller",
    "wrote about",
    "author of",
    "science fiction writer",
    "detective fiction",
    "jules verne",
    "edgar allan poe",
    "herman melville",
    "washington irving",
    "charles dickens",
    "mark twain",
    "british writers",
    "scottish writers",
    "english writers",
    "american writers",
    "british novelists",
    "english novelists",
    "historians",
    "journalists",
)

_NARRATION_AUTHOR_CUES = (
    "author",
    "writer",
    "novelist",
    "wrote",
    "written",
    "fiction",
    "novel",
    "book",
    "storyteller",
    "doyle",
    "conan",
    "poe",
    "verne",
    "melville",
    "historian",
    "journalist",
    "filmmaker",
)

_PERSON_PORTRAIT_TERMS = (
    "portrait of",
    "headshot",
    "by herbert rose",
    "seated portrait",
    "photographic portrait",
    "bust of",
    "daguerreotype of",
)

_NARRATION_PERSON_CUES = (
    "captain",
    "crew",
    "sailor",
    "sailors",
    "man",
    "men",
    "woman",
    "wife",
    "daughter",
    "family",
    "briggs",
    "people",
    "person",
    "leader",
    "founder",
    "inventor",
    "king",
    "queen",
    "president",
    "suspect",
    "victim",
    "detective",
    "witness",
    "passenger",
    "passengers",
)


def check_subject_attribution(
    scene: Scene,
    *,
    topic: str = "",
    title: str = "",
    description: str = "",
    categories: str = "",
    depicted: str = "",
) -> tuple[bool, list[str]]:
    """Verify candidate image depicts the actual subject rather than an unrelated author/storyteller.

    Specifically catches historical misattribution such as using a portrait of Arthur Conan Doyle
    (who wrote a fictionalized story about the Mary Celeste) to illustrate the ship's crew or captain.
    """
    cand_blob = f"{title} {description} {categories} {depicted}".lower()
    narr_low = f"{scene.narration} {scene.visual_prompt}".lower()
    flags: list[str] = []

    # 1. Block author/storyteller/historian portraits unless the narration actually discusses that author/writing
    matched_author_terms = [t for t in _AUTHOR_OR_STORYTELLER_TERMS if t in cand_blob]
    if matched_author_terms:
        narration_mentions_author = any(cue in narr_low for cue in _NARRATION_AUTHOR_CUES)
        # Also allow if the specific surname from the matched term is explicitly in narration
        if not narration_mentions_author:
            flags.append(f"misattributed_author:{matched_author_terms[0]}")

    # 2. Block standalone portraits when narration is purely about an object/cargo/location/ship with no person cue
    if not flags and any(pt in cand_blob for pt in _PERSON_PORTRAIT_TERMS):
        has_person_in_scene = any(pc in narr_low for pc in _NARRATION_PERSON_CUES) or any(
            ac in narr_low for ac in _NARRATION_AUTHOR_CUES
        )
        if not has_person_in_scene:
            flags.append("misattributed_portrait:non_person_scene")

    # 3. Vessel-type & era specificity guard (e.g. 1870s two-masted brigantine like Mary Celeste
    # must NOT be illustrated with a late full-rigged 3/4-masted clipper, steel ship, or modern tall-ship festival photo)
    topic_blob = f"{topic} {scene.narration} {scene.visual_prompt}".lower()
    if any(k in topic_blob for k in ("mary celeste", "brigantine")):
        _WRONG_VESSEL_TERMS = (
            "full-rigged", "full rigged", "clipper", "four-masted", "four masted",
            "three-masted", "three masted", "five-masted", "steel-hulled", "iron-hulled",
            "tall ships race", "sail training", "regatta", "training ship", "replica",
            "cutty sark", "gorch fock", "amerigo vespucci", "kruzenstern", "sedov",
            "statsraad lehmkuhl", "christian radich", "dar mlodziezy", "esmeralda",
            "eagle (wpc", "uscgc eagle", "hms victory", "uss constitution", "hms bounty",
            "hms endeavour", "mayflower", "santa maria", "titanic", "lusitania",
            "steamship", "ironclad", "dreadnought", "battleship", "cruiser", "yacht",
            "windjammer", "barquentine", "four-mast", "three-mast", "20th century ship",
            "21st century", "modern tall ship",
        )
        for bad_v in _WRONG_VESSEL_TERMS:
            if bad_v in cand_blob:
                flags.append(f"vessel_mismatch:{bad_v}")
                break

    return len(flags) == 0, flags


def score_metadata_relevance(
    scene: Scene,
    *,
    title: str,
    description: str = "",
    categories: str = "",
    topic: str = "",
    era: EraContext | None = None,
) -> tuple[int, bool, list[str]]:
    """Deterministic 0-100 metadata relevance score + era compatibility + flags."""
    blob = f"{title} {description} {categories}".strip()
    era_ctx = era or detect_story_era(f"{topic} {scene.narration}")
    era_ok, flags = check_era_and_artifacts(era_ctx, blob)
    if not era_ok:
        return 15, False, flags
    attr_ok, attr_flags = check_subject_attribution(
        scene,
        topic=topic,
        title=title,
        description=description,
        categories=categories,
    )
    if not attr_ok:
        return 15, False, attr_flags

    cand_tokens = _content_tokens(blob)
    scene_tokens = _content_tokens(f"{' '.join(scene.keywords)} {scene.visual_prompt} {scene.narration}")
    topic_tokens = _content_tokens(topic)

    if not cand_tokens:
        return 25, True, ["empty_metadata"]

    scene_overlap = len(scene_tokens & cand_tokens)
    topic_overlap = len(topic_tokens & cand_tokens)

    # Prefix overlap for morphological variants (sail/sailing, ship/ships)
    prefix_hits = 0
    for st in scene_tokens:
        if len(st) >= 5 and any(ct.startswith(st[:5]) or st.startswith(ct[:5]) for ct in cand_tokens if len(ct) >= 5):
            prefix_hits += 1

    raw_score = 35 + min(35, scene_overlap * 14) + min(18, topic_overlap * 9) + min(12, prefix_hits * 4)
    score = max(0, min(100, raw_score))
    return score, True, flags


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned).strip()
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return None


def inspect_image_with_gemini_vision(
    img: Any,
    *,
    scene_narration: str,
    visual_prompt: str,
    topic: str,
    era_label: str = "contemporary",
    api_key: str | None = None,
    model: str | None = None,
    timeout: float = 20.0,
    min_relevance: int = 65,
    min_cleanliness: int = 60,
    is_promo: bool = False,
) -> VisionVerdict | None:
    """Use free-tier Gemini Vision to inspect actual image pixels against the scene and era.

    Returns None if no API key is configured or the free API is rate-limited/unavailable.
    """
    key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        return None
    mdl = (model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")).strip() or "gemini-3.5-flash-lite"

    from PIL import Image
    # Downscale to max 512px JPEG to stay tiny, fast, and within free quota
    thumb = img.convert("RGB").copy()
    thumb.thumbnail((512, 512), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=80)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    prompt = (
        "You are a strict commercial video Visual Director & Quality Controller.\n"
        f"Video topic: {topic}\n"
        f"Story era/setting: {era_label}\n"
        f"Scene narration: {scene_narration}\n"
        f"Desired visual: {visual_prompt}\n\n"
        "Note: The image will be center-cropped to the video aspect ratio during rendering, so do NOT reject "
        "good photos or period paintings solely because the source image is landscape or square.\n"
        "For historical documentaries, authentic period paintings, engravings, portraits of relevant figures, "
        "sailing ships, cabins, harbors, letters, and archival artifacts that fit the topic and era SHOULD "
        "score 70-95 even if the exact camera angle differs from the desired visual.\n"
        + (
            "For commercial product promos/ads (including fictional or boutique demo brands), clean, high-resolution, "
            "unbranded lifestyle B-roll photography that authentically fits the product category and scene mood "
            "(such as roasted coffee beans, iced coffee glasses, espresso pours, cafe tables, or laptop workspaces) "
            "SHOULD score 75-92 even without a specific brand bottle or label. Still REJECT watermarks, competitor logos/brand text, "
            "blurry/cluttered shots, or unrelated objects.\n"
            if is_promo
            else ""
        )
        + "CRITICAL ATTRIBUTION RULE: Distinguish between an AUTHOR/NOVELIST/STORYTELLER/HISTORIAN who later wrote about an event and the ACTUAL historical people involved. "
        + "For example, REJECT a portrait of Arthur Conan Doyle when narrating about the Mary Celeste crew, captain, or voyage (unless the narration explicitly mentions Arthur Conan Doyle). "
        + "Verify names, places, events, vessel types, and dates carefully. For 1870s brigantine stories like Mary Celeste, REJECT modern tall-ship festival photographs, steel-hulled ships, or late-era 3/4-masted full-rigged clippers with modern ensigns. Also REJECT tight crops showing mostly plain sky, blank wall, or empty background. "
        + "REJECT images (relevance < 50 or era_match=false) that depict unrelated subjects, wrong historical era "
        "(e.g. modern people on a beach/pier, modern motorboats or tourist ferries, 20th-century ocean liner dining rooms, museum display cases with printed wall plaques/text, modern warships, satellite photos, modern cars/buildings in a "
        "pre-1950 story), overgrown forest ruins for an ocean ship, broken museum vases, decorative boxes/souvenirs, "
        "stamps, text screenshots, diagrams, or watermarks.\n"
        "Return ONLY valid JSON with keys:\n"
        '{"relevance_score": <int 0-100>, "era_match": <bool>, "visual_cleanliness": <int 0-100>, '
        '"what_is_depicted": "<short 8-15 word description>", "reject_reason": "<empty if good, else reason>"}'
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1},
    }

    global _LAST_VISION_TS
    try:
        elapsed = time.monotonic() - _LAST_VISION_TS
        if elapsed < 1.25:
            time.sleep(1.25 - elapsed)
        _LAST_VISION_TS = time.monotonic()
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, params={"key": key}, json=payload)
            if resp.status_code == 429:
                retry_hdr = float(resp.headers.get("Retry-After", "5.0") or "5.0")
                wait_s = min(10.0, max(4.0, retry_hdr))
                log.info("Gemini Vision 429 rate-limit; backing off %.1fs and retrying once", wait_s)
                time.sleep(wait_s)
                _LAST_VISION_TS = time.monotonic()
                resp = client.post(url, params={"key": key}, json=payload)
            if resp.status_code != 200:
                log.warning("Gemini Vision HTTP %s; falling back to strict local semantic gate", resp.status_code)
                return None
            data = resp.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        parsed = _extract_json_object(text)
        if not parsed:
            return None
        rel = max(0, min(100, int(parsed.get("relevance_score", 0))))
        era_ok = bool(parsed.get("era_match", True))
        clean = max(0, min(100, int(parsed.get("visual_cleanliness", 70))))
        depicted = str(parsed.get("what_is_depicted", "")).strip()[:160]
        reject = str(parsed.get("reject_reason", "")).strip()[:160]
        accepted = rel >= min_relevance and era_ok and clean >= min_cleanliness
        if not accepted and not reject:
            reject = f"relevance={rel}, era_match={era_ok}, cleanliness={clean}"
        return VisionVerdict(
            relevance_score=rel,
            era_match=era_ok,
            visual_cleanliness=clean,
            depicted=depicted,
            reject_reason="" if accepted else reject,
            accepted=accepted,
            method=f"gemini_vision:{mdl}",
        )
    except Exception as exc:
        log.warning("Gemini Vision check failed: %s", exc)
        return None


def compute_subtitle_accuracy(script_text: str, transcript_text: str) -> dict[str, Any]:
    """Compare script narration against ASR/aligned subtitle text (0-100 score + WER)."""
    def _norm(s: str) -> list[str]:
        return re.findall(r"[a-z0-9']+", (s or "").lower())

    ref = _norm(script_text)
    hyp = _norm(transcript_text)
    if not ref:
        return {"score": 100, "wer": 0.0, "ref_words": 0, "hyp_words": len(hyp)}
    if not hyp:
        return {"score": 0, "wer": 1.0, "ref_words": len(ref), "hyp_words": 0}

    matcher = difflib.SequenceMatcher(None, ref, hyp)
    ratio = matcher.ratio()
    # Approximate WER from opcodes
    edits = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace":
            edits += max(i2 - i1, j2 - j1)
        elif tag == "delete":
            edits += i2 - i1
        elif tag == "insert":
            edits += j2 - j1
    wer = round(min(1.0, edits / max(1, len(ref))), 3)
    score = max(0, min(100, int(round(ratio * 100))))
    return {
        "score": score,
        "wer": wer,
        "similarity": round(ratio, 3),
        "ref_words": len(ref),
        "hyp_words": len(hyp),
    }


def check_story_continuity(
    scenes: list[Scene],
    *,
    title: str = "",
    hook: str = "",
) -> dict[str, Any]:
    """Evaluate story structure, hook strength, pacing, and narrative continuity (0-100)."""
    issues: list[str] = []
    score = 100

    if not scenes:
        return {"score": 0, "issues": ["no scenes in script"], "scene_count": 0}

    if len(scenes) < 3:
        issues.append(f"too few scenes ({len(scenes)} < 3)")
        score -= 20

    hook_words = re.findall(r"[a-zA-Z0-9']+", hook or (scenes[0].narration if scenes else ""))
    if len(hook_words) < 4:
        issues.append("weak or missing opening hook")
        score -= 15

    seen_narrations: set[str] = set()
    empty_count = 0
    dup_count = 0
    pacing_bad = 0
    for s in scenes:
        norm = " ".join(re.findall(r"[a-z0-9']+", (s.narration or "").lower()))
        if len(norm.split()) < 3:
            empty_count += 1
        elif norm in seen_narrations:
            dup_count += 1
        seen_narrations.add(norm)
        words_n = max(1, len(norm.split()))
        if s.duration > 0:
            wps = words_n / s.duration
            if wps < 0.9 or wps > 5.2:
                pacing_bad += 1

    if empty_count:
        issues.append(f"{empty_count} scene(s) have empty or trivial narration")
        score -= min(30, empty_count * 15)
    if dup_count:
        issues.append(f"{dup_count} duplicate scene narration(s)")
        score -= min(25, dup_count * 15)
    if pacing_bad > max(1, len(scenes) // 3):
        issues.append(f"{pacing_bad} scene(s) have abnormal narration pacing")
        score -= 10

    # Check lexical cohesion: topic tokens or adjacent scene token overlap
    topic_tokens = _content_tokens(f"{title} {hook}")
    connected = 0
    prev_tokens: set[str] = set()
    for idx, s in enumerate(scenes):
        cur_tokens = _content_tokens(f"{s.narration} {' '.join(s.keywords)}")
        if idx == 0 or (cur_tokens & topic_tokens) or (cur_tokens & prev_tokens):
            connected += 1
        prev_tokens = cur_tokens
    cohesion = connected / max(1, len(scenes))
    if cohesion < 0.5:
        issues.append(f"low story continuity ({int(cohesion * 100)}% connected scenes)")
        score -= 15

    return {
        "score": max(0, score),
        "issues": issues,
        "scene_count": len(scenes),
        "cohesion": round(cohesion, 2),
    }


def write_credits_manifest(
    scenes: list[Scene],
    out_dir: Path,
    *,
    title: str = "",
) -> tuple[Path, Path]:
    """Write structured credits.json and human-readable credits.txt with verified licenses."""
    out_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    lines: list[str] = [f"Credits & Licensing — {title or 'Zyber Video'}", "=" * 50, ""]

    cursor_sec = 0.0
    for s in scenes:
        audit = getattr(s, "visual_audit", None) or {}
        dur_s = round(float(getattr(s, "duration", 0.0) or 0.0), 3)
        start_s = round(cursor_sec, 3)
        end_s = round(cursor_sec + dur_s, 3)
        cursor_sec += dur_s
        skey = str(audit.get("source_key", "") or "")
        series_key = str(audit.get("series_key") or normalize_series_key(
            title=str(audit.get("source_title") or skey),
            url=str(audit.get("url") or ""),
        ))
        brand_meta = audit.get("brand_meta") or audit.get("editorial_meta") or {}
        entry = {
            "scene": s.index,
            "start_sec": start_s,
            "end_sec": end_s,
            "duration": dur_s,
            "narration": s.narration or "",
            "visual_prompt": s.visual_prompt or "",
            "source": audit.get("source", "unknown"),
            "credit": s.source_credit or "",
            "license": audit.get("license", "unknown"),
            "commercial_safe": bool(audit.get("commercial_safe", False)),
            "url": audit.get("url", ""),
            "author": audit.get("author", ""),
            "relevance_score": int(audit.get("relevance_score", 0)),
            "era_match": bool(audit.get("era_match", True)),
            "vision_verified": bool(audit.get("vision_verified", False)),
            "depicted": audit.get("depicted", ""),
            "headline": str(brand_meta.get("rendered_headline") or ""),
            "dhash": audit.get("dhash", ""),
            "source_key": skey,
            "series_key": series_key,
            "is_recrop": bool(audit.get("is_recrop", False)),
            "is_fallback": bool(audit.get("is_fallback", False)),
            "ownership": str(audit.get("ownership", "") or ""),
            "source_notes": str(audit.get("source_notes", "") or ""),
            "shot_id": str(audit.get("shot_id", "") or ""),
            "time_range": str(audit.get("time_range", "") or ""),
        }
        entries.append(entry)
        safe_tag = "COMMERCIAL-OK" if entry["commercial_safe"] else "REVIEW-LICENSE"
        lines.append(
            f"Scene {s.index:02d} [{safe_tag} | {entry['license']} | rel={entry['relevance_score']}/100]: "
            f"{entry['credit'] or entry['source']}"
        )
        if entry["url"]:
            lines.append(f"   URL: {entry['url']}")
        if entry["depicted"]:
            lines.append(f"   Visual: {entry['depicted']}")

    json_path = out_dir / "credits.json"
    txt_path = out_dir / "credits.txt"
    json_path.write_text(json.dumps({"title": title, "scenes": entries}, indent=2), encoding="utf-8")
    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, txt_path
