"""Unit & regression tests for Phase 2: grammar/editorial gate, archival cards, vessel matching & aspect ratios."""

from __future__ import annotations

from pathlib import Path

import pytest

from aico.video.grammar import (
    audit_editorial_language,
    check_headline_grammar,
    clean_promo_copy,
    find_article_errors,
    fix_indefinite_articles,
)
from aico.video.models import Scene
from aico.video.qc import _run_creative_qc
from aico.video.semantic import check_era_and_artifacts, check_subject_attribution, detect_story_era


def test_grammar_catches_exact_bad_strings():
    for bad in ("YET THE VESSEL", "INSIDE THE CARGO", "WHAT ACTUALLY HAPPENED", "ADD SPLASH OAT"):
        errs = check_headline_grammar(bad)
        assert errs, f"Expected grammar checker to flag '{bad}'"

    for good in (
        "1,701 BARRELS OF ALCOHOL",
        "LAST LOG ENTRY: NOV 25, 1872",
        "SEAWORTHY AND STOCKED",
        "SILKY OAT MILK SWIRL",
        "READY IN 30 SECONDS",
    ):
        assert check_headline_grammar(good) == [], f"Unexpected error on valid headline '{good}'"

    art_errs = find_article_errors("A ULTRA POTENT COLD")
    assert art_errs, "Expected article error for 'A ULTRA POTENT COLD'"
    assert fix_indefinite_articles("Crafted into a ultra potent cold brew") == "Crafted into an ultra potent cold brew"
    cleaned = clean_promo_copy("Crafted into a ultra potent cold brew concentrate.", is_promo=True)
    assert "a ultra" not in cleaned.lower()
    assert "ultra potent" not in cleaned.lower()


def test_editorial_cards_never_emit_fragments_and_support_all_aspects():
    pytest.importorskip("PIL")
    from aico.video.editorial_cards import render_archival_editorial_card

    scenes = [
        Scene(3, "Inside the cargo hold sat 1,701 barrels of industrial alcohol.", "cargo barrels", ["barrels"]),
        Scene(6, "The captain's logbook showed the last entry was made ten days prior.", "logbook", ["logbook"]),
        Scene(8, "Yet the vessel was completely seaworthy and equipped to survive any storm.", "ship", ["ship"]),
        Scene(12, "What actually happened on the Mary Celeste remains an unsolved maritime nightmare.", "mystery", ["mystery"]),
    ]
    used: set[str] = set()
    themes_seen: set[str] = set()
    for idx, (sc, dims) in enumerate(zip(scenes, [(1080, 1920), (1080, 1080), (1920, 1080), (1080, 1920)])):
        img, meta = render_archival_editorial_card(
            sc,
            topic="The Unsolved Mystery of the Mary Celeste",
            width=dims[0],
            height=dims[1],
            used_headlines=used,
            card_seq=idx,
        )
        assert img.size == dims
        hl = meta["rendered_headline"]
        assert hl not in {"YET THE VESSEL", "INSIDE THE CARGO", "WHAT ACTUALLY HAPPENED"}
        assert check_headline_grammar(hl) == [], f"Bad editorial card headline generated: {hl}"
        themes_seen.add(meta["theme"])
    assert len(themes_seen) == 4


def test_brand_graphics_fixes_add_splash_oat_and_dedupes_checklist_pills():
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    from aico.video.brand_graphics import _extract_benefit_pills, extract_brand_profile, render_brand_scene

    s7 = Scene(7, "Add a splash of oat milk and watch it swirl into a creamy masterpiece.", "oat milk coffee", ["oat milk"])
    s11 = Scene(11, "No jittery spikes, and absolutely zero painful afternoon energy crash.", "coffee energy", ["energy"])
    profile = extract_brand_profile("Apex Coffee Roasters cold brew promo", [s7, s11])

    used_hl: set[str] = set()
    used_pills: set[str] = set()
    img7, meta7 = render_brand_scene(s7, profile, used_headlines=used_hl, used_pills=used_pills)
    assert meta7["rendered_headline"] != "ADD SPLASH OAT"
    assert check_headline_grammar(meta7["rendered_headline"]) == []
    assert img7.size == (1080, 1920)

    pills_a = _extract_benefit_pills(s7, profile, used_pills=used_pills, headline="SILKY OAT MILK SWIRL")
    pills_b = _extract_benefit_pills(s11, profile, used_pills=used_pills, headline="ZERO HARSH CRASH")
    assert len(pills_a) == 3 and len(pills_b) == 3
    assert set(pills_a).isdisjoint(set(pills_b)), f"Repeated checklist pills: {set(pills_a) & set(pills_b)}"
    assert "ZERO HARSH CRASH" not in pills_b

    img_sq, _ = render_brand_scene(s7, profile, width=1080, height=1080, used_headlines=set(), used_pills=set())
    img_wide, _ = render_brand_scene(s11, profile, width=1920, height=1080, used_headlines=set(), used_pills=set())
    assert img_sq.size == (1080, 1080)
    assert img_wide.size == (1920, 1080)


def test_vessel_type_and_historical_anachronism_guards():
    s11 = Scene(11, "Modern science still cannot explain why experienced sailors fled the ship.", "1870s brigantine", ["brigantine"])
    ok_clipper, flags = check_subject_attribution(
        s11,
        topic="The Unsolved Mystery of the Mary Celeste",
        title="File:Cutty Sark full-rigged three-masted clipper ship.jpg",
        description="A late 19th century three-masted full-rigged clipper ship under sail.",
    )
    assert not ok_clipper
    assert any("vessel_mismatch" in f for f in flags)

    ok_brig, flags_ok = check_subject_attribution(
        s11,
        topic="The Unsolved Mystery of the Mary Celeste",
        title="File:Mary Celeste as Amazon 1861 painting.jpg",
        description="An 1861 watercolor of the two-masted brigantine Amazon (later Mary Celeste).",
    )
    assert ok_brig, f"Unexpected rejection: {flags_ok}"

    era = detect_story_era("In 1872, the brigantine Mary Celeste was found adrift in the Atlantic.")
    ok_liner, f_liner = check_era_and_artifacts(era, "File:Ssus-cc-dining-saloon.jpg SS United States dining saloon")
    assert not ok_liner and f_liner
    ok_flickr, f_flickr = check_era_and_artifacts(era, "File:A Lonely Ship Sailing In The Aegean Sea (45409937744).jpg")
    assert not ok_flickr and f_flickr


def test_qc_fails_repeated_checklist_and_article_error_and_slideshow_ratio(tmp_path: Path):
    s_bad1 = Scene(
        1,
        "Crafted into a ultra potent cold brew concentrate.",
        "coffee",
        ["coffee"],
        visual_audit={
            "source": "brand_graphics",
            "license": "CC0",
            "commercial_safe": True,
            "relevance_score": 90,
            "era_match": True,
            "brand_meta": {
                "rendered_headline": "ADD SPLASH OAT",
                "illustration_type": "benefits",
                "benefit_pills": ["SMOOTH CLEAN ENERGY", "ZERO HARSH CRASH", "READY IN 30 SECONDS"],
            },
        },
    )
    s_bad2 = Scene(
        2,
        "Enjoy zero afternoon energy crash every single day.",
        "coffee",
        ["coffee"],
        visual_audit={
            "source": "brand_graphics",
            "license": "CC0",
            "commercial_safe": True,
            "relevance_score": 90,
            "era_match": True,
            "brand_meta": {
                "rendered_headline": "ZERO HARSH CRASH",
                "illustration_type": "benefits",
                "benefit_pills": ["ZERO AFTERNOON CRASH", "SMOOTH CLEAN ENERGY", "ZERO HARSH CRASH"],
            },
        },
    )
    lang = audit_editorial_language([s_bad1, s_bad2], captions_text="A ULTRA POTENT COLD", is_promo=True)
    assert not lang["passed"]
    assert lang["hard_fail"]
    assert lang["article_errors"]
    assert lang["headline_issues"]
    assert lang["duplicate_checklist_phrases"] >= 2
    assert lang["hype_issues"]

    doc_scenes = []
    for i in range(1, 13):
        is_card = i in (3, 6, 8, 10, 12)
        doc_scenes.append(
            Scene(
                i,
                f"Historical documentary scene {i} about the 1872 Mary Celeste Atlantic voyage.",
                "ship",
                ["ship"],
                visual_audit={
                    "source": "archival_editorial" if is_card else "wikipedia",
                    "source_key": f"unique_src_{i}",
                    "license": "CC0" if is_card else "Public Domain",
                    "commercial_safe": True,
                    "relevance_score": 84,
                    "era_match": True,
                    "editorial_meta": {"rendered_headline": f"VERIFIED RECORD #{i}"} if is_card else {},
                },
            )
        )
    pytest.importorskip("numpy")
    score, passed, issues, metrics = _run_creative_qc(
        video_path=tmp_path / "dummy.mp4",
        scenes=doc_scenes,
        script_text=" ".join(s.narration for s in doc_scenes),
        title="Mary Celeste",
        hook=doc_scenes[0].narration,
    )
    assert not passed
    assert metrics["editorial_card_ratio"] > 0.35
    assert any("too many archival text cards" in iss for iss in issues)
