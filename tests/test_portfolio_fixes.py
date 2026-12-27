"""Tests for caption width safety, source-title deduplication, intentional re-crops, and brand motion-graphics QC."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aico.video.captions import build_ass_subtitles
from aico.video.models import Scene, WordTiming
from aico.video.qc import _run_creative_qc
from aico.video.semantic import normalize_source_key


def test_captions_safe_wrapping_and_autoshrink(tmp_path: Path) -> None:
    words = [
        WordTiming("CRUDE", 0.0, 0.4),
        WordTiming("ALCOHOL,", 0.4, 0.9),
        WordTiming("VALUABLE", 0.9, 1.4),
        WordTiming("COMPLETELY", 1.5, 2.0),
        WordTiming("UNTOUCHED", 2.0, 2.5),
        WordTiming("BY", 2.5, 2.8),
        WordTiming("CONCENTRATE", 3.0, 3.6),
        WordTiming("DIRECTLY", 3.6, 4.1),
        WordTiming("OVER", 4.1, 4.5),
    ]
    ass_path = build_ass_subtitles(words, tmp_path / "safe.ass", title="Mary Celeste", style="karaoke", width=1080, height=1920)
    content = ass_path.read_text(encoding="utf-8")
    assert "WrapStyle: 0" in content
    assert "WrapStyle: 2" not in content
    for line in content.splitlines():
        if line.startswith("Dialogue: 0,") and ",Caption," in line:
            text_part = line.split(",", 9)[9]
            plain = re.sub(r"\{[^}]*\}", "", text_part)
            for subline in plain.split("\\N"):
                assert len(subline.strip()) <= 20, f"Caption subline too wide: {subline!r}"


def test_normalize_source_key_catches_cropped_variants() -> None:
    k1 = normalize_source_key("File:Mary Celeste as Amazon in 1861.jpg")
    k2 = normalize_source_key("File:Mary Celeste as Amazon in 1861 (cropped).jpg")
    assert k1 == k2
    assert k1 == "mary celeste as amazon in 1861"


def test_qc_blocks_consecutive_duplicate_source_and_allows_nonconsecutive_recrop(tmp_path: Path) -> None:
    PIL = pytest.importorskip("PIL")
    from PIL import Image, ImageDraw
    _ = PIL

    imgs = []
    for idx, color in enumerate(((20, 40, 80), (90, 30, 30), (30, 90, 40)), start=1):
        im = Image.new("RGB", (320, 320), color)
        dr = ImageDraw.Draw(im)
        dr.rectangle([idx * 30, idx * 20, idx * 30 + 120, idx * 20 + 160], fill=(240, 220, 180))
        p = tmp_path / f"s{idx}.jpg"
        im.save(p)
        imgs.append(p)

    consec_scenes = [
        Scene(1, "The brigantine Mary Celeste sailed across the Atlantic ocean.", "ship", ["ship"], image_path=imgs[0], visual_audit={"source": "wikipedia", "source_key": "captain briggs portrait", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(2, "Captain Benjamin Briggs vanished without a trace.", "captain", ["captain"], image_path=imgs[1], visual_audit={"source": "wikipedia", "source_key": "captain briggs portrait", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(3, "The empty ship drifted toward the Azores.", "azores", ["ship"], image_path=imgs[2], visual_audit={"source": "wikipedia", "source_key": "mary celeste ship", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
    ]
    _, passed_a, issues_a, metrics_a = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=consec_scenes, title="Mary Celeste")
    assert not passed_a
    assert metrics_a["duplicate_source_pairs"] >= 1
    assert any("duplicate source asset" in i for i in issues_a)

    recrop_scenes = [
        Scene(1, "The brigantine Mary Celeste sailed across the Atlantic ocean.", "ship", ["ship"], image_path=imgs[0], visual_audit={"source": "wikipedia", "source_key": "mary celeste ship", "license": "Public Domain", "commercial_safe": True, "relevance_score": 90, "era_match": True, "is_recrop": False}),
        Scene(2, "Captain Benjamin Briggs vanished without a trace.", "captain", ["captain"], image_path=imgs[1], visual_audit={"source": "wikipedia", "source_key": "captain briggs portrait", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(3, "The empty ship drifted toward the Azores.", "azores", ["ship"], image_path=imgs[2], visual_audit={"source": "wikipedia", "source_key": "mary celeste ship", "license": "Public Domain", "commercial_safe": True, "relevance_score": 84, "era_match": True, "is_recrop": True}),
    ]
    score_b, passed_b, issues_b, metrics_b = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=recrop_scenes, title="Mary Celeste")
    assert passed_b, f"Expected non-consecutive recrop to pass, got issues={issues_b}"
    assert metrics_b["duplicate_source_pairs"] == 0
    assert score_b >= 80


def test_brand_graphics_detection_rendering_and_honest_qc(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    from aico.video.brand_graphics import (
        extract_brand_profile,
        is_promo_or_brand_topic,
        render_brand_scene,
        score_brand_scene_relevance,
    )
    from aico.video.semantic import compute_dhash, hamming_distance

    assert is_promo_or_brand_topic("Apex Coffee Roasters cold brew concentrate promo")
    assert not is_promo_or_brand_topic("The unsolved mystery of the Mary Celeste")

    topic = "Zero Crash Cold Brew | Commercial product promo for Apex Coffee Roasters (fictional demo brand)"
    scenes = [
        Scene(1, "Tired of bitter morning coffee that ruins your focus?", "bottle", ["coffee"]),
        Scene(2, "Craft smooth cold brew concentrate in just 30 seconds.", "stopwatch", ["30 seconds", "cold brew"]),
        Scene(3, "Pour our small-batch concentrate directly over ice and milk.", "glass", ["ice", "pour"]),
        Scene(4, "Order Apex Coffee Roasters today.", "cta", ["order", "today"]),
    ]
    profile = extract_brand_profile(topic, scenes)
    assert "APEX" in profile.brand_name

    hashes = []
    used_hl: set[str] = set()
    prev_il = ""
    for i, sc in enumerate(scenes):
        im, meta = render_brand_scene(sc, profile, is_first=(i == 0), is_last=(i == len(scenes) - 1), prev_illus=prev_il, used_headlines=used_hl)
        prev_il = meta["illustration_type"]
        assert im.size == (1080, 1920)
        hashes.append(compute_dhash(im))
        rel = score_brand_scene_relevance(sc, meta, topic=topic)
        assert rel >= 75, f"Scene {sc.index} rel too low: {rel}"

    # Verify distinct commercial layouts prevent dHash duplicates across scenes
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            assert hamming_distance(hashes[i], hashes[j]) > 6, f"Scenes {i+1} & {j+1} too similar perceptually"

    # Honest QC: mismatched brand graphic MUST score low!
    _, sw_meta = render_brand_scene(scenes[1], profile)
    s_mismatch = Scene(2, "Roman legions marched across the Alps in winter.", "roman legions", ["roman", "alps"])
    bad_score = score_brand_scene_relevance(s_mismatch, sw_meta, topic="Ancient Rome")
    assert bad_score < 55


def test_context_aware_photo_rejection_allows_coffee_in_coffee_promo() -> None:
    pytest.importorskip("PIL")
    from aico.video.visuals import _CandidatePhoto, _is_rejected_photo

    coffee_cand = _CandidatePhoto(
        url="https://example.com/coffee.jpg",
        title="File:Iced coffee cup with roasted beans.jpg",
        description="Fresh cold brew coffee cup on wooden table",
        categories="Coffee",
        credit="Wikimedia",
        width=1200,
        height=1600,
        source="wikimedia",
    )
    assert not _is_rejected_photo(coffee_cand, "Apex Coffee Roasters cold brew concentrate")

    pot_cand = _CandidatePhoto(
        url="https://example.com/pot.jpg",
        title="File:Terracotta flower pots on shelf.jpg",
        description="Garden pottery",
        categories="Pottery",
        credit="Wikimedia",
        width=1200,
        height=1600,
        source="wikimedia",
    )
    assert _is_rejected_photo(pot_cand, "The unsolved mystery of the Mary Celeste")
