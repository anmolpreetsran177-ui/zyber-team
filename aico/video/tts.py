"""Free local neural voiceover via Piper TTS (MIT, ONNX CPU) with caching."""

from __future__ import annotations

import math
import os
import wave
from pathlib import Path

import numpy as np

from aico.logutil import get_logger
from aico.video.models import Scene

log = get_logger("aico.video.tts")

DEFAULT_VOICE = "en_US-ryan-medium"


def _voice_cache_dir() -> Path:
    env = os.environ.get("AICO_PIPER_DIR", "").strip()
    if env:
        return Path(env)
    return Path("data/models/piper")


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate() or 22050
        return frames / float(rate)


def _synthesize_test_wav(text: str, output_path: Path, sample_rate: int = 22050) -> float:
    """Offline deterministic speech-like envelope WAV for unit tests only."""
    words = max(3, len(text.split()))
    dur = max(1.8, min(6.0, words / 2.6))
    n = int(dur * sample_rate)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    # Modulated formant-like signal so silencedetect & ebur128 see natural voice energy
    env = 0.55 + 0.45 * np.abs(np.sin(2.0 * np.pi * 3.2 * t))
    sig = (0.5 * np.sin(2.0 * np.pi * 195.0 * t) + 0.3 * np.sin(2.0 * np.pi * 390.0 * t)) * env
    pcm = np.clip(sig * 0.45 * 32767.0, -32767, 32767).astype(np.int16)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return dur


def _load_piper_voice(voice_name: str):
    try:
        from piper_tts import PiperVoice
        from piper_tts.download_voices import download_voice
    except ImportError:
        from piper import PiperVoice  # type: ignore
        from piper.download_voices import download_voice  # type: ignore

    cache_dir = _voice_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    model_path = cache_dir / f"{voice_name}.onnx"
    config_path = cache_dir / f"{voice_name}.onnx.json"
    if not model_path.is_file() or not config_path.is_file():
        log.info("Downloading Piper voice model %s to %s", voice_name, cache_dir)
        download_voice(voice_name, cache_dir)
    return PiperVoice.load(model_path, config_path=config_path)


def synthesize_scenes(
    scenes: list[Scene],
    out_dir: Path,
    *,
    voice: str = DEFAULT_VOICE,
    length_scale: float = 0.96,
    pause_seconds: float = 0.14,
) -> tuple[Path, list[tuple[float, float]]]:
    """Synthesize each scene's narration and concatenate into one master WAV.

    Returns (master_wav_path, list of (scene_start, scene_end) timestamps).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    test_mode = os.environ.get("AICO_VIDEO_TEST_TTS", "").strip().lower() in {"1", "true", "yes"}

    piper_voice = None
    syn_config = None
    if not test_mode:
        try:
            piper_voice = _load_piper_voice(voice)
            try:
                from piper_tts import SynthesisConfig
            except ImportError:
                from piper import SynthesisConfig  # type: ignore
            syn_config = SynthesisConfig(length_scale=length_scale, sentence_silence=0.10)
        except Exception as exc:
            log.warning("Piper voice load failed (%s); falling back to test/edge mode", exc)
            piper_voice = None

    sample_rate = 22050
    all_pcm: list[np.ndarray] = []
    spans: list[tuple[float, float]] = []
    cursor = 0.0

    for idx, scene in enumerate(scenes):
        wav_path = out_dir / f"scene_{scene.index:02d}.wav"
        if piper_voice is not None:
            with wave.open(str(wav_path), "wb") as wf:
                piper_voice.synthesize_wav(scene.narration, wf, syn_config=syn_config)
        else:
            _synthesize_test_wav(scene.narration, wav_path, sample_rate=sample_rate)

        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            sample_rate = sr
            raw = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(raw, dtype=np.int16)

        # Trim leading/trailing near-silence so scene pacing stays tight
        nz = np.where(np.abs(pcm) > 350)[0]
        if len(nz) > 0:
            pad = int(0.05 * sample_rate)
            lo = max(0, int(nz[0]) - pad)
            hi = min(len(pcm), int(nz[-1]) + pad)
            pcm = pcm[lo:hi]

        dur = len(pcm) / float(sample_rate)
        gap = pause_seconds if idx < len(scenes) - 1 else 0.35
        gap_samples = np.zeros(int(math.ceil(gap * sample_rate)), dtype=np.int16)

        start_t = cursor
        end_t = cursor + dur + gap
        scene.duration = round(end_t - start_t, 3)
        scene.audio_path = wav_path
        spans.append((round(start_t, 3), round(end_t, 3)))
        cursor = end_t

        all_pcm.append(pcm)
        all_pcm.append(gap_samples)

    combined = np.concatenate(all_pcm) if all_pcm else np.zeros(sample_rate, dtype=np.int16)
    master_wav = out_dir / "narration_master.wav"
    with wave.open(str(master_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(combined.tobytes())
    return master_wav, spans
