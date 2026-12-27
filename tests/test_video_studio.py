"""Unit & integration tests for the Zyber AI Video Production Studio."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from aico.agents.content import is_video_production_goal
from aico.config import Settings
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.telegram_bot import TelegramBot
from aico.video.captions import build_ass_subtitles, proportional_word_timings
from aico.video.clipper import _build_crop_filter, select_best_moments
from aico.video.jobs import (
    enqueue_video_job,
    list_video_jobs,
    load_video_settings,
    parse_makevideo_args,
    update_video_setting,
)
from aico.video.models import Scene, VideoSettings, WordTiming
from aico.video.qc import run_qc
from aico.video.scriptgen import generate_script_plan


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="mock",
        llm_model="mock",
        llm_base_url="",
        llm_api_key="",
        live_search=False,
        db_path=tmp_path / "test.db",
        log_level="WARNING",
        telegram_token="123:test-token",
        telegram_allowed_user_ids=(42,),
        telegram_webhook_secret="",
        http_timeout=10.0,
        max_goal_chars=2000,
        max_retries=1,
        tts_enabled=False,
        content_dir=tmp_path / "content",
    )


def test_parse_makevideo_args() -> None:
    topic, dur = parse_makevideo_args("The unsolved D.B. Cooper hijacking 45s", default_duration=40)
    assert topic == "The unsolved D.B. Cooper hijacking"
    assert dur == 45

    topic2, dur2 = parse_makevideo_args("Short crime mystery", default_duration=40)
    assert topic2 == "Short crime mystery"
    assert dur2 == 40


def test_video_settings_persistence_and_validation(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "mem.db")
    cfg = load_video_settings(mem)
    assert cfg.voice == "en_US-ryan-medium"
    assert cfg.duration == 40

    ok, _msg, cfg = update_video_setting(mem, "duration", "50s")
    assert ok and cfg.duration == 50

    ok, _msg, cfg = update_video_setting(mem, "caption_style", "bold")
    assert ok and cfg.caption_style == "bold"

    ok, msg, _cfg = update_video_setting(mem, "voice", "nonexistent-voice")
    assert not ok and "Invalid voice" in msg


def test_scriptgen_crime_fallback_and_script_split() -> None:
    plan = generate_script_plan(None, "A famous unsolved crime mystery", duration=40)
    assert plan.mood == "mystery"
    assert len(plan.scenes) >= 6
    assert plan.hook == plan.scenes[0].narration

    long_script = (
        "In 1971 a passenger boarded Flight 305 in Portland. "
        "He wore a dark business suit and carried a black briefcase. "
        "After takeoff he handed the flight attendant a note claiming he had a bomb. "
        "He demanded two hundred thousand dollars and four parachutes. "
        "Then he jumped into a freezing thunderstorm and vanished forever."
    )
    plan2 = generate_script_plan(None, long_script, duration=30)
    assert len(plan2.scenes) >= 5


def test_ass_karaoke_subtitles_generation(tmp_path: Path) -> None:
    scenes = [
        Scene(index=1, narration="In 1971 a man vanished.", visual_prompt="noir"),
        Scene(index=2, narration="Nobody ever solved the case.", visual_prompt="file"),
    ]
    spans = [(0.0, 2.5), (2.5, 5.0)]
    words = proportional_word_timings(scenes, spans)
    assert len(words) == 10
    ass = build_ass_subtitles(words, tmp_path / "caps.ass", title="D.B. Cooper", style="karaoke")
    text = ass.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in text
    assert "PlayResY: 1920" in text
    assert "Dialogue:" in text
    assert "D.B. COOPER" in text


def test_crop_filter_and_moment_selection() -> None:
    vf = _build_crop_filter(1920, 1080, 0.5, 1080, 1920)
    assert "crop=608:1080:" in vf
    assert "scale=1080:1920" in vf

    words = [WordTiming(word=f"mystery{i}", start=i * 0.5, end=i * 0.5 + 0.4) for i in range(120)]
    moments = select_best_moments(words, 60.0, llm=None, max_clips=2, clip_len=25.0)
    assert len(moments) == 2
    assert moments[0].end <= moments[1].start + 1.0


def test_telegram_video_commands_preserve_existing(tmp_path: Path) -> None:
    company = Company(_make_settings(tmp_path))
    bot = TelegramBot(company)

    assert "/makevideo" in bot.dispatch("/help")
    assert "/clipvideo" in bot.dispatch("/help")
    assert "No video jobs yet" in bot.dispatch("/video_status")
    assert "empty" in bot.dispatch("/video_queue").lower()

    r1 = bot.dispatch("/video_settings duration 35")
    assert "Updated duration" in r1
    assert "duration: 35s" in bot.dispatch("/video_settings")

    r2 = bot.dispatch("/makevideo The vanished flight 35s")
    assert "Queued Video Job #1" in r2
    assert "#1 [queued] makevideo" in bot.dispatch("/video_queue")
    assert "Latest Video Job #1" in bot.dispatch("/video_status")

    r3 = bot.dispatch("/clipvideo https://example.com/sample.mp4")
    assert "Queued Video Job #2" in r3

    # Oversized upload rejected cleanly with 20 MB explanation
    over = bot._handle_uploaded_video(42, {"file_id": "abc", "file_size": 25 * 1024 * 1024})
    assert "20 MB" in over

    assert is_video_production_goal("Create a short video about a crime mystery")
    assert not is_video_production_goal("Research 10 small businesses")


def test_qc_rejects_missing_file(tmp_path: Path) -> None:
    qc = run_qc(tmp_path / "does_not_exist.mp4")
    assert not qc.passed
    assert qc.score == 0


def test_end_to_end_script_to_video_and_clipper_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from aico.video.clipper import render_long_to_shorts
    from aico.video.render import render_script_to_video

    monkeypatch.setenv("AICO_VIDEO_TEST_TTS", "1")
    monkeypatch.setenv("AICO_VIDEO_SKIP_WHISPER", "1")

    cfg = VideoSettings(duration=20, visual_source="procedural", caption_style="karaoke")
    out_mp4 = tmp_path / "short_test.mp4"
    res = render_script_to_video("A classic unsolved crime mystery", out_mp4, llm=None, settings=cfg)
    assert res.ok, f"Script-to-Video QC failed: {res.qc.summary_line()}"
    assert out_mp4.is_file()
    assert res.qc.metrics["width"] == 1080
    assert res.qc.metrics["height"] == 1920

    # Also test Pipeline B (Long-Video-to-Shorts) on the rendered MP4!
    clips = render_long_to_shorts(out_mp4, tmp_path / "clips", llm=None, settings=cfg, max_clips=1, clip_len=12.0)
    assert len(clips) == 1
    assert clips[0].ok, f"Clipper QC failed: {clips[0].qc.summary_line()}"
    assert clips[0].output_path is not None and clips[0].output_path.is_file()


def test_ass_title_fade_tag_uses_literal_backslash(tmp_path: Path) -> None:
    words = [WordTiming(word="Mystery", start=0.0, end=0.8)]
    ass = build_ass_subtitles(words, tmp_path / "fade.ass", title="Mary Celeste", style="karaoke")
    text = ass.read_text(encoding="utf-8")
    assert r"{\fad(200,400)}" in text
    assert "\x0cad" not in text


def test_visual_relevance_rejects_offtopic_portraits_and_fire_departments() -> None:
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from aico.video.visuals import _CandidatePhoto, _crop_pollinations_watermark, _score_candidate
    from PIL import Image

    scene = Scene(
        index=1,
        narration="The FBI gathered marked twenty dollar bills and four parachutes.",
        visual_prompt="stack of vintage twenty dollar bills under a desk lamp",
        keywords=["twenty dollar bill", "cash", "money"],
    )
    john_money = _CandidatePhoto(
        url="https://example.com/jm.jpg",
        title="File:John Money (1996) (cropped).jpg",
        description="Psychologist John Money in 1996",
        categories="Living people|Psychologists from New Zealand",
        credit="Wikimedia",
        width=800,
        height=1000,
        source="wikimedia",
    )
    fire_dept = _CandidatePhoto(
        url="https://example.com/fd.jpg",
        title="File:LeFloreCountyMoneyVolFire.JPG",
        description="Money Volunteer Fire Department in Leflore County, Mississippi",
        categories="Fire stations in Mississippi",
        credit="Wikimedia",
        width=1200,
        height=900,
        source="wikimedia",
    )
    real_cash = _CandidatePhoto(
        url="https://example.com/cash.jpg",
        title="File:US twenty dollar bills stack.jpg",
        description="Stack of United States twenty dollar bills cash currency",
        categories="Banknotes of the United States",
        credit="Wikimedia",
        width=1200,
        height=900,
        source="wikimedia",
    )

    assert _score_candidate(john_money, scene, topic="D. B. Cooper") < 0
    assert _score_candidate(fire_dept, scene, topic="D. B. Cooper") < 0
    assert _score_candidate(real_cash, scene, topic="D. B. Cooper") >= 5.0

    # Verify Pollinations watermark crop trims bottom 9%
    raw_img = Image.new("RGB", (768, 1440), color=(40, 50, 60))
    cropped = _crop_pollinations_watermark(raw_img)
    assert cropped.width == 768
    assert cropped.height < 1350


def test_sync_github_render_status_flips_rendering_to_done(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from aico.video.jobs import sync_github_render_status, update_video_job

    mem = MemoryStore(tmp_path / "sync.db")
    job = enqueue_video_job(mem, kind="makevideo", payload="Mary Celeste", duration=40)
    update_video_job(
        mem,
        job["id"],
        status="rendering",
        workflow_url="https://github.com/user/repo/actions/workflows/render-video.yml",
    )

    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")
    monkeypatch.setenv("GITHUB_REPOSITORY", "user/repo")

    class _FakeResp:
        status_code = 200
        def json(self):
            return {
                "workflow_runs": [
                    {
                        "id": 999111,
                        "status": "completed",
                        "conclusion": "success",
                        "created_at": "2099-01-01T00:00:00Z",
                        "html_url": "https://github.com/user/repo/actions/runs/999111",
                    }
                ]
            }

    class _FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, *a, **kw): return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    sync_github_render_status(mem)
    updated = list_video_jobs(mem, limit=1)[-1]
    assert updated["status"] == "done"
    assert updated["workflow_url"].endswith("/runs/999111")


def test_visual_relevance_rejects_domestic_food_craft_and_camera_id_openverse() -> None:
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from aico.video.visuals import _CandidatePhoto, _score_candidate

    scene = Scene(
        index=5,
        narration="Inside the cargo hold, every barrel and wooden crate remained untouched.",
        visual_prompt="dark 19th century sailing ship cargo hold with oak barrels and wooden crates",
        keywords=["wooden crates", "cargo hold", "ship deck"],
    )
    bad_candidates = [
        _CandidatePhoto(
            url="https://example.com/1.jpg",
            title="Empty terracotta pots wooden crate",
            description="Empty terracotta pots wooden crate",
            categories="",
            credit="Openverse/rawpixel",
            width=1200,
            height=900,
            source="openverse",
        ),
        _CandidatePhoto(
            url="https://example.com/2.jpg",
            title="Wooden crates, Rossell tea",
            description="Wooden crates, Rossell tea",
            categories="",
            credit="Openverse/rawpixel",
            width=1200,
            height=900,
            source="openverse",
        ),
        _CandidatePhoto(
            url="https://example.com/3.jpg",
            title="Cookies cooling parchment paper cooling",
            description="Cookies cooling parchment paper cooling",
            categories="",
            credit="Openverse/rawpixel",
            width=1200,
            height=900,
            source="openverse",
        ),
        _CandidatePhoto(
            url="https://example.com/4.jpg",
            title="Colorful wooden crates used as creative wall shelves with plants",
            description="Colorful wooden crates wall shelves",
            categories="",
            credit="Openverse/flickr",
            width=1200,
            height=900,
            source="openverse",
        ),
        _CandidatePhoto(
            url="https://example.com/5.jpg",
            title="DSC_7569: a long hallway with wooden shutters leading to another room",
            description="DSC_7569 hallway wooden shutters",
            categories="",
            credit="Openverse/flickr",
            width=1200,
            height=900,
            source="openverse",
        ),
    ]
    for cand in bad_candidates:
        assert _score_candidate(cand, scene, topic="The unsolved mystery of the Mary Celeste") < 0, cand.title

    good_ship = _CandidatePhoto(
        url="https://example.com/ship.jpg",
        title="File:Sailing ship wooden deck Atlantic Ocean.jpg",
        description="19th century sailing ship wooden deck cargo barrels",
        categories="Sailing ships",
        credit="Wikimedia Commons",
        width=1200,
        height=900,
        source="wikimedia",
    )
    assert _score_candidate(good_ship, scene, topic="The unsolved mystery of the Mary Celeste") >= 4.0


def test_fetch_wikimedia_updates_used_titles_without_name_error(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from PIL import Image
    import aico.video.visuals as visuals_mod

    cand = visuals_mod._CandidatePhoto(
        url="https://example.com/brig.jpg",
        title="File:Mary Celeste brigantine sailing ship.jpg",
        description="Sailing ship brigantine on the Atlantic Ocean",
        categories="Sailing ships",
        credit="Wikimedia Commons: File:Mary Celeste brigantine sailing ship.jpg (PUBLIC DOMAIN)",
        width=1200,
        height=900,
        source="wikimedia",
    )
    monkeypatch.setattr(visuals_mod, "_search_wikimedia_candidates", lambda client, q, limit=12: [cand])
    monkeypatch.setattr(visuals_mod, "_download_photo", lambda client, url: Image.new("RGB", (800, 1000), (30, 50, 70)))

    used_urls: set[str] = set()
    used_titles: set[str] = set()
    scene = Scene(
        index=1,
        narration="The brigantine Mary Celeste sailed across the Atlantic.",
        visual_prompt="sailing ship on the atlantic ocean",
        keywords=["sailing ship", "atlantic ocean"],
    )
    img, credit = visuals_mod._fetch_wikimedia(
        scene.keywords,
        used_urls,
        scene=scene,
        topic="Mary Celeste",
        used_titles=used_titles,
    )
    assert img is not None
    assert "Mary Celeste" in credit
    assert cand.url in used_urls
    assert cand.title.lower() in used_titles

    # Second call with same used_titles skips duplicate title even if URL differs
    cand_dup = visuals_mod._CandidatePhoto(
        url="https://example.com/brig_mirror.jpg",
        title=cand.title,
        description=cand.description,
        categories=cand.categories,
        credit=cand.credit,
        width=1200,
        height=900,
        source="wikimedia",
    )
    monkeypatch.setattr(visuals_mod, "_search_wikimedia_candidates", lambda client, q, limit=12: [cand_dup])
    img2, _ = visuals_mod._fetch_wikimedia(
        scene.keywords,
        used_urls,
        scene=scene,
        topic="Mary Celeste",
        used_titles=used_titles,
    )
    assert img2 is None


def test_ass_long_title_wraps_within_vertical_frame(tmp_path: Path) -> None:
    words = [WordTiming(word="Space", start=0.0, end=0.8)]
    ass = build_ass_subtitles(words, tmp_path / "wrap.ass", title="Preparation vs. Adaptability in Space", style="karaoke")
    text = ass.read_text(encoding="utf-8")
    assert r"\N" in text
    assert "PREPARATION VS." in text
