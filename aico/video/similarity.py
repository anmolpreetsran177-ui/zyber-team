"""Multi-signal visual similarity, Wikimedia series deduplication, and headline similarity checks.

100% free ($0) using Pillow, NumPy, and optional opencv-python-headless (ORB feature matching).
Catches exact duplicates, perceptual near-duplicates, color-matched series shots, detail crops
of the same source image, and identical or near-identical headlines.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from PIL import Image


def compute_dhash(img: Any, hash_size: int = 8) -> int:
    """Compute a 64-bit difference hash (dHash) for fast perceptual duplicate detection."""
    import numpy as np
    from PIL import Image

    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.uint8)
    diff = arr[:, :-1] > arr[:, 1:]
    bits = 0
    for val in diff.ravel():
        bits = (bits << 1) | int(val)
    return bits


def compute_phash(img: Any, hash_size: int = 8, highfreq_factor: int = 4) -> int:
    """Compute a 64-bit DCT perceptual hash (pHash) resilient to minor scaling/toning."""
    import numpy as np
    from PIL import Image

    img_size = hash_size * highfreq_factor
    gray = img.convert("L").resize((img_size, img_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.float64)

    # 2D DCT-II via separable cosine basis matrix (pure NumPy, fast on 32x32)
    n = img_size
    k = np.arange(n, dtype=np.float64)[:, None]
    i = np.arange(n, dtype=np.float64)[None, :]
    basis = np.cos(math.pi * (2.0 * i + 1.0) * k / (2.0 * n))
    dct = basis @ arr @ basis.T

    low_freq = dct[:hash_size, :hash_size].flatten()
    # Exclude DC component [0] when computing median
    med = float(np.median(low_freq[1:])) if low_freq.size > 1 else float(np.median(low_freq))
    bits = 0
    for val in low_freq:
        bits = (bits << 1) | (1 if val > med else 0)
    return bits


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def compute_hsv_histogram(img: Any, h_bins: int = 12, s_bins: int = 4, v_bins: int = 4) -> Any:
    """Compute an L2-normalized 3D HSV color histogram for tone/palette similarity."""
    import numpy as np
    from PIL import Image

    hsv = img.convert("HSV").resize((96, 96), Image.Resampling.BILINEAR)
    arr = np.asarray(hsv, dtype=np.uint8)
    h = (arr[:, :, 0].astype(np.int32) * h_bins) // 256
    s = (arr[:, :, 1].astype(np.int32) * s_bins) // 256
    v = (arr[:, :, 2].astype(np.int32) * v_bins) // 256
    idx = (h * s_bins + s) * v_bins + v
    hist = np.bincount(idx.ravel(), minlength=h_bins * s_bins * v_bins).astype(np.float32)
    norm = float(np.linalg.norm(hist))
    if norm > 1e-8:
        hist /= norm
    return hist


def _compute_orb_descriptors(img: Any, max_features: int = 250) -> Any | None:
    """Compute OpenCV ORB descriptors for crop/sub-image duplicate detection (graceful None if cv2 unavailable)."""
    try:
        import cv2  # type: ignore[import-untyped]
        import numpy as np
        from PIL import Image
    except Exception:
        return None
    try:
        gray = img.convert("L").copy()
        gray.thumbnail((420, 420), Image.Resampling.LANCZOS)
        arr = np.asarray(gray, dtype=np.uint8)
        orb = cv2.ORB_create(nfeatures=max_features)
        _, desc = orb.detectAndCompute(arr, None)
        return desc
    except Exception:
        return None


@dataclass
class ImageFingerprint:
    dhash: int
    phash: int
    hsv_hist: Any
    orb_descriptors: Any | None = None


@dataclass
class SimilarityResult:
    is_similar: bool
    reason: str
    dhash_dist: int
    phash_dist: int
    hist_corr: float
    orb_good_matches: int = 0
    orb_match_ratio: float = 0.0


def compute_image_fingerprint(img: Any, *, with_orb: bool = True) -> ImageFingerprint:
    """Compute full multi-signal fingerprint (dHash + pHash + HSV histogram + optional ORB)."""
    return ImageFingerprint(
        dhash=compute_dhash(img),
        phash=compute_phash(img),
        hsv_hist=compute_hsv_histogram(img),
        orb_descriptors=_compute_orb_descriptors(img) if with_orb else None,
    )


def _compare_orb(desc_a: Any | None, desc_b: Any | None) -> tuple[int, float]:
    if desc_a is None or desc_b is None:
        return 0, 0.0
    try:
        if len(desc_a) < 8 or len(desc_b) < 8:
            return 0, 0.0
        import cv2  # type: ignore[import-untyped]

        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        knn = bf.knnMatch(desc_a, desc_b, k=2)
        good = 0
        for pair in knn:
            if len(pair) == 2:
                m, n = pair
                if m.distance < 0.75 * n.distance and m.distance <= 48:
                    good += 1
        denom = max(1, min(len(desc_a), len(desc_b)))
        return good, round(good / denom, 3)
    except Exception:
        return 0, 0.0


def compare_fingerprints(
    a: ImageFingerprint,
    b: ImageFingerprint,
    *,
    dhash_threshold: int = 8,
    phash_threshold: int = 8,
    hist_threshold: float = 0.90,
    orb_min_matches: int = 22,
    orb_min_ratio: float = 0.25,
) -> SimilarityResult:
    """Compare two ImageFingerprints across perceptual hash, color histogram, and ORB features."""
    import numpy as np

    d_dist = hamming_distance(a.dhash, b.dhash)
    p_dist = hamming_distance(a.phash, b.phash)
    hist_corr = float(np.clip(np.dot(a.hsv_hist, b.hsv_hist), 0.0, 1.0))
    orb_good, orb_ratio = _compare_orb(a.orb_descriptors, b.orb_descriptors)

    if d_dist <= dhash_threshold:
        return SimilarityResult(True, f"dhash_match(d={d_dist})", d_dist, p_dist, round(hist_corr, 3), orb_good, orb_ratio)
    if p_dist <= phash_threshold:
        return SimilarityResult(True, f"phash_match(d={p_dist})", d_dist, p_dist, round(hist_corr, 3), orb_good, orb_ratio)
    if (d_dist <= 16 or p_dist <= 16) and hist_corr >= hist_threshold:
        return SimilarityResult(
            True,
            f"hash_and_color_match(d={d_dist},p={p_dist},hist={hist_corr:.2f})",
            d_dist,
            p_dist,
            round(hist_corr, 3),
            orb_good,
            orb_ratio,
        )
    if orb_good >= orb_min_matches and orb_ratio >= orb_min_ratio:
        return SimilarityResult(
            True,
            f"orb_crop_or_series_match(matches={orb_good},ratio={orb_ratio:.2f})",
            d_dist,
            p_dist,
            round(hist_corr, 3),
            orb_good,
            orb_ratio,
        )
    return SimilarityResult(False, "", d_dist, p_dist, round(hist_corr, 3), orb_good, orb_ratio)


def normalize_series_key(title: str = "", url: str = "") -> str:
    """Normalize a Wikimedia/Openverse filename into a series stem so numbered photo sets collide.

    Examples:
      'File:Preparation of cold brew coffee 02.jpg' -> 'preparation of cold brew coffee'
      'File:Preparation of cold brew coffee 06.jpg' -> 'preparation of cold brew coffee'
      'File:Mary Celeste as Amazon in 1861 (cropped).jpg' -> 'mary celeste as amazon in 1861'
    Preserves 4-digit historical years (1000-2029) so distinct historical works are not merged.
    """
    raw = (title or "").strip()
    if not raw and url:
        raw = url.split("?")[0].rstrip("/").split("/")[-1]
    low = raw.lower()
    low = re.sub(r"^file:", "", low)
    low = re.sub(r"\.(?:jpe?g|png|webp|gif|tif|tiff)$", "", low)
    low = re.sub(r"^\d+px-", "", low)
    # Strip parenthetical crop/detail/edit/number qualifiers
    low = re.sub(
        r"\((?:cropped|crop|detail|edit|edited|restored|retouched|version\s*\d*|part\s*\d*|no\.?\s*\d*|\d{1,3})\)",
        "",
        low,
    )
    low = re.sub(r"[_\-\s]+", " ", low).strip()
    # Strip camera/sequence suffixes like 'img 1234', 'dsc 0042', 'part 2', 'view 3', 'no 4', '#2'
    low = re.sub(r"\b(?:img|dsc|p|fig|plate|part|view|shot|step|no|num|photo)\s*#?\d{1,5}$", "", low).strip()
    # Strip trailing 1-3 digit series index (e.g. ' 02', ' 03', ' 06', ' 12') while keeping 4-digit years
    low = re.sub(r"(?:\s+#?\d{1,3}[a-z]?)$", "", low).strip()
    # Strip trailing single letter variant like ' a' / ' b' after a multi-word title
    if len(low.split()) >= 3:
        low = re.sub(r"\s+[a-z]$", "", low).strip()
    return low


def _normalize_headline_tokens(text: str) -> list[str]:
    clean = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    raw_tokens = [t for t in clean.split() if t]
    out: list[str] = []
    for tok in raw_tokens:
        if len(tok) > 5 and tok.endswith("ing"):
            tok = tok[:-3]
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        out.append(tok)
    return out


def are_headlines_similar(h1: str, h2: str, *, jaccard_threshold: float = 0.65) -> bool:
    """Return True if two headlines are identical or near-identical."""
    n1 = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (h1 or "").lower())).strip()
    n2 = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (h2 or "").lower())).strip()
    if not n1 or not n2:
        return False
    if n1 == n2:
        return True
    t1 = set(_normalize_headline_tokens(h1))
    t2 = set(_normalize_headline_tokens(h2))
    if not t1 or not t2:
        return False
    if t1 == t2:
        return True
    if len(t1) >= 2 and len(t2) >= 2 and (n1 in n2 or n2 in n1):
        return True
    inter = len(t1 & t2)
    union = len(t1 | t2)
    return (inter / max(1, union)) >= jaccard_threshold
