"""Pipeline B: Long-Video-to-Shorts clipper (Whisper -> moment scoring -> face-aware 9:16 crop -> silence trim -> captions -> QC)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from aico.llm.base import ChatMessage, LLMClient
from aico.logutil import get_logger
from aico.video.captions import align_words_whisper, build_ass_subtitles
from aico.video.models import QCReport, RenderResult, VideoSettings, WordTiming
from aico.video.qc import probe_video, run_qc

log = get_logger("aico.video.clipper")


@dataclass
class ClipCandidate:
    start: float
    end: float
    score: float
    reason: str
    title: str


def download_source_video(url: str, out_dir: Path, *, timeout: float = 120.0) -> Path:
    """Download a legally usable direct video URL or yt-dlp supported URL. Fails gracefully if blocked."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # 1. Direct media URL check
    if re.search(r"\.(mp4|mov|mkv|webm)(\?.*)?$", url, re.IGNORECASE):
        dest = out_dir / "source.mp4"
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            with client.stream("GET", url, headers={"User-Agent": "ZyberStudio/1.0"}) as resp:
                resp.raise_for_status()
                with dest.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=131072):
                        fh.write(chunk)
        return dest

    # 2. Fallback to yt-dlp for permitted platform URLs (may fail on datacenter IPs for YouTube)
    dest_tmpl = str(out_dir / "source.%(ext)s")
    cmd = [
        "yt-dlp",
        "-f",
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "--no-playlist",
        "--max-filesize",
        "250M",
        "-o",
        dest_tmpl,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "yt-dlp failed").strip()[-300:]
        raise RuntimeError(
            f"Could not download video from URL (note: YouTube often blocks datacenter IPs). Details: {msg}"
        )
    for p in sorted(out_dir.glob("source.*")):
        if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}:
            return p
    raise RuntimeError("yt-dlp finished without producing a video file.")


def _extract_audio_wav(video_path: Path, wav_path: Path) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav_path),
        ],
        check=True,
        timeout=120,
    )
    return wav_path


def _heuristic_score_segment(text: str, duration: float) -> tuple[float, str]:
    words = text.split()
    if not words:
        return 10.0, "low speech"
    wps = len(words) / max(1.0, duration)
    score = 50.0
    reasons: list[str] = []
    if 1.8 <= wps <= 3.6:
        score += 18.0
        reasons.append("strong pacing")
    if any(ch in text for ch in ("?", "!")):
        score += 12.0
        reasons.append("hook punctuation")
    hooks = ("secret", "never", "why", "how", "mistake", "truth", "actually", "shocking", "discovered", "vanished", "mystery")
    if any(h in text.lower() for h in hooks):
        score += 15.0
        reasons.append("high-retention hook keywords")
    if 15.0 <= duration <= 45.0:
        score += 10.0
    return min(100.0, score), ", ".join(reasons) or "coherent speech segment"


def select_best_moments(
    words: list[WordTiming],
    total_duration: float,
    *,
    llm: LLMClient | None = None,
    max_clips: int = 2,
    clip_len: float = 28.0,
) -> list[ClipCandidate]:
    """Identify and score the strongest non-overlapping segments for vertical Shorts."""
    if total_duration <= 16.0:
        return [ClipCandidate(start=0.0, end=round(total_duration, 2), score=80.0, reason="full short clip", title="Highlight Clip 1")]

    # Build sliding candidate windows aligned to word boundaries
    step = max(8.0, clip_len * 0.55)
    candidates: list[ClipCandidate] = []
    cur = 0.0
    idx = 1
    while cur + 10.0 < total_duration:
        end = min(total_duration, cur + clip_len)
        seg_words = [w for w in words if w.start >= cur and w.end <= end]
        text = " ".join(w.word for w in seg_words)
        h_score, reason = _heuristic_score_segment(text, end - cur)
        # Build a clean content-derived fallback title in case LLM re-ranking is unavailable
        _c_stop = {"the", "and", "for", "with", "that", "this", "from", "they", "have", "just", "then", "into", "when", "what", "your", "about", "there", "their", "really", "actually", "going", "gonna", "would", "could", "should", "because", "around", "through"}
        _kw = [re.sub(r"[^A-Za-z0-9'-]", "", w) for w in text.split()]
        _kw = [w for w in _kw if len(w) >= 4 and w.lower() not in _c_stop]
        _dedup_kw: list[str] = []
        for _w in _kw:
            if _w.lower() not in {k.lower() for k in _dedup_kw}:
                _dedup_kw.append(_w)
            if len(_dedup_kw) >= 3:
                break
        _fallback_title = (" ".join(_dedup_kw).title()[:32]) if len(_dedup_kw) >= 2 else f"Key Moment {idx}"
        candidates.append(
            ClipCandidate(
                start=round(cur, 2),
                end=round(end, 2),
                score=h_score,
                reason=reason,
                title=_fallback_title,
            )
        )
        cur += step
        idx += 1

    # Optional LLM re-ranking when available and there are multiple candidates
    if llm is not None and len(candidates) > 1 and words:
        lines = []
        for i, c in enumerate(candidates[:10]):
            seg_txt = " ".join(w.word for w in words if w.start >= c.start and w.end <= c.end)[:260]
            lines.append(f"[{i}] {c.start:.1f}s-{c.end:.1f}s: {seg_txt}")
        try:
            raw = llm.complete(
                [
                    ChatMessage(role="system", content="Return JSON array of {index, score, title, reason}."),
                    ChatMessage(
                        role="user",
                        content=(
                            f"Rank the top {max_clips} most engaging viral Short moments from these transcript windows:\n"
                            + "\n".join(lines)
                            + '\nKeep each title concise (3 to 5 words, max 32 characters, complete phrase with no ellipsis).\nRespond with ONLY JSON: [{"index": 0, "score": 92, "title": "...", "reason": "..."}]'
                        ),
                    ),
                ],
                temperature=0.3,
            )
            m = re.search(r"\[.*\]", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict) and isinstance(item.get("index"), int):
                            ci = item["index"]
                            if 0 <= ci < len(candidates):
                                candidates[ci].score = float(item.get("score", candidates[ci].score))
                                if item.get("title"):
                                    candidates[ci].title = str(item["title"]).strip().rstrip(".")[:34]
                                if item.get("reason"):
                                    candidates[ci].reason = str(item["reason"])[:80]
        except Exception as exc:
            log.warning("LLM moment scoring fallback to heuristic: %s", exc)

    # Pick top non-overlapping candidates
    candidates.sort(key=lambda c: c.score, reverse=True)
    chosen: list[ClipCandidate] = []
    for cand in candidates:
        if any(not (cand.end <= prev.start + 1.0 or cand.start >= prev.end - 1.0) for prev in chosen):
            continue
        chosen.append(cand)
        if len(chosen) >= max_clips:
            break
    chosen.sort(key=lambda c: c.start)
    return chosen or [ClipCandidate(start=0.0, end=min(total_duration, clip_len), score=70.0, reason="default opening", title="Highlight 1")]


def _detect_face_center_x(video_path: Path, start: float, end: float, src_w: int, src_h: int) -> float:
    """Use OpenCV Haar cascade face detection to find the primary speaker's normalized horizontal center."""
    try:
        import cv2

        cascade_path = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
        detector = cv2.CascadeClassifier(cascade_path)
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return 0.5
        centers: list[float] = []
        sample_times = [start + (end - start) * f for f in (0.15, 0.35, 0.55, 0.75, 0.90)]
        for ts in sample_times:
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(48, 48))
            if len(faces) > 0:
                # Pick largest face
                x, _y, w, _h = max(faces, key=lambda b: b[2] * b[3])
                centers.append((x + w * 0.5) / float(max(1, frame.shape[1])))
        cap.release()
        if centers:
            centers.sort()
            return centers[len(centers) // 2]
    except Exception as exc:
        log.warning("Face detection fallback to center crop: %s", exc)
    return 0.5


def _build_crop_filter(src_w: int, src_h: int, face_cx: float, target_w: int = 1080, target_h: int = 1920) -> str:
    """Build aspect-preserving 9:16 vertical crop filter (zero stretching)."""
    target_ar = target_w / float(target_h)  # 0.5625
    src_ar = src_w / float(max(1, src_h))
    if abs(src_ar - target_ar) < 0.03:
        return f"scale={target_w}:{target_h},setsar=1"
    if src_ar > target_ar:
        # Source is wider than 9:16 -> crop width around face_cx
        crop_h = src_h
        crop_w = int(round(src_h * target_ar))
        crop_w = max(2, min(src_w, crop_w - (crop_w % 2)))
        cx_px = int(round(face_cx * src_w))
        x0 = max(0, min(src_w - crop_w, cx_px - crop_w // 2))
        return f"crop={crop_w}:{crop_h}:{x0}:0,scale={target_w}:{target_h}:flags=lanczos,setsar=1"
    # Source is taller than 9:16 -> crop height centered
    crop_w = src_w
    crop_h = int(round(src_w / target_ar))
    crop_h = max(2, min(src_h, crop_h - (crop_h % 2)))
    y0 = max(0, (src_h - crop_h) // 2)
    return f"crop={crop_w}:{crop_h}:0:{y0},scale={target_w}:{target_h}:flags=lanczos,setsar=1"



def _speech_keep_ranges(video_path: Path, start: float, end: float, *, min_silence: float = 1.2, keep_pad: float = 0.25) -> list[tuple[float, float]]:
    """Kept ranges (relative to clip start) after removing long silences and leading/trailing dead air."""
    dur = max(0.1, end - start)
    cmd = [
        "ffmpeg", "-hide_banner", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video_path),
        "-af", f"silencedetect=n=-38dB:d={min_silence}", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    sil: list[tuple[float, float]] = []
    cur = None
    for line in proc.stderr.splitlines():
        m = re.search(r"silence_start: ([\d.]+)", line)
        if m:
            cur = float(m.group(1))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and cur is not None:
            sil.append((cur, float(m.group(1))))
            cur = None
    if cur is not None:
        sil.append((cur, dur))
    cuts: list[tuple[float, float]] = []
    for s0, s1 in sil:
        a = s0 + keep_pad if s0 > 0.05 else 0.0
        b = s1 - keep_pad if s1 < dur - 0.05 else dur
        if b - a > 0.2:
            cuts.append((a, b))
    keeps: list[tuple[float, float]] = []
    pos = 0.0
    for a, b in cuts:
        if a > pos + 0.05:
            keeps.append((pos, a))
        pos = max(pos, b)
    if pos < dur - 0.05:
        keeps.append((pos, dur))
    return keeps or [(0.0, dur)]


def _remap_words_after_cuts(words: list, keeps: list[tuple[float, float]], dur: float) -> list:
    out = []
    for w in words:
        mid = (w.start + w.end) / 2.0
        offset = 0.0
        for a, b in keeps:
            if a <= mid <= b:
                ns = max(a, w.start) - a + offset
                ne = min(b, w.end) - a + offset
                out.append(WordTiming(word=w.word, start=round(max(0.0, ns), 3), end=round(max(ns + 0.05, ne), 3)))
                break
            offset += b - a
    return out


def _build_cut_filter(keeps: list[tuple[float, float]], crop_vf: str, ass_escaped: str) -> str:
    parts = []
    for i, (a, b) in enumerate(keeps):
        parts.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]")
        parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]")
    cc = "".join(f"[v{i}][a{i}]" for i in range(len(keeps)))
    parts.append(f"{cc}concat=n={len(keeps)}:v=1:a=1[vc][ac]")
    parts.append(f"[vc]{crop_vf},ass='{ass_escaped}',setsar=1[v]")
    parts.append("[ac]loudnorm=I=-15:TP=-1.5:LRA=9[a]")
    return ";".join(parts)


def render_long_to_shorts(
    source: str | Path,
    output_dir: Path,
    *,
    llm: LLMClient | None = None,
    settings: VideoSettings | None = None,
    max_clips: int = 2,
    clip_len: float = 28.0,
) -> list[RenderResult]:
    """Run Pipeline B (Long-Video-to-Shorts) on a local file or URL."""
    cfg = settings or VideoSettings()
    output_dir.mkdir(parents=True, exist_ok=True)
    work = output_dir / ".clip_work"
    work.mkdir(parents=True, exist_ok=True)

    src_str = str(source).strip()
    if src_str.startswith(("http://", "https://")):
        video_path = download_source_video(src_str, work)
    else:
        video_path = Path(src_str)
        if not video_path.is_file():
            raise FileNotFoundError(f"Source video not found: {video_path}")

    info = probe_video(video_path)
    streams = info.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not vstream:
        raise RuntimeError("Source file has no video stream.")
    src_w = int(vstream.get("width", 1920))
    src_h = int(vstream.get("height", 1080))
    total_dur = float((info.get("format") or {}).get("duration", 0.0))

    wav_path = _extract_audio_wav(video_path, work / "source_audio.wav")
    words = align_words_whisper(wav_path)
    moments = select_best_moments(words, total_dur, llm=llm, max_clips=max_clips, clip_len=clip_len)

    results: list[RenderResult] = []
    for idx, moment in enumerate(moments, start=1):
        out_mp4 = output_dir / f"short_{idx:02d}.mp4"
        face_cx = _detect_face_center_x(video_path, moment.start, moment.end, src_w, src_h)
        crop_vf = _build_crop_filter(src_w, src_h, face_cx, cfg.width, cfg.height)

        clip_words = [
            WordTiming(
                word=w.word,
                start=round(max(0.0, w.start - moment.start), 3),
                end=round(max(0.05, w.end - moment.start), 3),
            )
            for w in words
            if w.start >= moment.start - 0.05 and w.end <= moment.end + 0.1
        ]
        ass_path = build_ass_subtitles(
            clip_words,
            work / f"clip_{idx:02d}.ass",
            title=moment.title,
            style=cfg.caption_style,
            width=cfg.width,
            height=cfg.height,
        )
        ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")

        # Cut long silences from BOTH audio and video so they stay in sync, and remap captions.
        # (The old audio-only silenceremove shortened audio but not video -> multi-second A/V drift.)
        keeps = _speech_keep_ranges(video_path, moment.start, moment.end)
        clip_words = _remap_words_after_cuts(clip_words, keeps, moment.end - moment.start)
        ass_path = build_ass_subtitles(
            clip_words,
            work / f"clip_{idx:02d}.ass",
            title=moment.title,
            style=cfg.caption_style,
            width=cfg.width,
            height=cfg.height,
        )
        ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")
        af = "loudnorm=I=-15:TP=-1.5:LRA=9"
        _dur = moment.end - moment.start
        cut_fc = ""
        if keeps and (len(keeps) > 1 or keeps[0][0] > 0.05 or keeps[0][1] < _dur - 0.05):
            cut_fc = _build_cut_filter(keeps, crop_vf, ass_escaped)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{moment.start:.3f}",
            "-to",
            f"{moment.end:.3f}",
            "-i",
            str(video_path),
            "-vf",
            f"{crop_vf},ass='{ass_escaped}',setsar=1",
            "-af",
            af,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        if cut_fc:
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{moment.start:.3f}", "-to", f"{moment.end:.3f}", "-i", str(video_path),
                "-filter_complex", cut_fc,
                "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart",
                str(out_mp4),
            ]
        subprocess.run(cmd, check=True, timeout=240)

        qc = run_qc(
            out_mp4,
            expected_width=cfg.width,
            expected_height=cfg.height,
            min_duration=5.0,
            max_duration=95.0,
            captions_path=ass_path if clip_words else None,
        )
        results.append(
            RenderResult(
                ok=qc.passed,
                output_path=out_mp4 if out_mp4.is_file() else None,
                qc=qc,
                attempts=1,
                duration=float(qc.metrics.get("duration", moment.end - moment.start)),
                scenes=1,
                script_title=moment.title,
                error="" if qc.passed else "; ".join(qc.issues),
            )
        )
    return results
