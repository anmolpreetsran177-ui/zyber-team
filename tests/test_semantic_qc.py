"""Tests for Phase 2 Semantic Visual QC, Era Detection, License Audit, pHash, and Multi-Aspect Formats."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from aico.video.captions import build_ass_subtitles
from aico.video.models import ASPECT_PRESETS, QCReport, Scene, VideoSettings, WordTiming
from aico.video.qc import run_qc
from aico.video.semantic import (
    check_era_and_artifacts,
    check_story_continuity,
    compute_dhash,
    compute_subtitle_accuracy,
    detect_story_era,
    hamming_distance,
    is_perceptual_duplicate,
    score_metadata_relevance,
    verify_commercial_license,
    write_credits_manifest,
)

PIL_AVAILABLE = True
try:
    from PIL import Image, ImageDraw
except Exception:
    PIL_AVAILABLE = False


def test_commercial_license_verification():
    assert verify_commercial_license("CC0 1.0")[0] is True
    assert verify_commercial_license("Public domain")[0] is True
    assert verify_commercial_license("CC BY 4.0")[0] is True
    assert verify_commercial_license("CC-BY-SA 3.0")[0] is True
    assert verify_commercial_license("PD")[0] is True

    # Commercial agency MUST reject NC, ND, All Rights Reserved, Unknown
    assert verify_commercial_license("CC-BY-NC 4.0")[0] is False
    assert verify_commercial_license("CC BY-NC-SA 2.0")[0] is False
    assert verify_commercial_license("CC-BY-ND 4.0")[0] is False
    assert verify_commercial_license("All Rights Reserved")[0] is False
    assert verify_commercial_license("")[0] is False


def test_historical_era_and_anachronism_rejection():
    era = detect_story_era("In December 1872, the Mary Celeste was found adrift in the Atlantic Ocean.")
    assert era.is_historical is True
    assert era.year == 1872

    ok_sat, flags_sat = check_era_and_artifacts(era, "Satellite photo of Santa Maria island Azores")
    assert ok_sat is False
    assert any("satellite" in f for f in flags_sat)

    ok_navy, flags_navy = check_era_and_artifacts(era, "US Navy guided missile destroyer DDG-51 at sea")
    assert ok_navy is False
    assert any("destroyer" in f or "navy" in f for f in flags_navy)

    ok_box, flags_box = check_era_and_artifacts(era, "Wooden decorative box with sailing ship painting")
    assert ok_box is False
    assert any("decorative box" in f for f in flags_box)

    ok_ship, flags_ship = check_era_and_artifacts(era, "19th century wooden brigantine sailing ship in ocean mist")
    assert ok_ship is True
    assert flags_ship == []


@pytest.mark.skipif(not PIL_AVAILABLE, reason="Pillow not installed in minimal CI")
def test_perceptual_dhash_duplicate_detection():
    img1 = Image.new("RGB", (200, 200), (15, 25, 45))
    d1 = ImageDraw.Draw(img1)
    d1.rectangle([20, 20, 180, 90], fill=(220, 180, 90))
    d1.ellipse([60, 110, 140, 185], fill=(255, 255, 255))

    # Slightly brightness-shifted copy should still be flagged as duplicate
    img1_copy = img1.resize((160, 160))

    # Visually distinct image
    img2 = Image.new("RGB", (200, 200), (240, 240, 240))
    d2 = ImageDraw.Draw(img2)
    d2.polygon([(10, 190), (100, 10), (190, 190)], fill=(10, 10, 10))

    h1 = compute_dhash(img1)
    h1_copy = compute_dhash(img1_copy)
    h2 = compute_dhash(img2)

    assert hamming_distance(h1, h1_copy) <= 4
    is_dup, _ = is_perceptual_duplicate(h1_copy, [h1], max_distance=8)
    assert is_dup is True

    is_dup2, _ = is_perceptual_duplicate(h2, [h1], max_distance=8)
    assert is_dup2 is False


def test_subtitle_accuracy_and_story_continuity():
    ref = "In December 1872, the Mary Celeste was discovered drifting across the Atlantic Ocean."
    good = compute_subtitle_accuracy(ref, ref)
    assert good["score"] == 100
    assert good["wer"] == 0.0

    bad = compute_subtitle_accuracy(ref, "completely unrelated random words about pizza")
    assert bad["score"] < 35

    scenes = [
        Scene(index=1, narration="In 1872 the Mary Celeste sailed from New York.", visual_prompt="sailing ship", keywords=["ship", "atlantic"], duration=4.0),
        Scene(index=2, narration="Weeks later the ship was found empty near the Azores.", visual_prompt="empty deck", keywords=["ship", "azores"], duration=4.0),
        Scene(index=3, narration="No crew member of the Mary Celeste was ever seen again.", visual_prompt="ocean mist", keywords=["ocean", "mystery"], duration=4.0),
    ]
    cont = check_story_continuity(scenes, title="The Mary Celeste", hook="In 1872 the Mary Celeste vanished.")
    assert cont["score"] >= 85
    assert cont["issues"] == []


def test_multi_aspect_settings_and_ass_subtitles(tmp_path: Path):
    s16 = VideoSettings.from_dict({"aspect_ratio": "16:9", "duration": 180})
    assert (s16.width, s16.height) == ASPECT_PRESETS["16:9"] == (1920, 1080)
    assert s16.duration == 180

    s1 = VideoSettings.from_dict({"aspect_ratio": "1:1", "duration": 45})
    assert (s1.width, s1.height) == (1080, 1080)

    words = [WordTiming(word=w, start=i * 0.4, end=(i + 1) * 0.4) for i, w in enumerate(["Hello", "from", "Zyber", "Agency", "Studio"])]
    ass_16 = build_ass_subtitles(words, tmp_path / "cap16.ass", title="Documentary Test", width=1920, height=1080)
    txt = ass_16.read_text(encoding="utf-8")
    assert "PlayResX: 1920" in txt
    assert "PlayResY: 1080" in txt
    assert "Dialogue:" in txt


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_dual_qc_fails_technically_perfect_video_with_bad_creative(tmp_path: Path):
    """A technically 100/100 video MUST FAIL overall QC when creative/semantic checks fail."""
    mp4 = tmp_path / "tech_perfect.mp4"
    # Generate a clean 10-second 1080x1920 video with normalized tone audio
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=10:sample_rate=44100",
        "-af", "loudnorm=I=-15:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(mp4),
    ]
    subprocess.run(cmd, check=True, timeout=60)

    bad_scenes = [
        Scene(
            index=1,
            narration="In 1872 the Mary Celeste set sail across the Atlantic.",
            visual_prompt="wooden brigantine ship",
            keywords=["ship"],
            duration=5.0,
            visual_audit={"relevance_score": 25, "era_match": False, "license": "CC-BY-NC", "commercial_safe": False},
        ),
        Scene(
            index=2,
            narration="The crew vanished without a single trace.",
            visual_prompt="empty deck",
            keywords=["deck"],
            duration=5.0,
            visual_audit={"relevance_score": 30, "era_match": True, "license": "CC0", "commercial_safe": True},
        ),
    ]
    report = run_qc(
        mp4,
        expected_width=1080,
        expected_height=1920,
        scenes=bad_scenes,
        script_text="In 1872 the Mary Celeste set sail across the Atlantic. The crew vanished without a single trace.",
        aligned_transcript="In 1872 the Mary Celeste set sail across the Atlantic. The crew vanished without a single trace.",
    )
    assert report.technical_passed is True
    assert (report.technical_score or 0) >= 85
    assert report.creative_passed is False
    assert report.creative_score is not None and report.creative_score < 50
    assert report.passed is False
    assert report.score == report.creative_score


def test_credits_manifest_export(tmp_path: Path):
    scenes = [
        Scene(
            index=1,
            narration="Test narration",
            visual_prompt="ship",
            source_credit="Scene 1: Wikimedia Commons: File:Ship.jpg (CC0)",
            visual_audit={"source": "wikimedia", "license": "CC0", "commercial_safe": True, "url": "https://example.com/ship.jpg", "relevance_score": 90, "era_match": True},
        )
    ]
    jp, tp = write_credits_manifest(scenes, tmp_path, title="Demo Video")
    assert jp.is_file() and tp.is_file()
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert data["scenes"][0]["commercial_safe"] is True
    assert "COMMERCIAL-OK" in tp.read_text(encoding="utf-8")
