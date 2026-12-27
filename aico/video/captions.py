"""Word-level caption alignment (faster-whisper) & professional ASS karaoke subtitle generation."""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from aico.logutil import get_logger
from aico.video.models import Scene, WordTiming

log = get_logger("aico.video.captions")


def discover_bold_font() -> str:
    """Pick the sharpest bold sans font available on the host (box or GitHub Actions ubuntu)."""
    preferred = ("Montserrat", "Poppins", "DejaVu Sans", "Liberation Sans", "Arial")
    try:
        out = subprocess.check_output(["fc-list", ":", "family"], text=True, timeout=5)
        available = {line.strip().split(",")[0] for line in out.splitlines() if line.strip()}
        for name in preferred:
            if name in available:
                return name
    except Exception:
        pass
    return "DejaVu Sans"


def proportional_word_timings(scenes: list[Scene], spans: list[tuple[float, float]]) -> list[WordTiming]:
    """Deterministic fallback word timings proportional to character length inside each scene span."""
    timings: list[WordTiming] = []
    for scene, (start, end) in zip(scenes, spans):
        words = [w for w in scene.narration.split() if w.strip()]
        if not words:
            continue
        usable = max(0.3, (end - start) - 0.12)
        weights = [max(2, len(w)) for w in words]
        total_w = float(sum(weights))
        cur = start
        for word, wt in zip(words, weights):
            w_dur = usable * (wt / total_w)
            timings.append(WordTiming(word=word, start=round(cur, 3), end=round(cur + w_dur, 3)))
            cur += w_dur
    return timings


def align_words_whisper(
    wav_path: Path,
    *,
    scenes: list[Scene] | None = None,
    spans: list[tuple[float, float]] | None = None,
    model_size: str = "tiny.en",
) -> list[WordTiming]:
    """Transcribe WAV with faster-whisper (INT8 CPU) for accurate word-level timestamps."""
    if os.environ.get("AICO_VIDEO_SKIP_WHISPER", "").strip().lower() in {"1", "true", "yes"}:
        if scenes and spans:
            return proportional_word_timings(scenes, spans)
        return []
    try:
        from faster_whisper import WhisperModel

        cache_dir = Path(os.environ.get("AICO_WHISPER_DIR", "data/models/whisper"))
        cache_dir.mkdir(parents=True, exist_ok=True)
        model = WhisperModel(model_size, device="cpu", compute_type="int8", download_root=str(cache_dir))
        import wave as _wave
        import numpy as _np
        with _wave.open(str(wav_path), "rb") as _wf:
            _sr = _wf.getframerate() or 16000
            _pcm = _np.frombuffer(_wf.readframes(_wf.getnframes()), dtype=_np.int16).astype(_np.float32) / 32768.0
        if _sr != 16000 and len(_pcm) > 0:
            _new_len = int(round(len(_pcm) * 16000.0 / _sr))
            _pcm = _np.interp(_np.linspace(0, len(_pcm) - 1, _new_len), _np.arange(len(_pcm)), _pcm).astype(_np.float32)
        segments, _info = model.transcribe(_pcm, word_timestamps=True, beam_size=1, vad_filter=False)
        words: list[WordTiming] = []
        for seg in segments:
            if not seg.words:
                continue
            for w in seg.words:
                txt = (w.word or "").strip()
                if txt and w.end > w.start:
                    words.append(WordTiming(word=txt, start=round(float(w.start), 3), end=round(float(w.end), 3)))
        if len(words) >= 4:
            return words
    except Exception as exc:
        log.warning("faster-whisper alignment fallback: %s", exc)
    if scenes and spans:
        return proportional_word_timings(scenes, spans)
    return []


def _ass_time(seconds: float) -> str:
    s = max(0.0, seconds)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60.0
    return f"{h}:{m:02d}:{sec:05.2f}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass_subtitles(
    words: list[WordTiming],
    output_path: Path,
    *,
    title: str = "",
    style: str = "karaoke",
    width: int = 1080,
    height: int = 1920,
    words_per_chunk: int = 3,
) -> Path:
    """Write a broadcast-grade 1080x1920 ASS subtitle file with active-word highlighting."""
    font = discover_bold_font()
    # ASS colors are &HAABBGGRR: Gold/Amber highlight = &H004FD5FF, White = &H00FFFFFF, Black outline = &H00000000
    if width > height:
        # 16:9 landscape (YouTube long-form / documentary)
        font_size = 58 if style != "minimal" else 48
        outline = 4 if style != "minimal" else 3
        margin_v = 95
        title_font = 48
        title_margin_v = 64
        title_wrap = 34
        words_per_chunk = max(words_per_chunk, 5)
    elif width == height:
        # 1:1 square
        font_size = 64 if style != "minimal" else 52
        outline = 5 if style != "minimal" else 3
        margin_v = 130
        title_font = 48
        title_margin_v = 80
        title_wrap = 24
    else:
        # 9:16 vertical (Shorts / Reels / TikTok)
        font_size = 76 if style != "minimal" else 60
        outline = 6 if style != "minimal" else 4
        margin_v = 360  # Cleanly above YouTube Shorts / Reels bottom controls
        title_font = 54
        title_margin_v = 150
        title_wrap = 20

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},{font_size},&H00FFFFFF,&H004FD5FF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,{outline},3,2,70,70,{margin_v},1
Style: TitleCard,{font},{title_font},&H004FD5FF,&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,1,0,1,5,3,8,80,80,{title_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    if title.strip():
        wrapped_lines = textwrap.wrap(title.strip().upper()[:56], width=title_wrap, max_lines=2, placeholder="...")
        clean_title = r"\N".join(_ass_escape(line) for line in wrapped_lines)
        events.append(
            f"Dialogue: 1,0:00:00.10,0:00:02.60,TitleCard,,0,0,0,,{{\\fad(200,400)}}{clean_title}"
        )

    # Group words into crisp 3-word chunks for fast vertical readability
    chunks: list[list[WordTiming]] = []
    cur: list[WordTiming] = []
    for wt in words:
        cur.append(wt)
        ends_sentence = wt.word.endswith((".", "!", "?", ";"))
        if len(cur) >= words_per_chunk or ends_sentence:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    for chunk in chunks:
        if style == "karaoke":
            # Emit one dialogue line per active word so the active word pops in bright gold + slight scale
            for active_idx, active_w in enumerate(chunk):
                seg_start = active_w.start
                seg_end = chunk[active_idx + 1].start if active_idx + 1 < len(chunk) else active_w.end
                if seg_end <= seg_start + 0.02:
                    seg_end = seg_start + 0.08
                parts: list[str] = []
                for j, w in enumerate(chunk):
                    txt = _ass_escape(w.word.upper())
                    if j == active_idx:
                        parts.append(f"{{\\c&H004FD5FF&\\fscx108\\fscy108}}{txt}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                    else:
                        parts.append(txt)
                line = " ".join(parts)
                events.append(
                    f"Dialogue: 0,{_ass_time(seg_start)},{_ass_time(seg_end)},Caption,,0,0,0,,{line}"
                )
        else:
            seg_start = chunk[0].start
            seg_end = max(seg_start + 0.12, chunk[-1].end)
            line = " ".join(_ass_escape(w.word.upper()) for w in chunk)
            events.append(
                f"Dialogue: 0,{_ass_time(seg_start)},{_ass_time(seg_end)},Caption,,0,0,0,,{line}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path
