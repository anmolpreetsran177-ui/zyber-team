"""Word-level caption alignment (faster-whisper) & professional ASS karaoke subtitle generation."""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import textwrap
from pathlib import Path
from typing import Any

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



def _merge_dangling_punctuation(words: list[WordTiming]) -> list[WordTiming]:
    """Attach split numeric/punctuation tokens like ',500' or "'s" back onto the previous word."""
    merged: list[WordTiming] = []
    for wt in words:
        tok = wt.word.strip()
        if not tok:
            continue
        is_dangling = (
            bool(merged)
            and (
                tok[0] in ",.!?;:%"
                or re.fullmatch(r"['’](?:s|t|re|ve|ll|d|m)", tok, re.IGNORECASE) is not None
            )
        )
        if is_dangling:
            prev = merged[-1]
            merged[-1] = WordTiming(
                word=f"{prev.word}{tok}",
                start=prev.start,
                end=max(prev.end, wt.end),
            )
        else:
            merged.append(WordTiming(word=tok, start=wt.start, end=wt.end))
    return merged


def reconcile_words_with_script(
    whisper_words: list[WordTiming],
    scenes: list[Scene],
    spans: list[tuple[float, float]],
) -> list[WordTiming]:
    """Map Whisper word-level timestamps onto the exact ground-truth script words to eliminate ASR typos."""
    prop = proportional_word_timings(scenes, spans)
    if not prop:
        return _merge_dangling_punctuation(whisper_words)
    clean_hyp = _merge_dangling_punctuation(whisper_words)
    if not clean_hyp:
        return prop

    def _norm(w: str) -> str:
        return re.sub(r"[^a-z0-9]", "", w.lower())

    ref_norm = [_norm(w.word) for w in prop]
    hyp_norm = [_norm(w.word) for w in clean_hyp]

    matcher = difflib.SequenceMatcher(None, ref_norm, hyp_norm, autojunk=False)
    # If Whisper output is wildly mismatched (<35% token ratio), keep proportional timings safely
    if matcher.ratio() < 0.35:
        return prop

    out: list[WordTiming | None] = [None] * len(prop)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                hw = clean_hyp[j1 + k]
                out[i1 + k] = WordTiming(word=prop[i1 + k].word, start=hw.start, end=hw.end)
        elif tag == "replace":
            # Distribute the exact Whisper window [j1..j2) across the script words [i1..i2)
            win_start = clean_hyp[j1].start
            win_end = max(win_start + 0.08 * max(1, i2 - i1), clean_hyp[j2 - 1].end)
            weights = [max(2, len(prop[idx].word)) for idx in range(i1, i2)]
            total_w = float(sum(weights))
            cur = win_start
            for idx, wt in zip(range(i1, i2), weights):
                dur = (win_end - win_start) * (wt / total_w)
                out[idx] = WordTiming(word=prop[idx].word, start=round(cur, 3), end=round(cur + dur, 3))
                cur += dur

    # Fill any deleted (unmatched) script words smoothly between neighboring matched timestamps
    i = 0
    while i < len(out):
        if out[i] is not None:
            i += 1
            continue
        run_start = i
        while i < len(out) and out[i] is None:
            i += 1
        run_end = i
        left_t = out[run_start - 1].end if run_start > 0 and out[run_start - 1] is not None else prop[run_start].start
        right_t = out[run_end].start if run_end < len(out) and out[run_end] is not None else prop[run_end - 1].end
        if right_t <= left_t + 0.05:
            right_t = left_t + 0.16 * (run_end - run_start)
        weights = [max(2, len(prop[idx].word)) for idx in range(run_start, run_end)]
        total_w = float(sum(weights))
        cur = left_t
        for idx, wt in zip(range(run_start, run_end), weights):
            dur = (right_t - left_t) * (wt / total_w)
            out[idx] = WordTiming(word=prop[idx].word, start=round(cur, 3), end=round(cur + dur, 3))
            cur += dur

    # Guarantee monotonic, positive-duration timings
    final: list[WordTiming] = []
    for item in out:
        assert item is not None
        st = item.start
        en = item.end
        if final and st < final[-1].start:
            st = final[-1].end
        if en <= st + 0.02:
            en = round(st + 0.08, 3)
        final.append(WordTiming(word=item.word, start=round(st, 3), end=round(en, 3)))
    if any(w.end - w.start > 2.5 for w in final):
        log.warning("stretched ASR word timing detected; using proportional scene timings")
        return clamp_stretched_words(prop)
    return clamp_stretched_words(final)


def clamp_stretched_words(
    words: list[WordTiming],
    *,
    max_word_sec: float = 1.4,
) -> list[WordTiming]:
    """Defence in depth against a stretched ASR word holding one caption for seconds.

    If any word lasts longer than 2.5s (the stuck-caption signature) and scene spans are known,
    the whole track falls back to proportional per-scene timings, which follow the real audio.
    Otherwise any word longer than max_word_sec is trimmed to that length."""
    if not words:
        return words
    out: list[WordTiming] = []
    for i, w in enumerate(words):
        end = w.end
        if end - w.start > max_word_sec:
            end = w.start + max_word_sec
        out.append(WordTiming(word=w.word, start=w.start, end=round(end, 3)))
    return out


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
        # No initial_prompt: on short TTS narration tiny.en treated the prompt as already decoded and
        # skipped the opening words, emitting a few stretched words (e.g. "their" 0.26-4.8s,
        # "beds." 4.8-14.32s). Reconciliation then squeezed the skipped script words into the start
        # and the stretched word held one caption on screen for 5-8s across several scenes (P7 bug).
        prompt_txt = None
        segments, _info = model.transcribe(
            _pcm,
            word_timestamps=True,
            beam_size=1,
            vad_filter=False,
            initial_prompt=prompt_txt,
        )
        words: list[WordTiming] = []
        for seg in segments:
            if not seg.words:
                continue
            for w in seg.words:
                txt = (w.word or "").strip()
                if txt and w.end > w.start:
                    words.append(WordTiming(word=txt, start=round(float(w.start), 3), end=round(float(w.end), 3)))
        words = _merge_dangling_punctuation(words)
        if len(words) >= 4:
            if scenes and spans:
                return reconcile_words_with_script(words, scenes, spans)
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


_DANGLING_END_WORDS = frozenset(
    {
        "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with", "from",
        "into", "onto", "over", "under", "through", "between", "about",
        "and", "or", "but", "nor", "so", "yet", "as", "that", "which", "who", "whose",
        "was", "were", "is", "are", "am", "be", "been", "being",
        "has", "have", "had", "do", "does", "did", "will", "would", "shall", "should",
        "can", "could", "may", "might", "must",
        "my", "your", "his", "her", "its", "our", "their", "this", "these", "those",
    }
)


def is_dangling_caption_chunk(text: str) -> bool:
    """Return True if a caption chunk ends on a dangling function/auxiliary word (e.g. 'ALCOHOL BARRELS WAS')."""
    stripped = (text or "").strip()
    if not stripped:
        return False
    if stripped.endswith((".", "!", "?", ";", ":")):
        return False
    tokens = stripped.split()
    if len(tokens) < 2:
        return False
    last_clean = re.sub(r"[^a-zA-Z']", "", tokens[-1]).lower()
    return last_clean in _DANGLING_END_WORDS


def _repair_name_list_chunks(
    chunks: list[list[WordTiming]],
    *,
    max_chunk_chars: int,
) -> list[list[WordTiming]]:
    """Keep coordinated name lists together.

    "Frank Morris | and brothers John | and Clarence Anglin" leaves the fragment
    "AND BROTHERS JOHN". When the two list chunks fit together (slightly longer
    chunks are fine, the font auto-shrinks), merge them: "AND BROTHERS JOHN AND
    CLARENCE ANGLIN"."""
    out = [list(c) for c in chunks]
    # A verb glued onto the end of the second name ("... ANGLIN DUG") is split off first.
    for k in range(1, len(out)):
        c = out[k]
        if (
            len(c) >= 3
            and c[0].word.lower().strip(",") == "and"
            and not c[-1].word[:1].isupper()
            and c[-2].word[:1].isupper()
        ):
            out.insert(k + 1, [c[-1]])
            out[k] = c[:-1]
    i = 0
    while i < len(out) - 1:
        cur, nxt = out[i], out[i + 1]
        if (
            len(cur) >= 2
            and nxt
            and cur[0].word.lower().strip(",") == "and"
            and nxt[0].word.lower().strip(",") == "and"
            and cur[-1].word[:1].isupper()
            and not cur[-1].word.endswith((".", ",", "!", "?"))
            and any(w.word[:1].isupper() for w in nxt[1:])
        ):
            merged = cur + nxt
            if len(merged) <= 6 and len(" ".join(w.word for w in merged)) <= max_chunk_chars + 20:
                out[i] = merged
                del out[i + 1]
                continue
        i += 1
    return [c for c in out if c]


def _repair_dangling_chunks(
    chunks: list[list[WordTiming]],
    cuts: list[float],
    *,
    max_chunk_chars: int,
) -> list[list[WordTiming]]:
    """A chunk ending on a function word ("WISH THAT", "AND WE") reads as broken.

    Merge it with the next chunk in the same scene when that fits; otherwise move the
    trailing function word(s) to the start of the next chunk."""

    def scene_of(w: WordTiming) -> int:
        mid = (w.start + min(w.end, w.start + 0.6)) / 2.0
        return sum(1 for c in cuts if mid >= c)

    def txt(c: list[WordTiming]) -> str:
        return " ".join(w.word for w in c)

    out = [list(c) for c in chunks]
    i = 0
    while i < len(out) - 1:
        c, nxt = out[i], out[i + 1]
        if is_dangling_caption_chunk(txt(c)) and scene_of(c[-1]) == scene_of(nxt[0]):
            merged = c + nxt
            if len(merged) <= 5 and len(txt(merged)) <= max_chunk_chars + 6:
                out[i] = merged
                del out[i + 1]
                continue
            moved = list(c)
            carry: list[WordTiming] = []
            while len(moved) > 1 and is_dangling_caption_chunk(txt(moved)):
                carry.insert(0, moved.pop())
            if carry and (len(moved) >= 2 or not is_dangling_caption_chunk(txt(moved) + " x")):
                out[i] = moved
                out[i + 1] = carry + nxt
        i += 1
    return out


def _merge_list_items(chunks: list[list[WordTiming]], cuts: list[float], *, max_chunk_chars: int) -> list[list[WordTiming]]:
    """Join short comma-separated list items ("his wife," + "his daughter,") into one caption."""
    def scene_of(w: WordTiming) -> int:
        mid = (w.start + min(w.end, w.start + 0.6)) / 2.0
        return sum(1 for c in cuts if mid >= c)

    out = [list(c) for c in chunks]
    i = 0
    while i < len(out) - 1:
        a, b = out[i], out[i + 1]
        if (
            a[-1].word.endswith(",")
            and len(a) <= 3
            and len(b) <= 3
            and scene_of(a[-1]) == scene_of(b[0])
            and len(" ".join(w.word for w in a + b)) <= max_chunk_chars + 12
        ):
            out[i] = a + b
            del out[i + 1]
            continue
        i += 1
    return out


def _merge_orphan_chunks(
    chunks: list[list[WordTiming]],
    cuts: list[float],
    *,
    max_chunk_chars: int,
) -> list[list[WordTiming]]:
    """Fold one-word orphan chunks ("AND", "AS", "DUG", "FRANK") into a neighbour in the same scene."""

    def scene_of(w: WordTiming) -> int:
        mid = (w.start + min(w.end, w.start + 0.6)) / 2.0
        return sum(1 for c in cuts if mid >= c)

    def orphan(c: list[WordTiming]) -> bool:
        return len(c) == 1 and not c[0].word.endswith((".", "!", "?"))

    out = [list(c) for c in chunks]
    changed = True
    while changed:
        changed = False
        for i, c in enumerate(out):
            if not orphan(c):
                continue
            prev = out[i - 1] if i > 0 else None
            nxt = out[i + 1] if i + 1 < len(out) else None
            opts = []
            conj = c[0].word.lower().strip(",") in _DANGLING_END_WORDS
            if prev and not conj and scene_of(prev[-1]) == scene_of(c[0]) and not prev[-1].word.endswith((".", "!", "?", ";")):
                opts.append((len(prev), "prev"))
            if nxt and scene_of(nxt[0]) == scene_of(c[0]):
                opts.append((len(nxt), "next"))
            if not opts:
                continue
            opts.sort()
            for _, side in opts:
                if side == "prev":
                    merged = prev + c
                    if len(merged) <= 5 and len(" ".join(w.word for w in merged)) <= max_chunk_chars + 8:
                        out[i - 1] = merged
                        del out[i]
                        changed = True
                        break
                else:
                    merged = c + nxt
                    if len(merged) <= 5 and len(" ".join(w.word for w in merged)) <= max_chunk_chars + 10:
                        out[i + 1] = merged
                        del out[i]
                        changed = True
                        break
            if changed:
                break
    return out


_NUMBER_WORDS = frozenset({
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "thousand", "million", "billion", "half",
})
_PHRASE_STARTERS = frozenset({
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with", "from", "into",
    "onto", "over", "under", "through", "and", "or", "but", "nor", "so", "as", "that",
    "which", "who", "not", "than",
})
_MODIFIERS = frozenset({
    "sharpened", "industrial", "dummy", "green", "own", "freshly", "slow", "busy", "last",
    "original", "many", "second", "first", "new", "old", "whole", "entire", "very", "more",
    "most", "much", "few", "several", "every", "each", "no", "all", "some", "any", "other",
    "same", "only", "just", "still", "never", "also",
})


def _clean(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", (word or "").lower())


def _bad_end(word: str, nxt: str | None) -> bool:
    """True if a caption should not end on this word (function word, number word, modifier)."""
    if word.endswith((".", "!", "?", ";", ":", ",")):
        return False
    c = _clean(word)
    if c in _DANGLING_END_WORDS or c in _NUMBER_WORDS or c in _MODIFIERS or c.isdigit():
        return True
    if c in {"not", "just", "very", "you", "they", "we", "he", "she", "it", "i"}:
        return True
    return False


def _phrase_chunks(
    words: list[WordTiming],
    *,
    max_chunk_chars: int,
    max_words: int = 5,
) -> list[list[WordTiming]]:
    """Split a scene's words into 2-4 word phrase units that end on a content word.

    Dynamic programming over break points: penalises ending on function words,
    number words and modifiers, favours breaks before phrase starters (prepositions,
    conjunctions, articles) and after punctuation."""
    n = len(words)
    if n == 0:
        return []
    limit = max_chunk_chars + 16
    INF = float("inf")
    best = [INF] * (n + 1)
    prev = [-1] * (n + 1)
    best[0] = 0.0
    for i in range(n):
        if best[i] == INF:
            continue
        for L in range(1, min(max_words + 1, n - i) + 1):
            j = i + L
            seg = words[i:j]
            chars = len(" ".join(w.word for w in seg))
            if chars > limit and L > 1:
                break
            last = seg[-1].word
            nxt = words[j].word if j < n else None
            cost = 0.0
            if L == 1:
                cost += 0.6 if last.endswith((".", "!", "?")) else 3.0
            elif L == 2:
                cost += 0.2
            elif L == 3:
                cost += 0.0
            elif L == 4:
                cost += 0.3
            else:
                cost += 1.2
            if j < n:
                if _bad_end(last, nxt):
                    cost += 12.0
                lc, nc0 = _clean(last), _clean(nxt)
                if (lc in _NUMBER_WORDS or lc.isdigit()) and (nc0 in _NUMBER_WORDS or nc0.isdigit()):
                    cost += 20.0
                if (lc in _NUMBER_WORDS or lc.isdigit()) and nc0 in {
                    "dollars", "dollar", "percent", "years", "year", "hours", "days", "cents", "people", "prisoners",
                }:
                    cost += 20.0
                # Titles stay with the name that follows ("But Captain Benjamin Briggs").
                if lc in {"captain", "mr", "mrs", "dr", "president", "general", "sir"}:
                    cost += 12.0
                if nc0 in {"it", "them", "him", "her", "us", "me"}:
                    cost += 4.0
                # Keep names together ("Mary Celeste") and dates together ("June 1962").
                if last[:1].isupper() and nxt[:1].isupper() and i + L > 0 and not last.endswith((",", ".")):
                    cost += 6.0
                if nc0.isdigit() or (nxt[:1].isdigit()):
                    cost += 10.0
                # A chunk should not start with a bare number word split from its phrase.
                if nc0 in _NUMBER_WORDS and lc not in _PHRASE_STARTERS:
                    cost += 3.0
                if last.endswith((".", "!", "?", ";", ":", ",")):
                    cost -= 3.0
                nc = _clean(nxt)
                if nc in _PHRASE_STARTERS and not _bad_end(last, nxt):
                    cost -= 1.5
                # keep a leading conjunction/article with its phrase: penalise starting a chunk with content after splitting
                if _clean(seg[0].word) in {"and", "but", "or"} and L == 1:
                    cost += 4.0
            if best[i] + cost < best[j]:
                best[j] = best[i] + cost
                prev[j] = i
    out: list[list[WordTiming]] = []
    j = n
    while j > 0:
        i = prev[j]
        if i < 0:
            i = j - 1
        out.append(list(words[i:j]))
        j = i
    return out[::-1]


def _group_words_into_safe_chunks(
    words: list[WordTiming],
    *,
    words_per_chunk: int,
    max_chunk_chars: int,
) -> list[list[WordTiming]]:
    """Group words into readable, grammar-aware chunks that never overflow or end on dangling auxiliaries."""
    raw_chunks: list[list[WordTiming]] = []
    cur: list[WordTiming] = []
    cur_chars = 0
    for wt in words:
        wlen = len(wt.word.strip())
        projected = cur_chars + (1 if cur else 0) + wlen
        if cur and (len(cur) >= words_per_chunk or projected > max_chunk_chars):
            raw_chunks.append(cur)
            cur = []
            cur_chars = 0
        cur.append(wt)
        cur_chars += (1 if len(cur) > 1 else 0) + wlen
        ends_sentence = wt.word.endswith((".", "!", "?", ";"))
        if len(cur) >= words_per_chunk or ends_sentence or cur_chars >= max_chunk_chars:
            raw_chunks.append(cur)
            cur = []
            cur_chars = 0
    if cur:
        raw_chunks.append(cur)

    # Grammar-repair pass: shift trailing dangling function/auxiliary word into the next chunk
    # (fixes broken chunks like "ALCOHOL BARRELS WAS" -> "ALCOHOL BARRELS" + "WAS STILL INTACT")
    chunks: list[list[WordTiming]] = [list(c) for c in raw_chunks if c]
    i = 0
    while i < len(chunks) - 1:
        ch = chunks[i]
        joined = " ".join(w.word for w in ch)
        if len(ch) >= 2 and is_dangling_caption_chunk(joined):
            moved = ch.pop()
            nxt = chunks[i + 1]
            nxt_len = len(" ".join([moved.word] + [w.word for w in nxt]))
            if len(nxt) < words_per_chunk + 1 and nxt_len <= max_chunk_chars + 6:
                nxt.insert(0, moved)
            else:
                chunks.insert(i + 1, [moved])
            continue
        i += 1
    return [c for c in chunks if c]


def audit_ass_readability(ass_path: Path, *, width: int = 1080, height: int = 1920) -> dict[str, Any]:
    """Audit an ASS subtitle file for mobile font size (6-8% in 9:16), safe lower-third placement,
    strong box/outline contrast, max 2 lines, line length, and dangling grammar chunks."""
    if not ass_path.is_file():
        return {
            "score": 100,
            "passed": True,
            "issues": [],
            "dangling_chunks": [],
            "max_line_chars": 0,
            "font_size": 0,
            "font_size_pct": 0.0,
            "margin_v": 0,
            "alignment": 2,
            "border_style": 1,
            "max_lines_per_event": 0,
            "size_gate_passed": True,
            "placement_gate_passed": True,
            "contrast_gate_passed": True,
            "max_lines_gate_passed": True,
            "duplicate_caption_gate_passed": True,
            "duplicate_caption_events": [],
        }

    text = ass_path.read_text(encoding="utf-8", errors="replace")
    font_size = 0
    outline = 0.0
    border_style = 1
    alignment = 2
    margin_v = 0
    primary_col = ""
    outline_col = ""
    for line in text.splitlines():
        if line.startswith(("Style: Caption,", "Style: Default,")):
            parts = line.split(",")
            if len(parts) >= 22:
                try:
                    font_size = int(float(parts[2]))
                except ValueError:
                    pass
                primary_col = parts[3].strip().upper()
                outline_col = parts[5].strip().upper()
                try:
                    border_style = int(float(parts[15]))
                except ValueError:
                    pass
                try:
                    outline = float(parts[16])
                except ValueError:
                    pass
                try:
                    alignment = int(float(parts[18]))
                except ValueError:
                    pass
                try:
                    margin_v = int(float(parts[21]))
                except ValueError:
                    pass
            break

    # Extract unique caption chunks from Caption/Default Dialogue lines (ignoring TitleCard)
    seen_chunks: list[str] = []
    seen_set: set[str] = set()
    max_line_chars = 0
    max_lines_per_event = 0
    min_override_fs = font_size
    for line in text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10 or parts[3].strip() not in ("Caption", "Default"):
            continue
        raw_txt = parts[9]
        for m in re.finditer(r"\\fs(\d+(?:\.\d+)?)", raw_txt):
            try:
                ov = int(float(m.group(1)))
                if ov > 0 and (min_override_fs == 0 or ov < min_override_fs):
                    min_override_fs = ov
            except ValueError:
                pass
        clean_lines = [re.sub(r"\{[^}]*\}", "", seg).strip() for seg in raw_txt.split("\\N")]
        non_empty_lines = [cl for cl in clean_lines if cl]
        if len(non_empty_lines) > max_lines_per_event:
            max_lines_per_event = len(non_empty_lines)
        for cl in non_empty_lines:
            if len(cl) > max_line_chars:
                max_line_chars = len(cl)
        chunk_plain = re.sub(r"\s+", " ", " ".join(non_empty_lines)).strip()
        if chunk_plain and chunk_plain not in seen_set:
            seen_set.add(chunk_plain)
            seen_chunks.append(chunk_plain)

    dangling_chunks = [c for c in seen_chunks[:-1] if is_dangling_caption_chunk(c)]

    # Duplicate-caption gate: (a) identical text on two lines of one event, (b) two caption events
    # visible at the same time (overlapping time ranges) -> stacked duplicate captions on one frame.
    def _plain(seg: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", seg)).strip().upper()

    cap_events: list[tuple[float, float, list[str]]] = []
    for line in text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10 or parts[3].strip() not in ("Caption", "Default"):
            continue
        try:
            st, en = _ass_to_seconds(parts[1]), _ass_to_seconds(parts[2])
        except ValueError:
            continue
        cap_events.append((st, en, [_plain(seg) for seg in parts[9].split("\\N")]))
    duplicate_caption_events: list[str] = []
    for st, en, lines_ in cap_events:
        nonempty = [x for x in lines_ if x]
        if len(nonempty) != len(set(nonempty)):
            duplicate_caption_events.append(f"same line twice in one caption at {st:.2f}s: '{' / '.join(nonempty)}'")
    ordered = sorted(cap_events, key=lambda e: (e[0], e[1]))
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            if ordered[j][0] >= ordered[i][1] - 0.005:
                break
            if min(ordered[i][1], ordered[j][1]) - max(ordered[i][0], ordered[j][0]) > 0.005:
                a_txt = " ".join(x for x in ordered[i][2] if x)
                b_txt = " ".join(x for x in ordered[j][2] if x)
                duplicate_caption_events.append(
                    f"overlapping captions at {ordered[j][0]:.2f}s: '{a_txt}' + '{b_txt}'"
                )
    duplicate_caption_events = list(dict.fromkeys(duplicate_caption_events))

    issues: list[str] = []
    score = 100

    eff_font = min_override_fs if (min_override_fs and font_size) else font_size
    font_size_pct = round((eff_font / float(max(1, height))) * 100.0, 2) if eff_font else 0.0

    # 1. Size gate: 9:16 requires >=5.5% of frame height (~6-8% target, >=106px on 1920p); 1:1 & 16:9 require >=5.0%
    if height > width:
        min_pct, max_pct = 5.5, 9.5
        min_mv, max_mv = 240, 620  # lower third above Shorts/Reels/TikTok bottom UI, never mid-frame
        max_allowed_line = 20
    elif width == height:
        min_pct, max_pct = 5.0, 10.0
        min_mv, max_mv = 70, 280
        max_allowed_line = 22
    else:
        min_pct, max_pct = 5.0, 10.0
        min_mv, max_mv = 50, 240
        max_allowed_line = 30

    size_gate_passed = True
    if eff_font > 0 and font_size_pct < min_pct:
        size_gate_passed = False
        issues.append(
            f"caption font too small for phone readability ({eff_font}px = {font_size_pct:.1f}% of {height}px < {min_pct:.1f}% min)"
        )
        score -= 22
    elif eff_font > 0 and font_size_pct > max_pct:
        size_gate_passed = False
        issues.append(f"caption font oversized ({eff_font}px = {font_size_pct:.1f}% > {max_pct:.1f}%)")
        score -= 12

    # 2. Safe-area lower-third placement gate (reject mid-frame or buried under bottom platform UI)
    placement_gate_passed = True
    if font_size > 0:
        if alignment != 2:
            placement_gate_passed = False
            issues.append(f"caption alignment={alignment} is not bottom-center lower-third (expected 2)")
            score -= 18
        elif margin_v < min_mv or margin_v > max_mv:
            placement_gate_passed = False
            where = "buried in bottom platform UI" if margin_v < min_mv else "too high / mid-frame"
            issues.append(
                f"caption vertical placement unsafe ({where}: MarginV={margin_v}, safe range {min_mv}-{max_mv})"
            )
            score -= 18

    # 3. Contrast gate (strong outline or dark backdrop box)
    contrast_gate_passed = True
    if font_size > 0:
        has_strong_box = border_style == 3 and outline >= 6.0
        has_strong_outline = border_style == 1 and outline >= 4.0
        if not (has_strong_box or has_strong_outline):
            contrast_gate_passed = False
            issues.append(f"caption outline/box contrast too weak (BorderStyle={border_style}, Outline={outline})")
            score -= 15
        if primary_col and outline_col and primary_col == outline_col:
            contrast_gate_passed = False
            issues.append("caption primary and outline colors are identical (zero contrast)")
            score -= 25

    # 4. Max 2 lines gate
    max_lines_gate_passed = max_lines_per_event <= 2
    if not max_lines_gate_passed:
        issues.append(f"caption exceeds 2-line maximum ({max_lines_per_event} lines)")
        score -= 18

    if max_line_chars > max_allowed_line:
        issues.append(f"caption line too long ({max_line_chars} chars > {max_allowed_line})")
        score -= min(20, (max_line_chars - max_allowed_line) * 4)

    duplicate_caption_gate_passed = not duplicate_caption_events
    if duplicate_caption_events:
        issues.append(
            f"duplicated/overlapping caption lines on the same frame ({len(duplicate_caption_events)}): "
            + "; ".join(duplicate_caption_events[:3])
        )
        score -= min(40, 20 + 5 * len(duplicate_caption_events))

    if dangling_chunks:
        sample = ", ".join(f"'{c}'" for c in dangling_chunks[:3])
        issues.append(f"broken caption chunk grammar ({len(dangling_chunks)} dangling): {sample}")
        score -= min(30, len(dangling_chunks) * 10)

    score = max(0, min(100, score))
    passed = (
        score >= 75
        and size_gate_passed
        and placement_gate_passed
        and contrast_gate_passed
        and max_lines_gate_passed
        and duplicate_caption_gate_passed
        and len(dangling_chunks) == 0
    )
    return {
        "score": score,
        "passed": passed,
        "issues": issues,
        "dangling_chunks": dangling_chunks,
        "max_line_chars": max_line_chars,
        "font_size": font_size,
        "effective_font_size": eff_font,
        "font_size_pct": font_size_pct,
        "margin_v": margin_v,
        "alignment": alignment,
        "border_style": border_style,
        "max_lines_per_event": max_lines_per_event,
        "size_gate_passed": size_gate_passed,
        "placement_gate_passed": placement_gate_passed,
        "contrast_gate_passed": contrast_gate_passed,
        "max_lines_gate_passed": max_lines_gate_passed,
        "duplicate_caption_gate_passed": duplicate_caption_gate_passed,
        "duplicate_caption_events": duplicate_caption_events,
        "chunk_count": len(seen_chunks),
    }


def _wrap_chunk_lines(
    words_upper: list[str],
    *,
    max_line_chars: int,
) -> list[list[int]]:
    """Partition word indices of a chunk into 1 or 2 balanced lines within max_line_chars."""
    joined = " ".join(words_upper)
    if len(joined) <= max_line_chars or len(words_upper) <= 1:
        return [list(range(len(words_upper)))]
    # Find balanced split point into 2 lines
    best_split = 1
    best_max = 999
    for split in range(1, len(words_upper)):
        l1 = len(" ".join(words_upper[:split]))
        l2 = len(" ".join(words_upper[split:]))
        mx = max(l1, l2)
        if mx < best_max:
            best_max = mx
            best_split = split
    return [list(range(0, best_split)), list(range(best_split, len(words_upper)))]


def _compute_safe_font_size(
    words_upper: list[str],
    lines: list[list[int]],
    *,
    base_font_size: int,
    safe_width_px: int,
    active_scale: float = 1.06,
    min_font_size: int = 54,
) -> int:
    """Auto-shrink font size if any rendered line would exceed safe_width_px, respecting mobile legibility floor."""
    max_line_len = max(
        (len(" ".join(words_upper[i] for i in line)) for line in lines if line),
        default=1,
    )
    # Bold uppercase sans-serif averages ~0.62 * font_size px per character (+ box/active pop)
    estimated_px = max_line_len * base_font_size * 0.62 * active_scale
    if estimated_px <= safe_width_px:
        return base_font_size
    shrunk = int(base_font_size * (safe_width_px / max(1.0, estimated_px)))
    return max(min_font_size, min(base_font_size, shrunk))


def _ass_to_seconds(ts: str) -> float:
    h, m, s = ts.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _prevent_caption_event_overlaps(events: list[str]) -> list[str]:
    """Clamp each Caption event so it ends no later than the next Caption event starts (no stacked duplicates)."""
    parsed: list[list[str] | None] = []
    for ev in events:
        if ev.startswith("Dialogue:") and ev.split(",", 9)[3].strip() in ("Caption", "Default"):
            parsed.append(ev.split(",", 9))
        else:
            parsed.append(None)
    idx = [i for i, p in enumerate(parsed) if p is not None]
    out = list(events)
    for a, b in zip(idx, idx[1:]):
        pa, pb = parsed[a], parsed[b]
        assert pa is not None and pb is not None
        if _ass_to_seconds(pa[2]) > _ass_to_seconds(pb[1]) + 0.001:
            pa[2] = pb[1]
            out[a] = ",".join(pa)
    # Drop zero-length events created by clamping
    cleaned: list[str] = []
    for i, ev in enumerate(out):
        p = parsed[i]
        if p is not None and _ass_to_seconds(ev.split(",", 9)[2]) <= _ass_to_seconds(p[1]) + 0.001:
            continue
        cleaned.append(ev)
    return cleaned


def _extend_brief_captions(events: list[str], cuts: list[float]) -> list[str]:
    """Give very brief captions more reading time using adjacent gaps, without crossing scene cuts."""
    parsed = []
    for i, ev in enumerate(events):
        parts = ev.split(",", 9)
        if ev.startswith("Dialogue:") and len(parts) == 10 and parts[3].strip() in ("Caption", "Default"):
            parsed.append((i, parts))
    groups = []
    for i, parts in parsed:
        plain = re.sub(r"\{[^}]*\}", "", parts[9])
        start, end = _ass_to_seconds(parts[1]), _ass_to_seconds(parts[2])
        if groups:
            g = groups[-1]
            previous_end = _ass_to_seconds(g["items"][-1][1][2])
            if g["text"] == plain and 0 <= start - previous_end <= 0.02:
                g["items"].append((i, parts))
                continue
        groups.append({"text": plain, "items": [(i, parts)]})

    out = list(events)
    for n, g in enumerate(groups):
        first, last = g["items"][0][1], g["items"][-1][1]
        start, end = _ass_to_seconds(first[1]), _ass_to_seconds(last[2])
        if end - start >= 0.5:
            continue
        limit = start + 0.7
        if n + 1 < len(groups):
            limit = min(limit, _ass_to_seconds(groups[n + 1]["items"][0][1][1]))
        for c in cuts:
            if c > start:
                limit = min(limit, c)
                break
        if limit > end:
            last[2] = _ass_time(limit)
            end = _ass_to_seconds(last[2])
        if end - start < 0.5:
            lower = max(0.0, end - 0.7)
            if n > 0:
                lower = max(lower, _ass_to_seconds(groups[n - 1]["items"][-1][1][2]))
            previous_cuts = [c for c in cuts if c <= start]
            if previous_cuts:
                lower = max(lower, previous_cuts[-1])
            if lower < start:
                first[1] = _ass_time(lower)
        for i, parts in g["items"]:
            out[i] = ",".join(parts)
    return out


def build_ass_subtitles(
    words: list[WordTiming],
    output_path: Path,
    *,
    title: str = "",
    style: str = "karaoke",
    width: int = 1080,
    height: int = 1920,
    words_per_chunk: int = 3,
    margin_v_override: int | None = None,
    scene_cuts: list[float] | None = None,
) -> Path:
    """Write a phone-readable ASS subtitle file (~6-8% of frame height in 9:16, lower-third safe zone,
    strong semi-opaque backdrop box contrast, max 2 lines, active-word karaoke highlight)."""
    font = discover_bold_font()
    # ASS colors are &HAABBGGRR: Gold/Amber highlight = &H004FD5FF, White = &H00FFFFFF,
    # Semi-opaque dark box = &H4D000000 (~70% opaque black)
    if width > height:
        # 16:9 landscape (1920x1080): ~7.0% of 1080px height
        font_size = 76 if style != "minimal" else 64
        min_font = 60
        border_style = 3
        outline = 11 if style != "minimal" else 9
        outline_col = "&H00000000"  # opaque box: translucent boxes double-darken where karaoke colour runs split the line
        margin_l = 120
        margin_r = 120
        margin_v = 80
        title_font = 52
        title_margin_v = 60
        title_wrap = 32
        words_per_chunk = max(words_per_chunk, 4)
        max_chunk_chars = 32
        max_line_chars = 22
    elif width == height:
        # 1:1 square (1080x1080): ~7.2% of 1080px height
        font_size = 78 if style != "minimal" else 66
        min_font = 60
        border_style = 3
        outline = 11 if style != "minimal" else 9
        outline_col = "&H00000000"  # opaque box: translucent boxes double-darken where karaoke colour runs split the line
        margin_l = 65
        margin_r = 65
        margin_v = 110
        title_font = 50
        title_margin_v = 72
        title_wrap = 20
        max_chunk_chars = 20
        max_line_chars = 14
    else:
        # 9:16 vertical (1080x1920): 126px = 6.56% of frame height (within 6-8% phone-readable target)
        # MarginV=350 sits cleanly in lower third above Shorts/Reels/TikTok bottom UI (not mid-frame)
        # MarginR=110 clears right-side platform action icons
        font_size = 126 if style != "minimal" else 112
        min_font = 108
        border_style = 3
        outline = 14 if style != "minimal" else 11
        outline_col = "&H00000000"  # opaque box: translucent boxes double-darken where karaoke colour runs split the line
        margin_l = 80
        margin_r = 110
        margin_v = 350
        title_font = 58
        title_margin_v = 145
        title_wrap = 18
        words_per_chunk = min(words_per_chunk, 3)
        max_chunk_chars = 18
        max_line_chars = 12

    if margin_v_override is not None:
        margin_v = int(margin_v_override)

    safe_width_px = max(320, width - margin_l - margin_r)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},{font_size},&H00FFFFFF,&H004FD5FF,{outline_col},&H80000000,-1,0,0,0,100,100,1,0,{border_style},{outline},0,2,{margin_l},{margin_r},{margin_v},1
Style: TitleCard,{font},{title_font},&H004FD5FF,&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,1,0,1,5,3,8,{margin_l},{margin_r},{title_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    if title.strip():
        raw_title = re.sub(r"\s+", " ", title.strip().upper())
        # Fit title cleanly on up to 2 lines without ugly '...' ellipsis truncation
        wrapped_lines = textwrap.wrap(raw_title, width=title_wrap)
        eff_title_fs = title_font
        if len(wrapped_lines) > 2:
            # Try a wider line wrap paired with slightly smaller title font
            wider_wrap = int(title_wrap * 1.28)
            wrapped_lines = textwrap.wrap(raw_title, width=wider_wrap)
            eff_title_fs = max(36, int(title_font * 0.84))
        if len(wrapped_lines) > 2:
            # Trim cleanly at whole-word boundary to 2 lines (never mid-word or '...')
            wrapped_lines = wrapped_lines[:2]
            while wrapped_lines[-1] and wrapped_lines[-1].split()[-1] in {"IN", "OF", "THE", "AND", "TO", "FOR", "A", "AN", "ON", "WITH"}:
                parts = wrapped_lines[-1].split()[:-1]
                if not parts:
                    break
                wrapped_lines[-1] = " ".join(parts)
        clean_title = r"\N".join(_ass_escape(line) for line in wrapped_lines if line.strip())
        t_fs_tag = f"\\fs{eff_title_fs}" if eff_title_fs < title_font else ""
        events.append(
            f"Dialogue: 1,0:00:00.10,0:00:02.60,TitleCard,,0,0,0,,{{\\fad(200,400){t_fs_tag}}}{clean_title}"
        )

    cuts = sorted(float(c) for c in (scene_cuts or []) if c and c > 0.05)

    def _scene_of(w: WordTiming) -> int:
        mid = (w.start + min(w.end, w.start + 0.6)) / 2.0
        return sum(1 for c in cuts if mid >= c)

    chunks = []
    if cuts:
        # Chunk inside each scene so no caption chunk (and no caption event) crosses a scene cut.
        groups: dict[int, list[WordTiming]] = {}
        for w in words:
            groups.setdefault(_scene_of(w), []).append(w)
        for key in sorted(groups):
            chunks.extend(
                _group_words_into_safe_chunks(
                    groups[key],
                    words_per_chunk=words_per_chunk,
                    max_chunk_chars=max_chunk_chars,
                )
            )
    else:
        chunks = _group_words_into_safe_chunks(
            words,
            words_per_chunk=words_per_chunk,
            max_chunk_chars=max_chunk_chars,
        )
    # Phrase pass: rebuild each scene's chunks as 2-4 word units ending on a content word.
    rebuilt: list[list[WordTiming]] = []
    scene_groups: list[list[WordTiming]] = []
    for ch in chunks:
        if scene_groups and _scene_of(scene_groups[-1][-1]) == _scene_of(ch[0]) and not scene_groups[-1][-1].word.endswith((".", "!", "?")):
            scene_groups[-1].extend(ch)
        else:
            scene_groups.append(list(ch))
    for grp in scene_groups:
        rebuilt.extend(_phrase_chunks(grp, max_chunk_chars=max_chunk_chars))
    chunks = rebuilt
    chunks = _merge_orphan_chunks(chunks, cuts, max_chunk_chars=max_chunk_chars)
    chunks = _repair_name_list_chunks(chunks, max_chunk_chars=max_chunk_chars)
    chunks = _repair_dangling_chunks(chunks, cuts, max_chunk_chars=max_chunk_chars)
    chunks = _merge_orphan_chunks(chunks, cuts, max_chunk_chars=max_chunk_chars)
    chunks = _merge_list_items(chunks, cuts, max_chunk_chars=max_chunk_chars)

    def _limit_end(seg_start: float, seg_end: float) -> float:
        # Never hold one caption event longer than 2.4s, and never across a scene cut.
        seg_end = min(seg_end, seg_start + 2.4)
        for c in cuts:
            if seg_start < c < seg_end:
                seg_end = c
                break
        return seg_end

    for chunk in chunks:
        disp = list(chunk)
        # Preserve every spoken word, including conjunctions at scene boundaries.
        words_upper = [_ass_escape(w.word.upper()) for w in disp]
        chunk_for_timing = chunk
        line_groups = _wrap_chunk_lines(words_upper, max_line_chars=max_line_chars)
        eff_fs = _compute_safe_font_size(
            words_upper,
            line_groups,
            base_font_size=font_size,
            safe_width_px=safe_width_px,
            active_scale=1.06 if style == "karaoke" else 1.0,
            min_font_size=min_font,
        )
        fs_prefix = f"{{\\fs{eff_fs}}}" if eff_fs < font_size else ""

        if style == "karaoke":
            for active_idx, active_w in enumerate(chunk):
                seg_start = active_w.start
                for c in cuts:
                    if seg_start < c and _scene_of(active_w) > 0 and c <= (active_w.start + min(active_w.end, active_w.start + 0.6)) / 2.0:
                        seg_start = c
                # End exactly where the next word starts: a minimum-duration floor here made very short
                # words overlap the next karaoke event, drawing the same caption twice, stacked.
                seg_end = chunk[active_idx + 1].start if active_idx + 1 < len(chunk) else active_w.end
                raw_end = seg_end
                seg_end = _limit_end(seg_start, seg_end)
                if seg_end <= seg_start:
                    if raw_end > seg_start + 0.05 and active_idx + 1 == len(chunk):
                        seg_end = min(raw_end, seg_start + 2.4)
                    else:
                        continue
                rendered_lines: list[str] = []
                for grp in line_groups:
                    parts: list[str] = []
                    for j in grp:
                        txt = words_upper[j]
                        if j == active_idx:
                            # colour-only highlight: scaling the active word made libass draw a taller, darker box segment on short words
                            parts.append(f"{{\\c&H004FD5FF&}}{txt}{{\\c&H00FFFFFF&}}")
                        else:
                            parts.append(txt)
                    rendered_lines.append(" ".join(parts))
                line_text = fs_prefix + r"\N".join(rendered_lines)
                events.append(
                    f"Dialogue: 0,{_ass_time(seg_start)},{_ass_time(seg_end)},Caption,,0,0,0,,{line_text}"
                )
        else:
            seg_start = chunk[0].start
            seg_end = _limit_end(seg_start, max(seg_start + 0.12, chunk[-1].end))
            rendered_lines = [" ".join(words_upper[j] for j in grp) for grp in line_groups]
            line_text = fs_prefix + r"\N".join(rendered_lines)
            events.append(
                f"Dialogue: 0,{_ass_time(seg_start)},{_ass_time(seg_end)},Caption,,0,0,0,,{line_text}"
            )

    events = _prevent_caption_event_overlaps(events)
    events = _extend_brief_captions(events, cuts)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path
