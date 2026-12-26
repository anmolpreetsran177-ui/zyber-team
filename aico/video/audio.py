"""Procedural royalty-free ambient music bed and scene sound effects (CC0 / original)."""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np


def generate_ambient_bed(
    output_path: Path,
    duration: float,
    *,
    mood: str = "mystery",
    sample_rate: int = 24000,
) -> Path:
    """Synthesize a clean, original ambient music bed (no external files, 0 copyright risk)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(sample_rate, int(math.ceil(duration * sample_rate)))
    t = np.linspace(0.0, duration, n_samples, endpoint=False, dtype=np.float32)

    if mood == "mystery":
        # Dark suspenseful minor drone (D2 + A2 + F3) with slow LFO breathing & subtle low pulse
        lfo1 = 0.65 + 0.35 * np.sin(2.0 * np.pi * 0.11 * t)
        lfo2 = 0.55 + 0.45 * np.sin(2.0 * np.pi * 0.07 * t + 1.3)
        drone = (
            0.42 * np.sin(2.0 * np.pi * 73.42 * t) * lfo1
            + 0.25 * np.sin(2.0 * np.pi * 110.00 * t) * lfo2
            + 0.14 * np.sin(2.0 * np.pi * 174.61 * t) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.17 * t))
            + 0.08 * np.sin(2.0 * np.pi * 220.00 * t) * (0.4 + 0.6 * np.sin(2.0 * np.pi * 0.05 * t))
        )
        # Subtle heartbeat-like low pulse every ~1.25s
        beat_phase = (t % 1.25)
        pulse = np.exp(-beat_phase * 9.0) * np.sin(2.0 * np.pi * 55.0 * beat_phase) * 0.28
        signal = drone + pulse
    elif mood == "upbeat":
        # Warm pulsing major pad (C3 + G3 + E4)
        pulse = 0.6 + 0.4 * np.sin(2.0 * np.pi * 1.6 * t)
        signal = (
            0.35 * np.sin(2.0 * np.pi * 130.81 * t)
            + 0.25 * np.sin(2.0 * np.pi * 196.00 * t) * pulse
            + 0.15 * np.sin(2.0 * np.pi * 329.63 * t) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.4 * t))
        )
    else:
        # Documentary warm atmospheric pad (A2 + E3 + C4)
        lfo = 0.65 + 0.35 * np.sin(2.0 * np.pi * 0.12 * t)
        signal = (
            0.38 * np.sin(2.0 * np.pi * 110.0 * t) * lfo
            + 0.24 * np.sin(2.0 * np.pi * 164.81 * t)
            + 0.14 * np.sin(2.0 * np.pi * 261.63 * t) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.09 * t))
        )

    # Smooth fade in (1.0s) and fade out (1.5s)
    fade_in = min(n_samples // 4, int(1.0 * sample_rate))
    fade_out = min(n_samples // 4, int(1.5 * sample_rate))
    if fade_in > 0:
        signal[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    if fade_out > 0:
        signal[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

    peak = float(np.max(np.abs(signal))) or 1.0
    pcm = np.clip((signal / peak) * 0.55 * 32767.0, -32767, 32767).astype(np.int16)

    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return output_path
