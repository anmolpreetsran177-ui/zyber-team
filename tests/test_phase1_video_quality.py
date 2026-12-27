"""Phase 1 Video Quality regression & unit tests (duplicates, attribution, captions, editorial cards, mandatory QC gates)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aico.video.captions import (
    _group_words_into_safe_chunks,
    audit_ass_readability,
    build_ass_subtitles,
    is_dangling_caption_chunk,
)
from aico.video.editorial_cards import render_archival_editorial_card
from aico.video.models import Scene, WordTiming
from aico.video.qc import _run_creative_qc, audit_existing_manifest
from aico.video.semantic import check_subject_attribution, score_metadata_relevance
from aico.video.similarity import (
    are_headlines_similar,
    compare_fingerprints,
    compute_image_fingerprint,
    normalize_series_key,
)


def test_normalize_series_key_catches_wikimedia_numbered_series_and_keeps_years() -> None:
    # Exact v3 Apex Coffee regression: 02 / 03 / 06 are the same Wikimedia photo series
    k2 = normalize_series_key("File:Preparation of cold brew coffee 02.jpg")
    k3 = normalize_series_key("File:Preparation of cold brew coffee 03.jpg")
    k6 = normalize_series_key("File:Preparation of cold brew coffee 06.jpg")
    assert k2 == k3 == k6 == "preparation of cold brew coffee"

    # Must preserve 4-digit historical years so distinct archival works don't collide
    y1 = normalize_series_key("File:Mary Celeste as Amazon in 1861 (cropped).jpg")
    y2 = normalize_series_key("File:New York Harbor 1872.jpg")
    assert "1861" in y1
    assert "1872" in y2
    assert y1 != y2


def test_near_identical_headlines_blocked() -> None:
    assert are_headlines_similar("PEAK DAILY FOCUS", "PEAK DAILY FOCUS")
    assert are_headlines_similar("PEAK DAILY FOCUS", "DAILY PEAK FOCUS")
    assert are_headlines_similar("SMALL-BATCH ROAST", "SMALL BATCH ROASTING")
    assert are_headlines_similar("READY IN 30 SECONDS", "READY IN 30 SECOND")
    assert not are_headlines_similar("DITCH THE CRASH", "POUR OVER ICE")
    assert not are_headlines_similar("SMALL-BATCH ROAST", "READY IN 30 SECONDS")


def test_multi_signal_fingerprint_catches_duplicates_and_crops() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(42)
    base_arr = rng.integers(0, 255, size=(360, 360, 3), dtype=np.uint8)
    base_img = Image.fromarray(base_arr, mode="RGB")
    dr = ImageDraw.Draw(base_img)
    for x in range(20, 340, 40):
        dr.rectangle((x, x // 2, x + 26, x // 2 + 60), fill=(220, 180, 60), outline=(10, 10, 10), width=3)
        dr.ellipse((340 - x, x // 3, 360 - x, x // 3 + 35), fill=(40, 160, 210), outline=(255, 255, 255), width=2)

    # Identical image
    fp1 = compute_image_fingerprint(base_img, with_orb=True)
    fp2 = compute_image_fingerprint(base_img.copy(), with_orb=True)
    sim_same = compare_fingerprints(fp1, fp2)
    assert sim_same.is_similar

    # Distinctly different image
    other_arr = np.zeros((360, 360, 3), dtype=np.uint8)
    other_arr[:, :, 2] = 180
    other_img = Image.fromarray(other_arr, mode="RGB")
    ImageDraw.Draw(other_img).line((0, 0, 360, 360), fill=(255, 255, 255), width=20)
    fp3 = compute_image_fingerprint(other_img, with_orb=True)
    sim_diff = compare_fingerprints(fp1, fp3)
    assert not sim_diff.is_similar


def test_subject_attribution_rejects_arthur_conan_doyle_for_mary_celeste_crew() -> None:
    # Exact v3 Mary Celeste regression: Arthur Conan Doyle wrote fiction about the ship, not a crew member
    scene = Scene(
        3,
        "Captain Benjamin Briggs and his crew vanished from the brigantine in 1872.",
        "19th century sailing ship crew on deck",
        ["captain", "crew", "ship"],
    )
    ok, flags = check_subject_attribution(
        scene,
        topic="Mary Celeste 1872",
        title="File:Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg",
        description="Historical portrait of author Arthur Conan Doyle who wrote about the Mary Celeste",
        categories="British novelists|Mary Celeste",
    )
    assert not ok
    assert any("misattributed_author" in f for f in flags)

    score, era_ok, mflags = score_metadata_relevance(
        scene,
        title="File:Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg",
        description="Portrait of novelist Arthur Conan Doyle",
        categories="British writers",
        topic="Mary Celeste 1872",
    )
    assert not era_ok
    assert score <= 20
    assert mflags

    # Allowed if the scene narration explicitly discusses Arthur Conan Doyle / author
    author_scene = Scene(
        9,
        "Author Arthur Conan Doyle later wrote a famous fictionalized story about the mystery.",
        "portrait of author Arthur Conan Doyle",
        ["author", "doyle", "story"],
    )
    ok_author, _ = check_subject_attribution(
        author_scene,
        topic="Mary Celeste 1872",
        title="File:Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg",
        description="Portrait of author Arthur Conan Doyle",
    )
    assert ok_author


def test_grammar_aware_caption_chunking_fixes_alcohol_barrels_was(tmp_path: Path) -> None:
    # Exact v3 Mary Celeste regression: "ALCOHOL BARRELS WAS" left "WAS" dangling!
    sentence = "Over 1,500 alcohol barrels was still intact inside the wooden hold."
    words = [
        WordTiming(word=w, start=i * 0.35, end=(i + 1) * 0.35)
        for i, w in enumerate(sentence.split())
    ]
    chunks = _group_words_into_safe_chunks(words, words_per_chunk=3, max_chunk_chars=22)
    chunk_texts = [" ".join(w.word for w in ch) for ch in chunks]
    assert not any(is_dangling_caption_chunk(ct) for ct in chunk_texts[:-1]), f"Dangling chunk found: {chunk_texts}"
    assert "alcohol barrels was" not in [ct.lower() for ct in chunk_texts]

    ass_path = build_ass_subtitles(words, tmp_path / "good.ass", title="Mary Celeste", width=1080, height=1920)
    audit = audit_ass_readability(ass_path, width=1080, height=1920)
    assert audit["passed"], f"Expected clean ASS to pass readability audit: {audit}"
    assert audit["dangling_chunks"] == []

    # Verify audit_ass_readability catches a broken ASS file with "ALCOHOL BARRELS WAS"
    bad_ass = tmp_path / "bad.ass"
    bad_ass.write_text(
        "[V4+ Styles]\n"
        "Style: Caption,DejaVu Sans,64,&H00FFFFFF,&H004FD5FF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,5,3,2,90,90,350,1\n"
        "[Events]\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,Caption,,0,0,0,,ALCOHOL BARRELS WAS\n"
        "Dialogue: 0,0:00:02.00,0:00:03.00,Caption,,0,0,0,,STILL INTACT.\n",
        encoding="utf-8",
    )
    bad_audit = audit_ass_readability(bad_ass, width=1080, height=1920)
    assert not bad_audit["passed"]
    assert "ALCOHOL BARRELS WAS" in bad_audit["dangling_chunks"]


def test_archival_editorial_cards_are_unique_and_grounded() -> None:
    pytest.importorskip("PIL")
    used: set[str] = set()
    s1 = Scene(1, "On December 4, 1872, the Mary Celeste was found adrift in the Atlantic.", "ship", ["1872"])
    s2 = Scene(2, "All 1,500 barrels of industrial alcohol remained sealed in the cargo hold.", "barrels", ["barrels"])
    img1, meta1 = render_archival_editorial_card(s1, topic="Mary Celeste", width=1080, height=1920, used_headlines=used)
    img2, meta2 = render_archival_editorial_card(s2, topic="Mary Celeste", width=1080, height=1920, used_headlines=used)
    assert img1.size == (1080, 1920)
    assert img2.size == (1080, 1920)
    assert meta1["theme"] != meta2["theme"]
    assert not are_headlines_similar(meta1["rendered_headline"], meta2["rendered_headline"])


def test_qc_catches_wikimedia_series_and_doyle_misattribution(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from PIL import Image, ImageDraw

    imgs = []
    for idx, col in enumerate(((20, 40, 80), (140, 50, 30), (30, 130, 60)), start=1):
        im = Image.new("RGB", (320, 320), col)
        ImageDraw.Draw(im).rectangle((idx * 25, idx * 25, idx * 25 + 90, idx * 25 + 110), fill=(240, 220, 180))
        p = tmp_path / f"img_{idx}.jpg"
        im.save(p)
        imgs.append(p)

    # Wikimedia series repeat (Apex Coffee v3 regression)
    series_scenes = [
        Scene(1, "Fresh roasted coffee beans ground for cold brew.", "coffee", ["coffee"], image_path=imgs[0], visual_audit={"source": "wikimedia", "source_key": "preparation of cold brew coffee 02", "license": "CC-BY-SA", "commercial_safe": True, "relevance_score": 82, "era_match": True}),
        Scene(2, "Smooth focus at your morning laptop desk.", "desk", ["coffee"], image_path=imgs[1], visual_audit={"source": "wikimedia", "source_key": "coffee laptop workspace", "license": "CC-BY-SA", "commercial_safe": True, "relevance_score": 82, "era_match": True}),
        Scene(3, "Pouring cold brew concentrate over ice.", "pour", ["coffee"], image_path=imgs[2], visual_audit={"source": "wikimedia", "source_key": "preparation of cold brew coffee 06", "license": "CC-BY-SA", "commercial_safe": True, "relevance_score": 82, "era_match": True}),
    ]
    _, passed_s, issues_s, metrics_s = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=series_scenes, title="Apex Coffee")
    assert not passed_s
    assert metrics_s["duplicate_source_pairs"] >= 1
    assert metrics_s["duplicate_penalty"] > 0
    assert any("duplicate_wikimedia_series" in i for i in issues_s)

    # Misattributed author portrait (Mary Celeste v3 regression)
    doyle_scenes = [
        Scene(1, "The Mary Celeste sailed out of New York Harbor in 1872.", "harbor", ["ship"], image_path=imgs[0], visual_audit={"source": "wikipedia", "source_key": "george mccord new york harbor", "license": "Public Domain", "commercial_safe": True, "relevance_score": 86, "era_match": True}),
        Scene(2, "Captain Briggs and his crew vanished without a trace.", "crew", ["captain"], image_path=imgs[1], visual_audit={"source": "wikipedia", "source_key": "arthur conan doyle by herbert rose barraud 1893", "depicted": "Historical portrait of author Arthur Conan Doyle who wrote about the Mary Celeste", "license": "Public Domain", "commercial_safe": True, "relevance_score": 78, "era_match": True}),
    ]
    _, passed_d, issues_d, metrics_d = _run_creative_qc(video_path=tmp_path / "v.mp4", scenes=doyle_scenes, title="Mary Celeste")
    assert not passed_d
    assert metrics_d["attribution_failures"]
    assert any("misattributed" in i for i in issues_d)
