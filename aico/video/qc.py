"""Automated post-render Quality Control using ffprobe and ffmpeg filters."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from aico.video.models import QCReport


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


def run_qc(
    video_path: Path,
    *,
    expected_width: int = 1080,
    expected_height: int = 1920,
    min_duration: float = 8.0,
    max_duration: float = 120.0,
    captions_path: Path | None = None,
) -> QCReport:
    """Verify rendered MP4 meets professional quality standards."""
    issues: list[str] = []
    metrics: dict[str, Any] = {}
    score = 100

    if not video_path.is_file():
        return QCReport(passed=False, score=0, issues=["output file does not exist"], metrics=metrics)

    size_bytes = video_path.stat().st_size
    metrics["size_bytes"] = size_bytes
    metrics["size_mb"] = round(size_bytes / (1024 * 1024), 2)
    if size_bytes < 50_000:
        issues.append(f"file too small ({size_bytes} bytes)")
        score -= 40
    if size_bytes > 50 * 1024 * 1024:
        issues.append(f"file exceeds Telegram 50MB sendVideo limit ({metrics['size_mb']} MB)")
        score -= 20

    try:
        info = probe_video(video_path)
    except Exception as exc:
        return QCReport(passed=False, score=0, issues=[f"ffprobe failed: {exc}"], metrics=metrics)

    streams = info.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if not vstream:
        issues.append("missing video stream")
        score -= 50
    else:
        w = int(vstream.get("width", 0))
        h = int(vstream.get("height", 0))
        metrics["width"] = w
        metrics["height"] = h
        metrics["video_codec"] = vstream.get("codec_name", "")
        if w != expected_width or h != expected_height:
            issues.append(f"resolution {w}x{h} != {expected_width}x{expected_height}")
            score -= 35
        sar = str(vstream.get("sample_aspect_ratio", "1:1"))
        if sar not in ("1:1", "0:1", "N/A", ""):
            issues.append(f"non-square pixel aspect ratio {sar} (possible stretching)")
            score -= 20

    if not astream:
        issues.append("missing audio stream")
        score -= 40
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
        score -= 25
    elif fmt_dur > max_duration:
        issues.append(f"duration {fmt_dur:.1f}s > max {max_duration:.1f}s")
        score -= 15

    if vstream and astream and abs(v_dur - a_dur) > 0.6:
        issues.append(f"A/V sync drift {abs(v_dur - a_dur):.2f}s > 0.6s")
        score -= 25

    if captions_path is not None:
        if not captions_path.is_file() or "Dialogue:" not in captions_path.read_text(encoding="utf-8", errors="ignore"):
            issues.append("captions file missing or empty")
            score -= 20
        else:
            metrics["captions"] = "burned-in ASS"

    if astream:
        lufs = _measure_lufs(video_path)
        if lufs is not None:
            metrics["lufs"] = round(lufs, 2)
            if lufs < -22.0 or lufs > -10.0:
                issues.append(f"loudness {lufs:.1f} LUFS out of target range [-22, -10]")
                score -= 15
        silences = _detect_long_silence(video_path)
        metrics["long_silences"] = len(silences)
        if silences:
            issues.append(f"detected {len(silences)} long silence(s) >= 2.0s (max {max(silences):.1f}s)")
            score -= 15

    if vstream:
        blacks = _detect_black_frames(video_path)
        metrics["black_segments"] = len(blacks)
        if blacks:
            issues.append(f"detected {len(blacks)} black-frame segment(s) >= 0.45s (max {max(blacks):.1f}s)")
            score -= 25

    score = max(0, score)
    passed = score >= 75 and not any(
        k in " ".join(issues) for k in ("missing", "resolution", "black-frame", "file too small")
    )
    return QCReport(passed=passed, score=score, issues=issues, metrics=metrics)
