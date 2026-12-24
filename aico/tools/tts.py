"""Optional voiceover helper.

edge-tts is free and needs no API key, but it is LGPL-3.0, not MIT/Apache.
It is therefore optional: install it yourself and set AICO_TTS=1.
"""

from __future__ import annotations

from pathlib import Path

from aico.logutil import get_logger

log = get_logger("aico.tts")

DEFAULT_VOICE = "en-IN-NeerjaNeural"


def synthesize(text: str, dest: Path, *, voice: str = DEFAULT_VOICE) -> Path | None:
    cleaned = " ".join(text.split())
    if not cleaned:
        return None
    try:
        import edge_tts
    except ImportError:
        log.warning("edge-tts is not installed; voiceover skipped")
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        edge_tts.Communicate(cleaned[:800], voice).save_sync(str(dest))
    except Exception as exc:  # noqa: BLE001
        log.warning("voiceover failed: %s", exc)
        return None
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    return None
