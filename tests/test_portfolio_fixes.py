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
    assert any("duplicate source" in i for i in issues_a)

    # Phase 1 strict rule: even non-consecutive re-crops of the same source image are now blocked!
    recrop_scenes = [
        Scene(1, "The brigantine Mary Celeste sailed across the Atlantic ocean.", "ship", ["ship"], image_path=imgs[0], visual_audit={"source": "wikipedia", "source_key": "mary celeste ship", "license": "Public Domain", "commercial_safe": True, "relevance_score": 90, "era_match": True, "is_recrop": False}),
        Scene(2, "Captain Benjamin Briggs vanished without a trace.", "captain", ["captain"], image_path=imgs[1], visual_audit={"source": "wikipedia", "source_key": "captain briggs portrait", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(3, "The empty ship drifted toward the Azores.", "azores", ["ship"], image_path=imgs[2], visual_audit={"source": "wikipedia", "source_key": "mary celeste ship", "license": "Public Domain", "commercial_safe": True, "relevance_score": 84, "era_match": True, "is_recrop": True}),
    ]
    score_b, passed_b, issues_b, metrics_b = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=recrop_scenes, title="Mary Celeste")
    assert not passed_b, f"Expected recrop duplicate to FAIL strict QC, got issues={issues_b}"
    assert metrics_b["duplicate_source_pairs"] >= 1
    assert metrics_b["duplicate_penalty"] > 0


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


def test_reconcile_words_with_script_fixes_asr_typos_and_split_numbers() -> None:
    from aico.video.captions import reconcile_words_with_script

    scenes = [
        Scene(1, "Pour precisely one ounce over ice.", "pour", ["pour", "ice"]),
        Scene(2, "Over 1,500 barrels remained completely untouched.", "barrels", ["barrels"]),
    ]
    spans = [(0.0, 2.5), (2.5, 5.5)]
    whisper_words = [
        WordTiming("Poor", 0.05, 0.40),
        WordTiming("precisely", 0.42, 0.95),
        WordTiming("one", 0.98, 1.20),
        WordTiming("ounce", 1.22, 1.60),
        WordTiming("over", 1.62, 1.95),
        WordTiming("ice.", 1.98, 2.40),
        WordTiming("Over", 2.55, 2.85),
        WordTiming("1", 2.88, 3.05),
        WordTiming(",500", 3.06, 3.45),
        WordTiming("barrels", 3.48, 4.00),
        WordTiming("remained", 4.05, 4.50),
        WordTiming("completely", 4.55, 5.00),
        WordTiming("untouched.", 5.05, 5.45),
    ]
    reconciled = reconcile_words_with_script(whisper_words, scenes, spans)
    words_only = [w.word for w in reconciled]
    assert words_only[0] == "Pour"
    assert "Poor" not in words_only
    assert "1,500" in words_only
    assert ",500" not in words_only
    # Timestamps remain anchored to Whisper
    assert reconciled[0].start == 0.05
    assert reconciled[0].end == 0.40


def test_brand_headlines_never_repeat_and_qc_caps_all_graphics_promo(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    from aico.video.brand_graphics import extract_brand_profile, render_brand_scene

    topic = "Commercial product promo for Apex Coffee Roasters (fictional demo brand)"
    scenes = [
        Scene(1, "Tired of bitter coffee that leaves you crashing?", "bottle", ["coffee"]),
        Scene(2, "Instant cold brew concentrate ready in 30 seconds.", "stopwatch", ["30 seconds"]),
        Scene(3, "No messy brewing equipment needed on your counter.", "bottle", ["equipment"]),
        Scene(4, "Pour over ice and cold milk for mahogany elixir.", "glass", ["pour", "ice"]),
        Scene(5, "Unlock absolute peak focus for your creative workflow.", "benefits", ["focus"]),
        Scene(6, "Roasted fresh in small batches daily from single-origin beans.", "beans", ["roast"]),
        Scene(7, "Small-batch craft beans roasted every morning for pure flavor.", "beans", ["beans"]),
        Scene(8, "Order Apex Coffee Roasters today.", "cta", ["order"]),
    ]
    profile = extract_brand_profile(topic, scenes)
    used_hl: set[str] = set()
    used_counts: dict[str, int] = {}
    prev_il = ""
    rendered_hls: list[str] = []
    for i, sc in enumerate(scenes):
        im, meta = render_brand_scene(
            sc,
            profile,
            is_first=(i == 0),
            is_last=(i == len(scenes) - 1),
            prev_illus=prev_il,
            used_headlines=used_hl,
            used_illus_counts=used_counts,
        )
        prev_il = meta["illustration_type"]
        rendered_hls.append(meta["rendered_headline"])
        p = tmp_path / f"b{sc.index}.jpg"
        im.save(p)
        sc.image_path = p
        sc.visual_audit = {
            "source": "brand_graphics",
            "source_key": f"brand_{sc.index}",
            "license": "CC0",
            "commercial_safe": True,
            "relevance_score": 92,
            "era_match": True,
            "brand_meta": meta,
            "is_fallback": False,
        }

    # Every single scene must have a unique headline
    assert len(set(rendered_hls)) == len(rendered_hls), f"Duplicate headlines: {rendered_hls}"

    # All-graphics promo passes honestly, capped at 88 (never inflated 100/100)
    score, passed, issues, metrics = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=scenes, title=topic)
    assert passed, f"Expected passing promo, got issues={issues}"
    assert score <= 88
    assert metrics["duplicate_brand_headlines"] == 0
    assert metrics["all_graphics_promo_cap"] == 88


def test_visual_validator_and_qc_reject_near_black_images(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw
    from aico.video.visuals import _is_valid_visual

    # Pitch-black night image with one tiny orange cabin light
    dark = Image.new("RGB", (600, 600), (4, 4, 5))
    dr = ImageDraw.Draw(dark)
    dr.rectangle([280, 280, 320, 310], fill=(240, 140, 40))
    assert not _is_valid_visual(dark)

    p = tmp_path / "dark.jpg"
    dark.save(p)
    scenes = [
        Scene(
            1,
            "Over 1,500 barrels of crude alcohol sat untouched in the hold.",
            "barrels",
            ["barrels"],
            image_path=p,
            visual_audit={
                "source": "wikimedia",
                "source_key": "dark_cabin",
                "license": "Public Domain",
                "commercial_safe": True,
                "relevance_score": 85,
                "era_match": True,
            },
        )
    ]
    score, _, issues, metrics = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=scenes, title="Mary Celeste")
    assert metrics["near_black_scenes"] == [1]
    assert any("near-black" in i for i in issues)
    assert score <= 85


def test_mid_video_grab_your_glass_never_triggers_cta() -> None:
    pytest.importorskip("PIL")
    from aico.video.brand_graphics import (
        extract_brand_profile,
        render_brand_scene,
        score_brand_scene_relevance,
    )

    topic = "Commercial product promo for Apex Coffee Roasters (fictional demo brand)"
    mid_scene = Scene(5, "Just grab your glass and fill it with ice.", "iced coffee glass", ["glass", "ice"])
    last_scene = Scene(10, "Order Apex Coffee Roasters today.", "cta", ["order", "today"])
    profile = extract_brand_profile(topic, [mid_scene, last_scene])

    _, mid_meta = render_brand_scene(mid_scene, profile, is_first=False, is_last=False)
    assert mid_meta["illustration_type"] == "iced_glass"
    assert score_brand_scene_relevance(mid_scene, mid_meta, topic=topic) >= 75

    _, last_meta = render_brand_scene(last_scene, profile, is_first=False, is_last=True)
    assert last_meta["illustration_type"] == "cta"


def test_qc_flags_excessive_source_reuse_above_two_scenes(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    imgs = []
    for idx, color in enumerate(((20, 40, 80), (90, 30, 30), (30, 90, 40), (70, 70, 20), (40, 20, 90)), start=1):
        im = Image.new("RGB", (320, 320), color)
        dr = ImageDraw.Draw(im)
        dr.rectangle([idx * 25, idx * 15, idx * 25 + 110, idx * 15 + 140], fill=(240, 220, 180))
        fp = tmp_path / f"r{idx}.jpg"
        im.save(fp)
        imgs.append(fp)

    scenes = [
        Scene(1, "Captain Briggs lap desk held personal letters.", "desk", ["desk"], image_path=imgs[0], visual_audit={"source": "wikipedia", "source_key": "lap desk briggs", "license": "CC0", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(2, "The brigantine sailed through Atlantic fog.", "ship", ["ship"], image_path=imgs[1], visual_audit={"source": "wikipedia", "source_key": "ship amazon", "license": "Public Domain", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(3, "Personal items stayed untouched in the cabin.", "cabin", ["cabin"], image_path=imgs[2], visual_audit={"source": "wikipedia", "source_key": "lap desk briggs", "license": "CC0", "commercial_safe": True, "relevance_score": 82, "era_match": True, "is_recrop": True}),
        Scene(4, "Barrels of alcohol remained sealed in the hold.", "barrels", ["barrels"], image_path=imgs[3], visual_audit={"source": "wikimedia", "source_key": "wooden barrels", "license": "CC-BY-SA", "commercial_safe": True, "relevance_score": 88, "era_match": True, "is_recrop": False}),
        Scene(5, "What happened to the missing crew remains unknown.", "mystery", ["crew"], image_path=imgs[4], visual_audit={"source": "wikipedia", "source_key": "lap desk briggs", "license": "CC0", "commercial_safe": True, "relevance_score": 80, "era_match": True, "is_recrop": True}),
    ]
    _, _, issues, metrics = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=scenes, title="Mary Celeste")
    assert metrics["duplicate_source_pairs"] >= 1
    assert any("duplicate source" in i or "recrop_duplicate" in i for i in issues)


def test_vision_rejected_candidate_is_blacklisted_across_scenes(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PIL")
    from PIL import Image
    from aico.video.semantic import VisionVerdict, detect_story_era
    from aico.video.visuals import _CandidatePhoto, _verify_candidate_semantically

    def fake_vision(*args, **kwargs):
        return VisionVerdict(
            relevance_score=30,
            era_match=True,
            visual_cleanliness=90,
            depicted="Portrait of Arthur Conan Doyle",
            reject_reason="Unrelated fiction author",
            accepted=False,
            method="fake",
        )

    monkeypatch.setattr("aico.video.visuals.inspect_image_with_gemini_vision", fake_vision)
    cand = _CandidatePhoto(
        url="https://example.org/doyle.jpg",
        title="File:Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg",
        description="Portrait of Arthur Conan Doyle",
        categories="Mary Celeste",
        credit="Wikipedia/Wikimedia Commons: File:Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg (Public Domain)",
        width=800,
        height=1000,
        license="Public Domain",
        source="wikipedia",
    )
    img = Image.new("RGB", (320, 320), (80, 60, 40))
    rej: set[str] = set()
    ok, _ = _verify_candidate_semantically(
        img,
        cand,
        Scene(6, "The captain's belongings remained undisturbed.", "cabin", ["cabin"]),
        topic="Mary Celeste 1872",
        era=detect_story_era("Mary Celeste 1872"),
        used_dhashes=[],
        verify_vision=True,
        vision_rejected_keys=rej,
    )
    assert not ok
    assert "https://example.org/doyle.jpg" in rej
    assert "arthur conan doyle by herbert rose barraud 1893" in rej
