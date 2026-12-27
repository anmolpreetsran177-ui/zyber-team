"""Phase 5 directive fixes: duplicate-caption gate, narration/shot conflicts, graphic text size,
genre presets, brand profiles and content calendar."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from aico.video.models import WordTiming

ASS_HEADER = """[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Montserrat,126,&H00FFFFFF,&H004FD5FF,&H4D000000,&H80000000,-1,0,0,0,100,100,1,0,3,14,0,2,80,110,350,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _scene(idx: int, narration: str, shot: str):
    return SimpleNamespace(
        index=idx,
        narration=narration,
        visual_audit={"source": "client_footage_photo", "title": shot, "depicted": shot, "source_notes": "", "source_file": shot},
    )


def test_duplicate_caption_gate_flags_stacked_overlap(tmp_path: Path):
    from aico.video.captions import audit_ass_readability

    bad = ASS_HEADER + (
        "Dialogue: 0,0:00:25.72,0:00:25.90,Caption,,0,0,0,,ADD A TOUCH\n"
        "Dialogue: 0,0:00:25.80,0:00:26.00,Caption,,0,0,0,,ADD A TOUCH\n"
    )
    p = tmp_path / "bad.ass"
    p.write_text(bad, encoding="utf-8")
    r = audit_ass_readability(p)
    assert r["duplicate_caption_gate_passed"] is False
    assert r["passed"] is False

    p2 = tmp_path / "same.ass"
    p2.write_text(ASS_HEADER + r"Dialogue: 0,0:00:25.72,0:00:26.10,Caption,,0,0,0,,ADD A TOUCH\NADD A TOUCH" + "\n", encoding="utf-8")
    assert audit_ass_readability(p2)["duplicate_caption_gate_passed"] is False

    good = ASS_HEADER + (
        "Dialogue: 0,0:00:25.72,0:00:25.88,Caption,,0,0,0,,ADD A TOUCH\n"
        "Dialogue: 0,0:00:25.88,0:00:26.06,Caption,,0,0,0,,ADD A TOUCH\n"
    )
    p3 = tmp_path / "good.ass"
    p3.write_text(good, encoding="utf-8")
    assert audit_ass_readability(p3)["duplicate_caption_gate_passed"] is True


def test_karaoke_builder_never_overlaps_short_words(tmp_path: Path):
    from aico.video.captions import audit_ass_readability, build_ass_subtitles

    words = [
        WordTiming("Add", 25.72, 25.75),
        WordTiming("a", 25.75, 25.77),  # very short word: old code forced a minimum duration and overlapped
        WordTiming("touch", 25.77, 26.1),
        WordTiming("of", 26.1, 26.13),
        WordTiming("sweetness", 26.13, 26.6),
    ]
    out = build_ass_subtitles(words, tmp_path / "k.ass", style="karaoke", width=1080, height=1920)
    r = audit_ass_readability(out)
    assert r["duplicate_caption_gate_passed"] is True, r["duplicate_caption_events"]


def test_narration_shot_domain_conflicts_detected():
    from aico.video.qc import detect_narration_shot_conflicts

    old = [
        _scene(4, "Freshly ground beans meet precision stovetop brewing for deep flavor.", "11_coffee_grinding_beans.jpg"),
        _scene(8, "From farm harvest to your morning mug, every sip is roasted to order.", "09_a_cup_of_kenyan_coffee.webm: A cup of Kenyan Coffee"),
    ]
    assert {h["scene"] for h in detect_narration_shot_conflicts(old)} == {4, 8}
    new = [
        _scene(4, "Freshly ground beans are the secret to deep, full-bodied flavor in every cup.", "11_coffee_grinding_beans.jpg"),
        _scene(8, "Settle in with your morning mug, rich, smooth, and ready to enjoy.", "09_a_cup_of_kenyan_coffee.webm: A cup of Kenyan Coffee"),
    ]
    assert detect_narration_shot_conflicts(new) == []


def test_graphic_text_size_gate():
    from aico.video.qc import audit_graphic_text_sizes

    ok = audit_graphic_text_sizes(
        [{"graphic": "c1", "role": "title", "size_px": 80, "text": "T"}, {"graphic": "c1", "role": "label", "size_px": 48, "text": "L"}]
    )
    assert ok["graphic_text_gate_passed"] is True
    bad = audit_graphic_text_sizes(
        [{"graphic": "c1", "role": "title", "size_px": 62, "text": "T"}, {"graphic": "c1", "role": "label", "size_px": 30, "text": "L"}]
    )
    assert bad["graphic_text_gate_passed"] is False
    assert len(bad["graphic_text_too_small"]) == 2


def test_genre_presets_are_explicit_and_apply():
    from aico.video.genres import GENRE_PRESETS, apply_genre_preset, resolve_genre
    from aico.video.models import VideoSettings

    assert set(GENRE_PRESETS) == {
        "historical_doc", "crime_mystery", "educational", "business_finance", "product_promo", "podcast_clip",
    }
    for p in GENRE_PRESETS.values():
        assert p.source_priority and p.caption_style in ("karaoke", "bold", "minimal")
        assert p.music_mood in ("mystery", "upbeat", "documentary")
    assert resolve_genre("crime").key == "crime_mystery"
    assert resolve_genre("nope") is None

    base = VideoSettings()
    cfg, preset = apply_genre_preset(base, "business_finance")
    assert preset is not None
    assert cfg.caption_style == "bold" and cfg.visual_source == "procedural"
    assert cfg.duration == preset.target_duration
    assert getattr(cfg, "music_mood") == "upbeat"
    assert base.caption_style == "karaoke"
    cfg2, _ = apply_genre_preset(base, "crime_mystery", keep_caption_style=True)
    assert cfg2.caption_style == "karaoke"


def test_cli_genre_and_workflow_wiring():
    root = Path(__file__).resolve().parents[1]
    yml = (root / ".github" / "workflows" / "render-video.yml").read_text(encoding="utf-8")
    assert "genre:" in yml and "GENRE:" in yml and '--genre "$GENRE"' in yml
    main = (root / "aico" / "__main__.py").read_text(encoding="utf-8")
    assert "--genre" in main and "apply_genre_preset" in main


def _project(tmp_path: Path):
    from aico.agency.clients import ClientBrief, create_project, onboard_client
    from aico.memory import MemoryStore

    mem = MemoryStore(tmp_path / "c.db")
    client = onboard_client(mem, ClientBrief(name="Test Cafe", industry="Coffee"))
    cid = int(client["id"] if isinstance(client, dict) else client)
    proj = create_project(mem, client_id=cid, title="Launch promo")
    pid = int(proj["id"] if isinstance(proj, dict) else proj)
    return mem, cid, pid


def test_calendar_entries_and_delivery_gate(tmp_path: Path):
    from aico.agency.calendar import add_calendar_entry, list_calendar, set_calendar_status

    mem, _cid, pid = _project(tmp_path)
    e = add_calendar_entry(mem, pid, "2027-01-05", "Launch short", platform="youtube_shorts")
    assert e["status"] == "planned"
    assert len(list_calendar(mem, project_id=pid)) == 1
    assert set_calendar_status(mem, e["id"], "in_review")["status"] == "in_review"
    with pytest.raises(PermissionError):
        set_calendar_status(mem, e["id"], "delivered")
    with pytest.raises(ValueError):
        set_calendar_status(mem, e["id"], "bogus")
    with pytest.raises(ValueError):
        add_calendar_entry(mem, 9999, "2027-01-05", "x")
    with pytest.raises(ValueError):
        add_calendar_entry(mem, pid, "not-a-date", "x")


def test_telegram_brand_calendar_genres_commands(tmp_path: Path):
    from aico.config import load_settings
    from aico.orchestrator import Company
    from aico.telegram_bot import TelegramBot

    mem, cid, pid = _project(tmp_path)
    base = load_settings()
    settings = replace(
        base,
        db_path=tmp_path / "c.db",
        llm_provider="mock",
        telegram_token="fake-token",
        telegram_allowed_user_ids=(5430983955,),
    )
    bot = TelegramBot(Company(settings))
    out = bot.dispatch(f"/brand {cid} accent=#D9822B cta=Order_Fresh_Today")
    assert "#D9822B" in out and "Order Fresh Today" in out
    assert "Brand profile" in bot.dispatch(f"/brand {cid}")
    added = bot.dispatch(f"/calendar add {pid} 2027-01-06 Launch_teaser | tiktok")
    assert "added" in added
    cal = bot.dispatch("/calendar")
    assert "Launch_teaser" in cal and "[planned]" in cal
    assert "crime_mystery" in bot.dispatch("/genres")
    blocked = bot.dispatch("/calendar status 1 delivered")
    assert "approval" in blocked.lower()
