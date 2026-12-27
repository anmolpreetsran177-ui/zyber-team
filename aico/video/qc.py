"""Automated post-render Technical + Creative/Semantic Quality Control."""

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


def _run_creative_qc(
    *,
    video_path: Path,
    scenes: list[Scene] | None,
    script_text: str = "",
    title: str = "",
    hook: str = "",
    aligned_transcript: str = "",
    verify_subtitles_whisper: bool = False,
) -> tuple[int, bool, list[str], dict[str, Any]]:
    """Evaluate semantic visual relevance, historical era, duplicates, licenses, story continuity, and subtitle accuracy."""
    from aico.video.brand_graphics import is_promo_or_brand_topic, score_brand_scene_relevance
    from aico.video.semantic import (
        check_story_continuity,
        compute_dhash,
        compute_subtitle_accuracy,
        hamming_distance,
        normalize_source_key,
        verify_commercial_license,
    )

    issues: list[str] = []
    metrics: dict[str, Any] = {}
    score = 100
    hard_fail = False

    if scenes:
        rel_scores: list[int] = []
        era_failures: list[int] = []
        license_failures: list[int] = []
        fallback_scenes: list[int] = []
        vision_verified_count = 0
        brand_graphic_count = 0
        photo_visual_count = 0
        brand_headlines_seen: dict[str, list[int]] = {}

        is_promo = is_promo_or_brand_topic(title or script_text, scenes)
        for s in scenes:
            audit = s.visual_audit or {}
            rel = int(audit.get("relevance_score", 0)) if audit else 0
            # Never blindly whitelist brand graphics: verify headline & illustration match narration
            if audit.get("source") == "brand_graphics":
                brand_graphic_count += 1
                brand_meta = audit.get("brand_meta") or {}
                recomputed = score_brand_scene_relevance(s, brand_meta, topic=title or script_text)
                rel = min(rel, recomputed) if rel > 0 else recomputed
                hl_norm = re.sub(r"\s+", " ", str(brand_meta.get("rendered_headline") or "").strip().upper())
                if hl_norm:
                    brand_headlines_seen.setdefault(hl_norm, []).append(s.index)
            elif audit and not audit.get("is_fallback"):
                photo_visual_count += 1
            # If audit wasn't populated (e.g. legacy test), score conservatively
            if not audit:
                if s.image_path and s.image_path.is_file():
                    rel = 70
                else:
                    rel = 0
            rel_scores.append(rel)
            if audit.get("vision_verified"):
                vision_verified_count += 1
            if audit.get("is_fallback"):
                fallback_scenes.append(s.index)
            if audit and not audit.get("era_match", True):
                era_failures.append(s.index)
            lic = str(audit.get("license", ""))
            if audit:
                ok_lic, _ = verify_commercial_license(lic)
                if not ok_lic and not audit.get("commercial_safe", False):
                    license_failures.append(s.index)

        avg_rel = round(sum(rel_scores) / max(1, len(rel_scores)), 1)
        min_rel = min(rel_scores) if rel_scores else 0
        metrics["visual_relevance_avg"] = avg_rel
        metrics["visual_relevance_min"] = min_rel
        metrics["vision_verified_scenes"] = vision_verified_count
        metrics["fallback_scenes"] = fallback_scenes
        metrics["photo_visuals"] = photo_visual_count
        metrics["brand_graphic_visuals"] = brand_graphic_count

        # Block repeated brand headlines across scenes
        dup_headlines = {hl: idxs for hl, idxs in brand_headlines_seen.items() if len(idxs) > 1}
        metrics["duplicate_brand_headlines"] = len(dup_headlines)
        if dup_headlines:
            hl_str = ", ".join(f"'{hl}'({idxs})" for hl, idxs in list(dup_headlines.items())[:3])
            issues.append(f"duplicate brand headline(s) across scenes: {hl_str}")
            score -= min(25, len(dup_headlines) * 15)

        # Visual relevance directly drives creative score (no inflation!)
        if avg_rel < 85:
            penalty = min(40, int(round((85 - avg_rel) * 0.9)))
            score -= penalty
        low_scenes = [s.index for s, r in zip(scenes, rel_scores) if r < 60]
        if low_scenes:
            issues.append(f"low visual relevance (<60) on scene(s) {low_scenes}")
            score -= min(25, len(low_scenes) * 8)
            if len(low_scenes) > max(1, len(scenes) // 3):
                hard_fail = True

        if fallback_scenes:
            # Procedural blur fallback must NEVER pass in commercial promos/ads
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

        # Perceptual hash + near-black exposure check across scene images
        dhashes: list[tuple[int, int]] = []
        near_black_scenes: list[int] = []
        try:
            import numpy as _np
            from PIL import Image

            for s in scenes:
                if s.image_path and s.image_path.is_file():
                    with Image.open(s.image_path) as im:
                        dhashes.append((s.index, compute_dhash(im)))
                        # Check photo scenes for severely underexposed / near-black visuals
                        if (s.visual_audit or {}).get("source") != "brand_graphics":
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

        dup_pairs: list[tuple[int, int, int]] = []
        consecutive_dups: list[tuple[int, int]] = []
        for i in range(len(dhashes)):
            for j in range(i + 1, len(dhashes)):
                dist = hamming_distance(dhashes[i][1], dhashes[j][1])
                if dist <= 6:
                    dup_pairs.append((dhashes[i][0], dhashes[j][0], dist))
                    if abs(dhashes[j][0] - dhashes[i][0]) == 1:
                        consecutive_dups.append((dhashes[i][0], dhashes[j][0]))

        # Also check duplicate source file title / URL (allowing non-consecutive intentional re-crops)
        source_dup_pairs: list[tuple[int, int, str]] = []
        scene_keys: list[tuple[int, str, bool]] = []
        for s in scenes:
            audit = s.visual_audit or {}
            skey = str(audit.get("source_key") or "").strip()
            if not skey and (audit.get("url") or s.source_credit):
                skey = normalize_source_key(
                    title=str(audit.get("source_title") or ""),
                    url=str(audit.get("url") or ""),
                )
            if skey:
                scene_keys.append((s.index, skey, bool(audit.get("is_recrop", False))))

        key_occurrences: dict[str, list[int]] = {}
        for idx_s, sk, _ in scene_keys:
            key_occurrences.setdefault(sk, []).append(idx_s)

        for i in range(len(scene_keys)):
            for j in range(i + 1, len(scene_keys)):
                idx_a, key_a, recrop_a = scene_keys[i]
                idx_b, key_b, recrop_b = scene_keys[j]
                if key_a == key_b:
                    is_consec = abs(idx_b - idx_a) == 1
                    if is_consec:
                        source_dup_pairs.append((idx_a, idx_b, "consecutive_same_source"))
                        consecutive_dups.append((idx_a, idx_b))
                    elif not (recrop_a or recrop_b):
                        source_dup_pairs.append((idx_a, idx_b, "duplicate_source_asset"))

        for sk, idxs in key_occurrences.items():
            if len(idxs) > 2:
                source_dup_pairs.append((idxs[0], idxs[2], "excessive_source_reuse"))

        metrics["duplicate_visual_pairs"] = len(dup_pairs)
        metrics["duplicate_source_pairs"] = len(source_dup_pairs)
        if dup_pairs:
            pair_str = ", ".join(f"S{a}&S{b}(d={d})" for a, b, d in dup_pairs[:4])
            issues.append(f"perceptual duplicate visuals detected: {pair_str}")
            score -= min(25, len(dup_pairs) * 12)
        if source_dup_pairs:
            src_str = ", ".join(f"S{a}&S{b}({why})" for a, b, why in source_dup_pairs[:4])
            issues.append(f"duplicate source asset visuals detected: {src_str}")
            score -= min(25, len(source_dup_pairs) * 12)
        if consecutive_dups:
            hard_fail = True

        # Story continuity
        cont = check_story_continuity(scenes, title=title, hook=hook)
        metrics["story_continuity_score"] = cont["score"]
        metrics["story_cohesion"] = cont.get("cohesion", 1.0)
        if cont["issues"]:
            issues.extend(cont["issues"])
            score -= max(0, (100 - cont["score"]) // 2)

    # Subtitle accuracy check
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

    # Honest scoring for all-graphics commercial promos: cap at 88 when 0 live B-roll photos were mixed in
    if scenes and is_promo and brand_graphic_count == len(scenes) and photo_visual_count == 0 and len(scenes) >= 4:
        metrics["all_graphics_promo_cap"] = 88
        score = min(score, 88)

    score = max(0, min(100, score))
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
    """Verify rendered MP4 meets BOTH technical AND creative/semantic quality standards."""
    issues: list[str] = []
    metrics: dict[str, Any] = {}
    tech_score = 100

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
        )

    size_bytes = video_path.stat().st_size
    metrics["size_bytes"] = size_bytes
    metrics["size_mb"] = round(size_bytes / (1024 * 1024), 2)
    if size_bytes < 50_000:
        issues.append(f"file too small ({size_bytes} bytes)")
        tech_score -= 40
    # 50MB limit applies strictly to Telegram bots; for long-form 16:9 (>90s), allow up to 200MB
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
        tech_score -= 40
    else:
        metrics["audio_codec"] = astream.get("codec_name", "")
        metrics["sample_rate"] = int(astream.get("sample_rate", 0))

    fmt_dur = float((info.get("format") or {}).get("duration", 0.0))
    v_dur = float(vstream.get("duration", fmt_dur)) if vstream else 0.0
    a_dur = float(astream.get("duration", fmt_dur)) if astream else 0.0
    metrics["duration"] = round(fmt_dur, 2)
    metrics["av_sync_diff"] = round(abs(v_dur - a_dur), 3)

    if fmt_dur < min_duration:
        issues.append(f"duration {fmt_dur:.1f}s < min {min_duration:.1f}s")
        tech_score -= 25
    elif fmt_dur > max_duration:
        issues.append(f"duration {fmt_dur:.1f}s > max {max_duration:.1f}s")
        tech_score -= 15

    if vstream and astream and abs(v_dur - a_dur) > 0.6:
        issues.append(f"A/V sync drift {abs(v_dur - a_dur):.2f}s > 0.6s")
        tech_score -= 25

    if captions_path is not None:
        if not captions_path.is_file() or "Dialogue:" not in captions_path.read_text(encoding="utf-8", errors="ignore"):
            issues.append("captions file missing or empty")
            tech_score -= 20
        else:
            metrics["captions"] = "burned-in ASS"

    if astream:
        lufs = _measure_lufs(video_path)
        if lufs is not None:
            metrics["lufs"] = round(lufs, 2)
            if lufs < -22.0 or lufs > -10.0:
                issues.append(f"loudness {lufs:.1f} LUFS out of target range [-22, -10]")
                tech_score -= 15
        silences = _detect_long_silence(video_path)
        metrics["long_silences"] = len(silences)
        if silences:
            issues.append(f"detected {len(silences)} long silence(s) >= 2.0s (max {max(silences):.1f}s)")
            tech_score -= 15

    if vstream:
        blacks = _detect_black_frames(video_path)
        metrics["black_segments"] = len(blacks)
        if blacks:
            issues.append(f"detected {len(blacks)} black-frame segment(s) >= 0.45s (max {max(blacks):.1f}s)")
            tech_score -= 25

    tech_score = max(0, tech_score)
    tech_passed = tech_score >= 75 and not any(
        k in " ".join(issues) for k in ("missing", "resolution", "black-frame", "file too small")
    )

    # Creative / Semantic QC (runs whenever scenes or script_text are provided)
    if scenes is not None or script_text.strip():
        creative_score, creative_passed, creative_issues, creative_metrics = _run_creative_qc(
            video_path=video_path,
            scenes=scenes,
            script_text=script_text,
            title=title,
            hook=hook,
            aligned_transcript=aligned_transcript,
            verify_subtitles_whisper=verify_subtitles_whisper,
        )
        metrics.update(creative_metrics)
        overall_score = min(tech_score, creative_score)
        overall_passed = tech_passed and creative_passed
    else:
        creative_score = tech_score
        creative_passed = tech_passed
        creative_issues = []
        overall_score = tech_score
        overall_passed = tech_passed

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
    )
