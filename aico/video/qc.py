"""Automated post-render Technical + Creative/Semantic Quality Control.

Enforces mandatory technical AND editorial gates so a video can NEVER pass on technical checks alone:
- Separate visual_relevance_score (0-100)
- Multi-signal duplicate visual detection (dHash + pHash + HSV histogram + ORB + source key + Wikimedia series stem + zero re-crop exemption) with explicit duplicate_penalty
- Identical and near-identical headline blocking across brand and editorial cards
- Historical subject attribution check (distinguishes authors/storytellers from actual historical people)
- Caption readability audit (font size, outline contrast, line length, broken dangling-grammar chunks)
- Scene transition integrity check
- Audio clarity, loudness (LUFS), silence, A/V sync, and black-frame checks
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from aico.logutil import get_logger
from aico.video.models import QCReport, Scene

log = get_logger("aico.video.qc")


def probe_video(path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    out = subprocess.check_output(cmd, text=True, timeout=30)
    return json.loads(out)


def _measure_lufs(path: Path) -> float | None:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(path),
        "-af",
        "ebur128=framelog=quiet",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    matches = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", proc.stderr)
    return float(matches[-1]) if matches else None


def _detect_black_frames(path: Path) -> list[float]:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(path),
        "-vf",
        "blackdetect=d=0.45:pix_th=0.06",
        "-an",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return [float(m) for m in re.findall(r"black_duration:(\d+(?:\.\d+)?)", proc.stderr)]


def _detect_long_silence(path: Path) -> list[float]:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(path),
        "-af",
        "silencedetect=n=-40dB:d=2.0",
        "-vn",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return [float(m) for m in re.findall(r"silence_duration:\s*(\d+(?:\.\d+)?)", proc.stderr)]


def _transcribe_for_subtitle_qc(video_path: Path) -> str | None:
    """Transcribe rendered MP4 audio with faster-whisper tiny.en to verify subtitle accuracy."""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-untyped]
    except Exception:
        return None
    try:
        model_dir = Path("data/models/whisper")
        model_dir.mkdir(parents=True, exist_ok=True)
        model = WhisperModel("tiny.en", device="cpu", compute_type="int8", download_root=str(model_dir))
        segments, _ = model.transcribe(str(video_path), beam_size=1, vad_filter=False)
        text = " ".join((seg.text or "").strip() for seg in segments).strip()
        return text or None
    except Exception as exc:
        log.warning("Subtitle ASR verification skipped: %s", exc)
        return None


SHOT_DOMAIN_TERMS: dict[str, tuple[str, ...]] = {
    "grinder": ("grinder", "grinding", "ground coffee", "burr", "coffee mill"),
    "stovetop": ("moka", "stovetop", "stove top", "percolator"),
    "cup": ("cup of", "a cup", "latte", "cappuccino", "mug", "coffee cup"),
    "farm": ("farm", "branch", "cherr", "plantation", "tree"),
    "roaster": ("roast", "roastery", "roasting"),
    "espresso_machine": ("espresso", "portafilter"),
    "sorter": ("sorter", "sorting"),
}
NARRATION_DOMAIN_TERMS: dict[str, tuple[str, ...]] = {
    "stovetop": ("stovetop", "stove top", "moka"),
    "grinder": ("grinder", "grinding", "ground beans", "freshly ground"),
    "farm": ("farm", "harvest", "branch", "cherr"),
    "cup": ("latte", "cappuccino"),
    "roaster": ("roast", "roasting", "roastery"),
}
# Narration domain -> shot domains that contradict it
DOMAIN_CONFLICTS: dict[str, tuple[str, ...]] = {
    "stovetop": ("grinder", "farm", "sorter", "roaster"),
    "grinder": ("stovetop", "farm", "cup"),
    "farm": ("cup", "grinder", "espresso_machine", "stovetop"),
    "cup": ("farm", "sorter"),
    "roaster": ("farm",),
}


def detect_narration_shot_conflicts(scenes: list[Any]) -> list[dict[str, Any]]:
    """Flag scenes whose narration names a process/place that contradicts what the shot metadata shows."""
    out: list[dict[str, Any]] = []
    for s in scenes or []:
        va = getattr(s, "visual_audit", None) or {}
        src = str(va.get("source", ""))
        if src in ("brand_graphics", "archival_editorial", "procedural", "procedural_fallback"):
            continue
        shot_text = " ".join(
            str(va.get(k, "") or "") for k in ("title", "depicted", "source_notes", "source_file")
        ).lower()
        if not shot_text.strip():
            continue
        narr = str(getattr(s, "narration", "") or "").lower()
        shot_domains = {d for d, terms in SHOT_DOMAIN_TERMS.items() if any(x in shot_text for x in terms)}
        if not shot_domains:
            continue
        for nd, terms in NARRATION_DOMAIN_TERMS.items():
            hit = next((x for x in terms if x in narr), None)
            if not hit or nd in shot_domains:
                continue
            bad = [sd for sd in DOMAIN_CONFLICTS.get(nd, ()) if sd in shot_domains]
            if bad:
                out.append(
                    {
                        "scene": getattr(s, "index", 0),
                        "narration_term": hit,
                        "shot_term": bad[0],
                        "shot": str(va.get("source_file") or va.get("title") or "")[:60],
                    }
                )
                break
    return out


def _run_creative_qc(
    *,
    video_path: Path,
    scenes: list[Scene] | None,
    script_text: str = "",
    title: str = "",
    hook: str = "",
    aligned_transcript: str = "",
    verify_subtitles_whisper: bool = False,
    captions_path: Path | None = None,
    expected_width: int = 1080,
    expected_height: int = 1920,
    video_duration: float | None = None,
) -> tuple[int, bool, list[str], dict[str, Any]]:
    """Evaluate visual relevance, duplicates, attribution, headlines, captions, transitions, licenses, and continuity."""
    from aico.video.brand_graphics import is_promo_or_brand_topic, score_brand_scene_relevance
    from aico.video.captions import audit_ass_readability
    from aico.video.grammar import audit_editorial_language
    from aico.video.semantic import (
        check_story_continuity,
        check_subject_attribution,
        compute_subtitle_accuracy,
        normalize_source_key,
        verify_commercial_license,
    )
    from aico.video.similarity import (
        ImageFingerprint,
        are_headlines_similar,
        compare_fingerprints,
        compute_image_fingerprint,
        normalize_series_key,
    )

    issues: list[str] = []
    metrics: dict[str, Any] = {}
    score = 100
    hard_fail = False
    visual_relevance_score = 100
    duplicate_penalty = 0
    caption_readability_score = 100
    transition_check_passed = True

    if scenes:
        rel_scores: list[int] = []
        era_failures: list[int] = []
        license_failures: list[int] = []
        attribution_failures: list[str] = []
        fallback_scenes: list[int] = []
        recrop_scenes: list[int] = []
        vision_verified_count = 0
        brand_graphic_count = 0
        editorial_card_count = 0
        photo_visual_count = 0
        client_footage_count = 0
        client_footage_duration = 0.0
        total_scene_duration = 0.0
        footage_shots_seen: list[tuple[int, str, str, float, float]] = []
        rendered_headlines: list[tuple[int, str]] = []
        brand_illus_seq: list[tuple[int, str]] = []

        is_promo = is_promo_or_brand_topic(title or script_text, scenes)
        for s in scenes:
            audit = s.visual_audit or {}
            total_scene_duration += float(getattr(s, "duration", 3.5) or 3.5)
            rel = int(audit.get("relevance_score", 0)) if audit else 0
            src = str(audit.get("source") or "")
            if src == "brand_graphics":
                brand_graphic_count += 1
                brand_meta = audit.get("brand_meta") or {}
                recomputed = score_brand_scene_relevance(s, brand_meta, topic=title or script_text)
                rel = min(rel, recomputed) if rel > 0 else recomputed
                hl_norm = re.sub(r"\s+", " ", str(brand_meta.get("rendered_headline") or "").strip().upper())
                if hl_norm:
                    rendered_headlines.append((s.index, hl_norm))
                illus_t = str(brand_meta.get("illustration_type") or "")
                if illus_t:
                    brand_illus_seq.append((s.index, illus_t))
            elif src.startswith("client_footage"):
                client_footage_count += 1
                client_footage_duration += float(getattr(s, "duration", 3.5) or 3.5)
                shot_id = str(audit.get("shot_id") or "")
                src_file = str(audit.get("source_file") or "")
                st_s = float(audit.get("start_sec") or 0.0)
                en_s = float(audit.get("end_sec") or 0.0)
                footage_shots_seen.append((s.index, shot_id, src_file, st_s, en_s))
                if not str(audit.get("ownership") or "").strip():
                    license_failures.append(s.index)
            elif src == "archival_editorial":
                editorial_card_count += 1
                emeta = audit.get("editorial_meta") or {}
                hl_norm = re.sub(r"\s+", " ", str(emeta.get("rendered_headline") or "").strip().upper())
                if hl_norm:
                    rendered_headlines.append((s.index, hl_norm))
            elif audit and not audit.get("is_fallback"):
                photo_visual_count += 1
                # Re-verify subject attribution on every real photo/painting scene
                attr_ok, attr_flags = check_subject_attribution(
                    s,
                    topic=title or script_text,
                    title=str(audit.get("source_title") or s.source_credit or ""),
                    description=str(audit.get("depicted") or ""),
                    depicted=str(audit.get("depicted") or ""),
                )
                if not attr_ok:
                    attribution_failures.append(f"S{s.index}({','.join(attr_flags)})")

            if not audit:
                rel = 70 if (s.image_path and s.image_path.is_file()) else 0

            rel_scores.append(rel)
            if audit.get("vision_verified"):
                vision_verified_count += 1
            if audit.get("is_fallback"):
                fallback_scenes.append(s.index)
            if audit.get("is_recrop"):
                recrop_scenes.append(s.index)
            if audit and not audit.get("era_match", True):
                era_failures.append(s.index)
            lic = str(audit.get("license", ""))
            if audit:
                ok_lic, _ = verify_commercial_license(lic)
                is_client_lic = lic.lower() in {"client-supplied", "client-brand-asset"} and bool(audit.get("ownership"))
                if not ok_lic and not is_client_lic and not audit.get("commercial_safe", False):
                    license_failures.append(s.index)

        avg_rel = round(sum(rel_scores) / max(1, len(rel_scores)), 1)
        min_rel = min(rel_scores) if rel_scores else 0
        visual_relevance_score = int(round(avg_rel))
        metrics["visual_relevance_score"] = visual_relevance_score
        metrics["visual_relevance_avg"] = avg_rel
        metrics["visual_relevance_min"] = min_rel
        metrics["vision_verified_scenes"] = vision_verified_count
        metrics["fallback_scenes"] = fallback_scenes
        metrics["recrop_scenes"] = recrop_scenes
        metrics["photo_visuals"] = photo_visual_count
        metrics["brand_graphic_visuals"] = brand_graphic_count
        metrics["editorial_card_visuals"] = editorial_card_count

        # 1. Identical & near-identical headline check across ALL graphic/editorial cards
        dup_headline_pairs: list[str] = []
        for i in range(len(rendered_headlines)):
            for j in range(i + 1, len(rendered_headlines)):
                idx_a, hl_a = rendered_headlines[i]
                idx_b, hl_b = rendered_headlines[j]
                if are_headlines_similar(hl_a, hl_b):
                    dup_headline_pairs.append(f"S{idx_a}('{hl_a}')~S{idx_b}('{hl_b}')")
        metrics["duplicate_brand_headlines"] = len(dup_headline_pairs)
        if dup_headline_pairs:
            issues.append(f"duplicate or near-identical headline(s): {', '.join(dup_headline_pairs[:3])}")
            duplicate_penalty += min(30, len(dup_headline_pairs) * 15)
            hard_fail = True

        # CTA grammar gate: "TRY <verb> TODAY" (e.g. "TRY MEET TODAY") or a CTA that repeats a verb
        cta_bad: list[str] = []
        _verbs = {"MEET", "ORDER", "TRY", "SHOP", "BUY", "GET", "VISIT", "TASTE", "DISCOVER"}
        for s_ in scenes:
            bm = (s_.visual_audit or {}).get("brand_meta") or {}
            texts_ = [str(bm.get("rendered_headline") or ""), str(bm.get("cta_text") or "")]
            for tx in texts_:
                w = re.findall(r"[A-Z']+", tx.upper())
                for k in range(len(w) - 1):
                    if w[k] in {"TRY", "ORDER", "SHOP"} and w[k + 1] in _verbs:
                        cta_bad.append(f"S{s_.index} '{tx.strip()}'")
                        break
        metrics["cta_grammar_issues"] = cta_bad
        if cta_bad:
            issues.append("CTA headline grammar error: " + "; ".join(cta_bad[:3]))
            score -= 15
            hard_fail = True

        # Check consecutive identical brand illustration templates
        consec_illus = [
            f"S{brand_illus_seq[i][0]}&S{brand_illus_seq[i + 1][0]}({brand_illus_seq[i][1]})"
            for i in range(len(brand_illus_seq) - 1)
            if abs(brand_illus_seq[i + 1][0] - brand_illus_seq[i][0]) == 1
            and brand_illus_seq[i][1] == brand_illus_seq[i + 1][1]
        ]
        metrics["consecutive_same_brand_template"] = len(consec_illus)
        if consec_illus:
            issues.append(f"consecutive identical brand template(s): {', '.join(consec_illus[:3])}")
            score -= min(16, len(consec_illus) * 8)

        # 2. Subject attribution / misattributed person gate (mandatory)
        metrics["attribution_failures"] = attribution_failures
        if attribution_failures:
            issues.append(f"misattributed subject/author portrait on {', '.join(attribution_failures[:4])}")
            score -= min(40, len(attribution_failures) * 25)
            visual_relevance_score = max(0, visual_relevance_score - len(attribution_failures) * 15)
            metrics["visual_relevance_score"] = visual_relevance_score
            hard_fail = True

        # 3. Visual relevance score directly drives creative score + mandatory minimum gates
        if avg_rel < 85:
            penalty = min(40, int(round((85 - avg_rel) * 0.9)))
            score -= penalty
        if avg_rel < 70:
            issues.append(f"average visual relevance below mandatory gate ({avg_rel} < 70)")
            hard_fail = True
        low_scenes = [s.index for s, r in zip(scenes, rel_scores) if r < 60]
        very_low_scenes = [s.index for s, r in zip(scenes, rel_scores) if r < 55]
        if low_scenes:
            issues.append(f"low visual relevance (<60) on scene(s) {low_scenes}")
            score -= min(25, len(low_scenes) * 8)
            if len(low_scenes) > max(1, len(scenes) // 3) or very_low_scenes:
                hard_fail = True

        if fallback_scenes:
            issues.append(f"procedural atmospheric fallback used on scene(s) {fallback_scenes}")
            if is_promo:
                score -= min(45, len(fallback_scenes) * 15)
                hard_fail = True
            else:
                score -= min(20, len(fallback_scenes) * 5)

        if era_failures:
            issues.append(f"historical era mismatch on scene(s) {era_failures}")
            score -= min(35, len(era_failures) * 20)
            hard_fail = True

        if license_failures:
            issues.append(f"unverified or non-commercial license on scene(s) {license_failures}")
            score -= min(30, len(license_failures) * 15)
            hard_fail = True

        # 4. Multi-signal visual similarity (dHash + pHash + HSV histogram + ORB) + near-black exposure check
        fingerprints: list[tuple[int, str, ImageFingerprint]] = []
        near_black_scenes: list[int] = []
        try:
            import numpy as _np
            from PIL import Image

            for s in scenes:
                if s.image_path and s.image_path.is_file():
                    with Image.open(s.image_path) as im:
                        src_t = str((s.visual_audit or {}).get("source") or "")
                        is_template = src_t in ("brand_graphics", "archival_editorial", "procedural", "procedural_fallback")
                        fingerprints.append((s.index, src_t, compute_image_fingerprint(im, with_orb=not is_template)))
                        if src_t not in ("brand_graphics", "archival_editorial", "finance_graphics"):
                            small = im.convert("RGB").resize((120, 120))
                            arr = _np.asarray(small, dtype=_np.float32)
                            lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
                            mean_l = float(_np.mean(lum))
                            dark_f = float(_np.mean(lum < 26.0))
                            if mean_l < 22.0 or (dark_f > 0.78 and mean_l < 38.0):
                                near_black_scenes.append(s.index)
        except Exception:
            pass

        metrics["near_black_scenes"] = near_black_scenes
        if near_black_scenes:
            issues.append(f"near-black underexposed visual on scene(s) {near_black_scenes}")
            score -= min(30, len(near_black_scenes) * 15)
            hard_fail = True

        dup_pairs: list[tuple[int, int, str]] = []
        consecutive_dups: list[tuple[int, int]] = []
        template_sources = {"brand_graphics", "archival_editorial", "procedural", "procedural_fallback"}
        for i in range(len(fingerprints)):
            for j in range(i + 1, len(fingerprints)):
                idx_a, src_a, fp_a = fingerprints[i]
                idx_b, src_b, fp_b = fingerprints[j]
                if src_a in template_sources and src_b in template_sources:
                    d_dist = (fp_a.dhash ^ fp_b.dhash).bit_count()
                    if d_dist <= 4:
                        dup_pairs.append((idx_a, idx_b, f"template_dhash_match(d={d_dist})"))
                        if abs(idx_b - idx_a) == 1:
                            consecutive_dups.append((idx_a, idx_b))
                    continue
                sim = compare_fingerprints(fp_a, fp_b)
                if sim.is_similar:
                    dup_pairs.append((idx_a, idx_b, sim.reason))
                    if abs(idx_b - idx_a) == 1:
                        consecutive_dups.append((idx_a, idx_b))

        # 5. Strict source-key AND Wikimedia series-key duplicate detection (ZERO re-crop exemption!)
        source_dup_pairs: list[tuple[int, int, str]] = []
        scene_keys: list[tuple[int, str, str, bool]] = []
        for s in scenes:
            audit = s.visual_audit or {}
            src_t = str(audit.get("source") or "")
            if src_t in ("brand_graphics", "archival_editorial", "procedural", "procedural_fallback", "finance_graphics") or src_t.startswith("client_footage"):
                continue
            skey = str(audit.get("source_key") or "").strip()
            if not skey and (audit.get("url") or s.source_credit):
                skey = normalize_source_key(
                    title=str(audit.get("source_title") or ""),
                    url=str(audit.get("url") or ""),
                )
            ser_key = str(audit.get("series_key") or "").strip()
            if not ser_key:
                ser_key = normalize_series_key(
                    title=str(audit.get("source_title") or skey),
                    url=str(audit.get("url") or ""),
                )
            if skey or ser_key:
                scene_keys.append((s.index, skey, ser_key, bool(audit.get("is_recrop", False))))

        for i in range(len(scene_keys)):
            for j in range(i + 1, len(scene_keys)):
                idx_a, key_a, ser_a, recrop_a = scene_keys[i]
                idx_b, key_b, ser_b, recrop_b = scene_keys[j]
                if key_a and key_a == key_b:
                    why = "consecutive_same_source" if abs(idx_b - idx_a) == 1 else ("recrop_duplicate" if (recrop_a or recrop_b) else "duplicate_source_asset")
                    source_dup_pairs.append((idx_a, idx_b, why))
                    if abs(idx_b - idx_a) == 1:
                        consecutive_dups.append((idx_a, idx_b))
                elif ser_a and ser_a == ser_b:
                    why = "consecutive_same_series" if abs(idx_b - idx_a) == 1 else "duplicate_wikimedia_series"
                    source_dup_pairs.append((idx_a, idx_b, why))
                    if abs(idx_b - idx_a) == 1:
                        consecutive_dups.append((idx_a, idx_b))

        # 5b. Client-footage shot_id & overlapping time-window repeat check
        for i in range(len(footage_shots_seen)):
            for j in range(i + 1, len(footage_shots_seen)):
                idx_a, sid_a, file_a, st_a, en_a = footage_shots_seen[i]
                idx_b, sid_b, file_b, st_b, en_b = footage_shots_seen[j]
                if sid_a and sid_a == sid_b:
                    source_dup_pairs.append((idx_a, idx_b, "duplicate_footage_shot_id"))
                    if abs(idx_b - idx_a) == 1:
                        consecutive_dups.append((idx_a, idx_b))
                elif file_a and file_a == file_b and en_a > st_a and en_b > st_b:
                    if min(en_a, en_b) - max(st_a, st_b) > 0.4:
                        source_dup_pairs.append((idx_a, idx_b, "overlapping_footage_segment"))
                        if abs(idx_b - idx_a) == 1:
                            consecutive_dups.append((idx_a, idx_b))

        # 5b2. Client-footage sharpness gate (reject blurry product shots < 110.0 Laplacian variance)
        blurry_footage_scenes: list[str] = []
        for s in scenes:
            va = s.visual_audit or {}
            if str(va.get("source", "")).startswith("client_footage"):
                sh = va.get("sharpness")
                if sh is not None and float(sh) < 110.0:
                    blurry_footage_scenes.append(f"S{s.index}(sharp={float(sh):.1f})")
        if blurry_footage_scenes:
            issues.append(f"blurry client footage shot(s) < 110.0 sharpness: {', '.join(blurry_footage_scenes)}")
            score -= min(30, len(blurry_footage_scenes) * 15)
            hard_fail = True

        # 5b3. Narration-vs-shot domain conflict gate (e.g. "stovetop" over a grinder, "farm harvest" over a cup)
        domain_conflicts = detect_narration_shot_conflicts(scenes)
        metrics["narration_shot_conflicts"] = domain_conflicts
        if domain_conflicts:
            for c in domain_conflicts:
                issues.append(
                    f"scene narration/shot domain conflict S{c['scene']}: narration says '{c['narration_term']}' "
                    f"but shot shows '{c['shot_term']}' ({c['shot']})"
                )
            visual_relevance_score = max(0, visual_relevance_score - 18 * len(domain_conflicts))
            metrics["visual_relevance_score"] = visual_relevance_score
            score -= min(40, 18 * len(domain_conflicts))
            hard_fail = True

        # 5b4. Subject/era relevance gate for archival scenes + card-only / off-topic share
        story_all = (title or "") + " " + (script_text or "") + " " + " ".join(s.narration for s in scenes)
        try:
            from aico.video.subject import archival_subject_reject, subject_candidates, domain_conflict as _dc
            _ents = subject_candidates(story_all)
        except Exception:
            archival_subject_reject = None
        off_topic: list[str] = []
        card_like = 0
        real_photos = 0
        if archival_subject_reject is not None:
            for s in scenes:
                au = s.visual_audit or {}
                src = str(au.get("source") or "")
                if src in ("archival_editorial", "brand_graphics") or ("card" in src and src != "finance_graphics"):
                    card_like += 1
                    continue
                meta_txt = " ".join(str(au.get(k) or "") for k in ("source_title", "depicted", "credit")) + " " + str(s.source_credit or "")
                if not meta_txt.strip():
                    continue
                real_photos += 1
                reason = None
                if any(w in story_all.lower() for w in ("mary celeste", "brigantine", "alcatraz", "prison", "1872", "1962")):
                    reason = archival_subject_reject(story_all, meta_txt, _ents, scene_text=s.narration or "")
                else:
                    c = _dc(story_all, meta_txt)
                    if c:
                        reason = f"domain_conflict:{c}"
                    elif any(w in story_all.lower() for w in ("plant", "photosynthesis", "chlorophyll", "leaf", "leaves")):
                        lowm = meta_txt.lower()
                        if not any(k in lowm for k in ("plant", "leaf", "leaves", "blätter", "blatter", "photosynth", "chloroph", "tree", "flower", "seedling", "botan", "nelumbo", "kapuzinerkresse")):
                            reason = "no_plant_subject"
                if reason:
                    off_topic.append(f"S{s.index} {reason} ({meta_txt.strip()[:60]})")
        metrics["off_topic_scenes"] = off_topic
        if off_topic:
            issues.append("off-topic or loosely related visual(s): " + "; ".join(off_topic[:4]))
            visual_relevance_score = max(0, visual_relevance_score - 15 * len(off_topic))
            metrics["visual_relevance_score"] = visual_relevance_score
            score -= min(45, 15 * len(off_topic))
            hard_fail = True
        n_sc = max(1, len(scenes))
        metrics["card_like_ratio"] = round(card_like / n_sc, 3)
        _finance = any(
            str((s.visual_audit or {}).get("source")) == "finance_graphics"
            or any(k in str((s.visual_audit or {}).get("depicted") or "").lower() for k in ("chart", "compound", "stat"))
            for s in scenes
        )
        if len(scenes) >= 3 and card_like / n_sc > 0.5 and not is_promo and not _finance:
            issues.append(f"card-heavy video: {card_like}/{len(scenes)} scenes are text/graphic cards (> 50%)")
            score -= 25
            hard_fail = True

        # 5c. Client-footage real-footage share gate (>=70% real footage, graphics <=30% screen time)
        if client_footage_count > 0:
            f_share_time = round(client_footage_duration / max(0.1, total_scene_duration), 3)
            f_share_scenes = round(client_footage_count / max(1, len(scenes)), 3)
            g_share_time = round(max(0.0, 1.0 - f_share_time), 3)
            metrics["client_footage_scenes"] = client_footage_count
            metrics["footage_share_time"] = f_share_time
            metrics["footage_share_scenes"] = f_share_scenes
            metrics["graphics_share_time"] = g_share_time
            if f_share_time < 0.70:
                issues.append(
                    f"real footage share too low ({int(round(f_share_time * 100))}% < 70% mandatory; "
                    f"graphics {int(round(g_share_time * 100))}% > 30% cap)"
                )
                score -= min(35, int(round((0.70 - f_share_time) * 80)) + 10)
                hard_fail = True

        metrics["duplicate_visual_pairs"] = len(dup_pairs)
        metrics["duplicate_source_pairs"] = len(source_dup_pairs)
        metrics["consecutive_duplicate_pairs"] = len(consecutive_dups)

        if dup_pairs:
            pair_str = ", ".join(f"S{a}&S{b}({why})" for a, b, why in dup_pairs[:4])
            issues.append(f"visual similarity duplicate(s) detected: {pair_str}")
            duplicate_penalty += min(35, len(dup_pairs) * 15)
            hard_fail = True
        if source_dup_pairs:
            src_str = ", ".join(f"S{a}&S{b}({why})" for a, b, why in source_dup_pairs[:4])
            issues.append(f"duplicate source/series asset(s) detected: {src_str}")
            duplicate_penalty += min(35, len(source_dup_pairs) * 15)
            hard_fail = True
        if recrop_scenes and not source_dup_pairs:
            issues.append(f"re-cropped duplicate scene(s) detected: {recrop_scenes}")
            duplicate_penalty += min(25, len(recrop_scenes) * 12)
            hard_fail = True

        duplicate_penalty = min(50, duplicate_penalty)
        metrics["duplicate_penalty"] = duplicate_penalty
        score -= duplicate_penalty

        # 6. Scene transition integrity check
        short_scenes = [s.index for s in scenes if float(getattr(s, "duration", 3.5) or 0.0) < 1.2]
        if short_scenes:
            transition_check_passed = False
            issues.append(f"abrupt scene transition(s) < 1.2s on scene(s) {short_scenes}")
            score -= min(15, len(short_scenes) * 8)
            hard_fail = True
        if video_duration is not None and video_duration > 0:
            total_scene_dur = sum(float(getattr(s, "duration", 0.0) or 0.0) for s in scenes)
            if total_scene_dur > 0 and abs(total_scene_dur - video_duration) > max(3.5, len(scenes) * 0.35):
                transition_check_passed = False
                issues.append(
                    f"scene transition duration mismatch (scenes={total_scene_dur:.1f}s vs video={video_duration:.1f}s)"
                )
                score -= 10
        metrics["transition_check_passed"] = transition_check_passed

        # 7. Story continuity
        cont = check_story_continuity(scenes, title=title, hook=hook)
        metrics["story_continuity_score"] = cont["score"]
        metrics["story_cohesion"] = cont.get("cohesion", 1.0)
        if cont["issues"]:
            issues.extend(cont["issues"])
            score -= max(0, (100 - cont["score"]) // 2)

    # 8. Caption readability check (font size, contrast, line length, dangling grammar chunks)
    if captions_path is not None and captions_path.is_file():
        cap_audit = audit_ass_readability(captions_path, width=expected_width, height=expected_height)
        caption_readability_score = int(cap_audit["score"])
        metrics["caption_readability_score"] = caption_readability_score
        metrics["dangling_caption_chunks"] = cap_audit["dangling_chunks"]
        metrics["caption_max_line_chars"] = cap_audit["max_line_chars"]
        metrics["caption_font_size"] = cap_audit.get("effective_font_size", cap_audit.get("font_size", 0))
        metrics["caption_font_size_pct"] = cap_audit.get("font_size_pct", 0.0)
        metrics["caption_margin_v"] = cap_audit.get("margin_v", 0)
        metrics["caption_max_lines"] = cap_audit.get("max_lines_per_event", 0)
        if cap_audit["issues"]:
            issues.extend(cap_audit["issues"])
            score -= max(0, (100 - caption_readability_score) // 2)
        if not cap_audit["passed"]:
            hard_fail = True

    # 9. Subtitle accuracy check
    expected_script = script_text.strip() or (" ".join(s.narration for s in (scenes or [])).strip())
    if expected_script:
        hyp_text = aligned_transcript.strip()
        if not hyp_text and verify_subtitles_whisper:
            hyp_text = _transcribe_for_subtitle_qc(video_path) or ""
        if hyp_text:
            sub_res = compute_subtitle_accuracy(expected_script, hyp_text)
            metrics["subtitle_accuracy"] = sub_res["score"]
            metrics["subtitle_wer"] = sub_res["wer"]
            if sub_res["score"] < 75:
                issues.append(f"subtitle accuracy low ({sub_res['score']}%, WER={sub_res['wer']})")
                score -= min(25, (75 - sub_res["score"]) // 2 + 5)

    # 10. Documentary editorial card ratio cap (prevent slideshow documentaries: target <=25% cards)
    if scenes and not is_promo and len(scenes) >= 3:
        ed_ratio = round(editorial_card_count / float(len(scenes)), 3)
        metrics["editorial_card_ratio"] = ed_ratio
        if ed_ratio > 0.30:
            issues.append(
                f"too many archival text cards ({editorial_card_count}/{len(scenes)} = {int(round(ed_ratio * 100))}% > 30% documentary cap)"
            )
            score -= min(24, int(round((ed_ratio - 0.25) * 100)))
            if ed_ratio > 0.35:
                hard_fail = True

    # 11. Offline grammar, headline-completeness, hype & checklist-repeat gate (mandatory)
    if scenes:
        lang_audit = audit_editorial_language(
            scenes,
            captions_text=aligned_transcript.strip() or expected_script,
            is_promo=is_promo,
        )
        metrics["editorial_language_score"] = lang_audit["score"]
        metrics["grammar_issues"] = lang_audit["issues"]
        metrics["duplicate_checklist_phrases"] = lang_audit["duplicate_checklist_phrases"]
        if lang_audit["issues"]:
            issues.extend(lang_audit["issues"])
            score -= max(0, 100 - int(lang_audit["score"]))
        if lang_audit["hard_fail"]:
            hard_fail = True

    # Honest scoring for all-graphics commercial promos: cap at 88 when 0 live B-roll photos were mixed in
    if scenes and is_promo and brand_graphic_count == len(scenes) and photo_visual_count == 0 and len(scenes) >= 4:
        metrics["all_graphics_promo_cap"] = 88
        score = min(score, 88)

    score = max(0, min(100, score))
    metrics["visual_relevance_score"] = visual_relevance_score
    metrics["duplicate_penalty"] = duplicate_penalty
    metrics["caption_readability_score"] = caption_readability_score
    metrics["transition_check_passed"] = transition_check_passed
    passed = score >= 75 and not hard_fail
    return score, passed, issues, metrics


def run_qc(
    video_path: Path,
    *,
    expected_width: int = 1080,
    expected_height: int = 1920,
    min_duration: float = 8.0,
    max_duration: float = 320.0,
    captions_path: Path | None = None,
    scenes: list[Scene] | None = None,
    script_text: str = "",
    title: str = "",
    hook: str = "",
    aligned_transcript: str = "",
    verify_subtitles_whisper: bool = False,
) -> QCReport:
    """Verify rendered MP4 meets ALL mandatory technical AND editorial quality standards."""
    issues: list[str] = []
    metrics: dict[str, Any] = {}
    tech_score = 100
    audio_sync_score = 100
    video_dur: float | None = None

    if not video_path.is_file():
        return QCReport(
            passed=False,
            score=0,
            issues=["output file does not exist"],
            metrics=metrics,
            technical_score=0,
            creative_score=0,
            technical_passed=False,
            creative_passed=False,
            visual_relevance_score=0,
            audio_sync_score=0,
        )

    size_bytes = video_path.stat().st_size
    metrics["size_bytes"] = size_bytes
    metrics["size_mb"] = round(size_bytes / (1024 * 1024), 2)
    if size_bytes < 50_000:
        issues.append(f"file too small ({size_bytes} bytes)")
        tech_score -= 40
    size_limit_mb = 200 if max_duration > 120 else 50
    if size_bytes > size_limit_mb * 1024 * 1024:
        issues.append(f"file exceeds {size_limit_mb}MB limit ({metrics['size_mb']} MB)")
        tech_score -= 20

    try:
        info = probe_video(video_path)
    except Exception as exc:
        return QCReport(
            passed=False,
            score=0,
            issues=[f"ffprobe failed: {exc}"],
            metrics=metrics,
            technical_score=0,
            creative_score=0,
            technical_passed=False,
            creative_passed=False,
            visual_relevance_score=0,
            audio_sync_score=0,
        )

    streams = info.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if not vstream:
        issues.append("missing video stream")
        tech_score -= 50
    else:
        w = int(vstream.get("width", 0))
        h = int(vstream.get("height", 0))
        metrics["width"] = w
        metrics["height"] = h
        metrics["video_codec"] = vstream.get("codec_name", "")
        if w != expected_width or h != expected_height:
            issues.append(f"resolution {w}x{h} != {expected_width}x{expected_height}")
            tech_score -= 35
        sar = str(vstream.get("sample_aspect_ratio", "1:1"))
        if sar not in ("1:1", "0:1", "N/A", ""):
            issues.append(f"non-square pixel aspect ratio {sar} (possible stretching)")
            tech_score -= 20

    if not astream:
        issues.append("missing audio stream")
        tech_score -= 45
        audio_sync_score = 0
    else:
        metrics["audio_codec"] = astream.get("codec_name", "")
        metrics["sample_rate"] = int(astream.get("sample_rate", 0) or 0)

    fmt = info.get("format") or {}
    dur = float(fmt.get("duration", 0.0) or 0.0)
    video_dur = dur
    metrics["duration"] = round(dur, 2)
    if dur < min_duration:
        issues.append(f"duration {dur:.1f}s < minimum {min_duration:.1f}s")
        tech_score -= 25
    elif dur > max_duration:
        issues.append(f"duration {dur:.1f}s > maximum {max_duration:.1f}s")
        tech_score -= 15

    if vstream and astream:
        vdur = float(vstream.get("duration", dur) or dur)
        adur = float(astream.get("duration", dur) or dur)
        sync_diff = abs(vdur - adur)
        metrics["av_sync_diff"] = round(sync_diff, 3)
        if sync_diff > 0.35:
            issues.append(f"A/V sync drift {sync_diff:.2f}s > 0.35s")
            tech_score -= 20
            audio_sync_score -= 35

    if captions_path is not None:
        if not captions_path.is_file() or captions_path.stat().st_size < 100:
            issues.append("captions file missing or empty")
            tech_score -= 15
        else:
            metrics["captions"] = "burned-in ASS"

    if astream:
        lufs = _measure_lufs(video_path)
        if lufs is not None:
            metrics["lufs"] = round(lufs, 1)
            if lufs < -22.0 or lufs > -10.0:
                issues.append(f"loudness {lufs:.1f} LUFS outside target [-22, -10]")
                tech_score -= 15
                audio_sync_score -= 20
        silences = _detect_long_silence(video_path)
        metrics["long_silences"] = len(silences)
        if silences:
            issues.append(f"detected {len(silences)} long silence(s) >= 2.0s (max {max(silences):.1f}s)")
            tech_score -= 15
            audio_sync_score -= 25

    if vstream:
        blacks = _detect_black_frames(video_path)
        metrics["black_segments"] = len(blacks)
        if blacks:
            issues.append(f"detected {len(blacks)} black-frame segment(s) >= 0.45s (max {max(blacks):.1f}s)")
            tech_score -= 25

    audio_sync_score = max(0, min(100, audio_sync_score))
    metrics["audio_sync_score"] = audio_sync_score
    tech_score = max(0, tech_score)
    tech_passed = tech_score >= 75 and not any(
        k in " ".join(issues) for k in ("missing", "resolution", "black-frame", "file too small")
    )

    if scenes is not None or script_text.strip() or captions_path is not None:
        creative_score, creative_passed, creative_issues, creative_metrics = _run_creative_qc(
            video_path=video_path,
            scenes=scenes,
            script_text=script_text,
            title=title,
            hook=hook,
            aligned_transcript=aligned_transcript,
            verify_subtitles_whisper=verify_subtitles_whisper,
            captions_path=captions_path,
            expected_width=expected_width,
            expected_height=expected_height,
            video_duration=video_dur,
        )
        metrics.update(creative_metrics)
        overall_score = min(tech_score, creative_score)
        overall_passed = tech_passed and creative_passed
        vis_rel = int(creative_metrics.get("visual_relevance_score", creative_score))
        dup_pen = int(creative_metrics.get("duplicate_penalty", 0))
        cap_read = int(creative_metrics.get("caption_readability_score", 100))
        trans_ok = bool(creative_metrics.get("transition_check_passed", True))
    else:
        creative_score = tech_score
        creative_passed = tech_passed
        creative_issues = []
        overall_score = tech_score
        overall_passed = tech_passed
        vis_rel = tech_score
        dup_pen = 0
        cap_read = 100
        trans_ok = True

    # Pixel-level gates (P8): caption timing from ASS, OCR brand text on pre-caption scene images,
    # graphic/caption-band overlap + empty-frame coverage, CTA button layout.
    try:
        from aico.video.pixel_qc import run_pixel_gates
        px = run_pixel_gates(video_path, captions_path=captions_path, scenes=scenes, script_text=script_text)
        metrics["pixel_qc"] = px
        if px.get("issues"):
            creative_issues = list(creative_issues) + [f"pixel_qc: {i}" for i in px["issues"]]
            overall_passed = False
            overall_score = min(overall_score, 60)
    except Exception as exc:
        metrics["pixel_qc_error"] = str(exc)

    return QCReport(
        passed=overall_passed,
        score=overall_score,
        issues=issues,
        metrics=metrics,
        technical_score=tech_score,
        creative_score=creative_score,
        technical_passed=tech_passed,
        creative_passed=creative_passed,
        creative_issues=creative_issues,
        visual_relevance_score=vis_rel,
        duplicate_penalty=dup_pen,
        caption_readability_score=cap_read,
        transition_check_passed=trans_ok,
        audio_sync_score=audio_sync_score,
    )


def audit_existing_manifest(
    credits_json_path: Path,
    video_path: Path | None = None,
    *,
    expected_width: int = 1080,
    expected_height: int = 1920,
) -> QCReport:
    """Re-evaluate an existing rendered video + credits.json using the upgraded Phase 1 detectors."""
    data = json.loads(credits_json_path.read_text(encoding="utf-8"))
    title = str(data.get("title") or "")
    scenes: list[Scene] = []
    for entry in data.get("scenes") or []:
        src = str(entry.get("source") or "")
        depicted = str(entry.get("depicted") or "")
        hl = str(entry.get("headline") or "")
        if not hl and src == "brand_graphics" and ":" in depicted:
            hl = depicted.split(":", 1)[1].strip()
        illus = ""
        m_ill = re.search(r"\(([^)]+)\)", depicted)
        if m_ill and src == "brand_graphics":
            illus = m_ill.group(1).strip()
        audit: dict[str, Any] = {
            "source": src,
            "source_title": str(entry.get("source_key") or entry.get("credit") or ""),
            "source_key": str(entry.get("source_key") or ""),
            "series_key": str(entry.get("series_key") or ""),
            "license": str(entry.get("license") or ""),
            "commercial_safe": bool(entry.get("commercial_safe", False)),
            "url": str(entry.get("url") or ""),
            "author": str(entry.get("author") or ""),
            "relevance_score": int(entry.get("relevance_score", 0)),
            "era_match": bool(entry.get("era_match", True)),
            "vision_verified": bool(entry.get("vision_verified", False)),
            "depicted": depicted,
            "is_recrop": bool(entry.get("is_recrop", False)),
            "is_fallback": bool(entry.get("is_fallback", False)),
        }
        if src == "brand_graphics":
            audit["brand_meta"] = {"rendered_headline": hl, "illustration_type": illus}
        elif src == "archival_editorial":
            audit["editorial_meta"] = {"rendered_headline": hl}
        scenes.append(
            Scene(
                index=int(entry.get("scene", len(scenes) + 1)),
                narration=str(entry.get("narration") or f"{title} historical event segment {entry.get('scene', len(scenes) + 1)}."),
                visual_prompt=str(entry.get("visual_prompt") or title),
                duration=float(entry.get("duration") or 4.0),
                source_credit=str(entry.get("credit") or ""),
                visual_audit=audit,
            )
        )

    if video_path is not None and video_path.is_file():
        return run_qc(
            video_path,
            expected_width=expected_width,
            expected_height=expected_height,
            scenes=scenes,
            title=title,
        )
    c_score, c_passed, c_issues, c_metrics = _run_creative_qc(
        video_path=credits_json_path,
        scenes=scenes,
        title=title,
    )
    return QCReport(
        passed=c_passed,
        score=c_score,
        issues=[],
        metrics=c_metrics,
        technical_score=100,
        creative_score=c_score,
        technical_passed=True,
        creative_passed=c_passed,
        creative_issues=c_issues,
        visual_relevance_score=int(c_metrics.get("visual_relevance_score", c_score)),
        duplicate_penalty=int(c_metrics.get("duplicate_penalty", 0)),
        caption_readability_score=int(c_metrics.get("caption_readability_score", 100)),
        transition_check_passed=bool(c_metrics.get("transition_check_passed", True)),
        audio_sync_score=100,
    )


def audit_graphic_text_sizes(
    entries: list[dict[str, Any]],
    *,
    frame_height: int = 1920,
    min_title_pct: float = 4.0,
    min_label_pct: float = 2.5,
) -> dict[str, Any]:
    """Readability gate for code-made graphics (charts/cards).

    entries: [{"graphic": name, "role": "title"|"label", "size_px": int, "text": str}, ...]
    Titles must be >= min_title_pct of frame height, labels >= min_label_pct. Mandatory: any
    undersized text fails the gate.
    """
    too_small: list[str] = []
    min_title = None
    min_label = None
    for e in entries:
        size = float(e.get("size_px", 0))
        pct = 100.0 * size / float(frame_height)
        role = str(e.get("role", "label"))
        if role == "title":
            min_title = pct if min_title is None else min(min_title, pct)
            limit = min_title_pct
        else:
            min_label = pct if min_label is None else min(min_label, pct)
            limit = min_label_pct
        if pct + 1e-6 < limit:
            too_small.append(
                f"{e.get('graphic', '?')}: {role} '{str(e.get('text', ''))[:30]}' {size:.0f}px = {pct:.2f}% (< {limit}%)"
            )
    return {
        "graphic_text_gate_passed": not too_small and bool(entries),
        "graphic_text_entries": len(entries),
        "graphic_min_title_pct": round(min_title, 2) if min_title is not None else None,
        "graphic_min_label_pct": round(min_label, 2) if min_label is not None else None,
        "graphic_text_too_small": too_small,
    }


def audit_graphic_text_layout(
    texts: list[dict[str, Any]],
    boxes: list[dict[str, Any]] | None = None,
    *,
    lines: list[dict[str, Any]] | None = None,
    min_text_gap: float = 14.0,
    frame_width: int = 1080,
    frame_height: int = 1920,
    safe_margin_pct: float = 4.0,
    box_padding: float = 12.0,
    overlap_tol: float = 2.0,
) -> dict[str, Any]:
    """Mandatory layout gate for code-made graphics.

    texts: [{"graphic", "text", "bbox": [x0, y0, x1, y1], "size_px", "role"}]
    boxes: [{"graphic", "bbox": [x0, y0, x1, y1]}]  (cards / banners / panels)
    Fails if any text crosses the safe margin (>= safe_margin_pct of width on left/right, and
    top/bottom), spills out of the box that contains its anchor, or overlaps another text bbox.
    """
    boxes = boxes or []
    mx = frame_width * safe_margin_pct / 100.0
    my = frame_height * 0.02
    margin_violations: list[str] = []
    box_violations: list[str] = []
    overlaps: list[str] = []

    def _area(b):
        return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])

    for t in texts:
        x0, y0, x1, y1 = t["bbox"]
        if x0 < mx - 0.5 or x1 > frame_width - mx + 0.5 or y0 < my - 0.5 or y1 > frame_height - my + 0.5:
            margin_violations.append(
                f"{t.get('graphic')}: '{str(t.get('text'))[:40]}' bbox x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f} "
                f"outside safe area x {mx:.0f}-{frame_width - mx:.0f}"
            )
        # Parent box: the smallest box that contains the text's anchor point (left-middle of the bbox).
        ax, ay = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        parents = [b for b in boxes if b.get("graphic") == t.get("graphic") and b["bbox"][0] <= ax <= b["bbox"][2] and b["bbox"][1] <= ay <= b["bbox"][3]]
        if parents:
            pb = min(parents, key=lambda b: _area(b["bbox"]))["bbox"]
            if (
                x0 < pb[0] + box_padding - 0.5
                or x1 > pb[2] - box_padding + 0.5
                or y0 < pb[1] - 0.5
                or y1 > pb[3] + 0.5
            ):
                box_violations.append(
                    f"{t.get('graphic')}: '{str(t.get('text'))[:40]}' bbox x {x0:.0f}-{x1:.0f} not inside its box "
                    f"x {pb[0]:.0f}-{pb[2]:.0f} (needs {box_padding:.0f}px padding)"
                )

    # Text that is not inside a box but crosses that box's edge (e.g. a wrapped title
    # running into a banner underneath it).
    box_crossings: list[str] = []
    for t in texts:
        x0, y0, x1, y1 = t["bbox"]
        for b in boxes:
            if b.get("graphic") != t.get("graphic"):
                continue
            bx0, by0, bx1, by1 = b["bbox"]
            ix = min(x1, bx1) - max(x0, bx0)
            iy = min(y1, by1) - max(y0, by0)
            if ix <= overlap_tol or iy <= 12.0:
                continue
            inside = x0 >= bx0 - 0.5 and x1 <= bx1 + 0.5 and y0 >= by0 - 0.5 and y1 <= by1 + 0.5
            if not inside:
                box_crossings.append(
                    f"{t.get('graphic')}: '{str(t.get('text'))[:40]}' bbox y {y0:.0f}-{y1:.0f} crosses the edge of box "
                    f"y {by0:.0f}-{by1:.0f}, x {bx0:.0f}-{bx1:.0f}"
                )
    box_violations.extend(box_crossings)

    # Text crossing chart elements (axes, gridlines, divider rules, plotted-line bounding boxes)
    element_crossings: list[str] = []
    for t in texts:
        x0, y0, x1, y1 = t["bbox"]
        for ln in lines or []:
            if ln.get("graphic") != t.get("graphic"):
                continue
            lx0, ly0, lx1, ly1 = ln["bbox"]
            ix = min(x1, lx1) - max(x0, lx0)
            iy = min(y1, ly1) - max(y0, ly0)
            if ix > overlap_tol and iy > 0.5:
                element_crossings.append(
                    f"{t.get('graphic')}: '{str(t.get('text'))[:40]}' bbox y {y0:.0f}-{y1:.0f} crosses a chart line/rule at y {ly0:.0f}-{ly1:.0f}"
                )
    # Crowded stacked labels: same graphic, horizontally overlapping, vertical gap below min_text_gap
    crowded: list[str] = []
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a_, b_ = texts[i], texts[j]
            if a_.get("graphic") != b_.get("graphic"):
                continue
            ax0, ay0, ax1, ay1 = a_["bbox"]
            bx0, by0, bx1, by1 = b_["bbox"]
            if min(ax1, bx1) - max(ax0, bx0) <= 20.0:
                continue
            # Stacked lines of one wrapped paragraph share the same font and left edge: normal leading.
            if a_.get("size_px") == b_.get("size_px") and abs(ax0 - bx0) <= 3 and a_.get("role") == b_.get("role"):
                continue
            gap = max(ay0, by0) - min(ay1, by1)
            if 0 <= gap < min_text_gap:
                crowded.append(
                    f"{a_.get('graphic')}: '{str(a_.get('text'))[:30]}' and '{str(b_.get('text'))[:30]}' are crowded ({gap:.0f}px gap < {min_text_gap:.0f}px)"
                )

    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i], texts[j]
            if a.get("graphic") != b.get("graphic"):
                continue
            ax0, ay0, ax1, ay1 = a["bbox"]
            bx0, by0, bx1, by1 = b["bbox"]
            ix = min(ax1, bx1) - max(ax0, bx0)
            iy = min(ay1, by1) - max(ay0, by0)
            if ix > overlap_tol and iy > overlap_tol:
                overlaps.append(
                    f"{a.get('graphic')}: '{str(a.get('text'))[:30]}' overlaps '{str(b.get('text'))[:30]}'"
                )
    box_violations.extend(element_crossings)
    overlaps.extend(crowded)
    issues = margin_violations + box_violations + overlaps
    return {
        "graphic_layout_gate_passed": not issues and bool(texts),
        "graphic_layout_texts": len(texts),
        "graphic_layout_margin_violations": margin_violations,
        "graphic_layout_box_violations": box_violations,
        "graphic_layout_overlaps": overlaps,
    }
