"""Phase 4 unit tests: phone-readable caption QC gates, sharpness QC gate, multi-platform exports,
and GitHub Actions/Telegram reliability (retries, idempotency, recovery, usage monitor, 50MB fallback)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from aico.agency.clients import ClientBrief, create_project, onboard_client
from dataclasses import replace
from aico.config import load_settings
from aico.orchestrator import Company
from aico.memory import MemoryStore
from aico.telegram_bot import TelegramBot
from aico.video.captions import audit_ass_readability, build_ass_subtitles
from aico.video.jobs import (
    dispatch_github_render,
    enqueue_video_job,
    recover_interrupted_jobs,
    update_video_job,
)
from aico.video.models import Scene, WordTiming
from aico.video.platforms import (
    PLATFORM_PRESETS,
    export_platform_bundle,
    generate_platform_metadata,
    resolve_platform,
)
from aico.video.qc import _run_creative_qc
from aico.video.reliability import (
    UsageMonitor,
    format_user_error,
    prepare_telegram_delivery,
    retry_with_backoff,
)


def _sample_words() -> list[WordTiming]:
    return [
        WordTiming("Fresh", 0.0, 0.4),
        WordTiming("roasted", 0.4, 0.9),
        WordTiming("coffee", 0.9, 1.4),
        WordTiming("every", 1.4, 1.8),
        WordTiming("single", 1.8, 2.3),
        WordTiming("morning.", 2.3, 2.9),
    ]


def test_caption_size_placement_contrast_and_max_lines_gates(tmp_path: Path) -> None:
    # 1. Valid 9:16, 1:1, 16:9 ASS files pass all readability gates
    for w, h in ((1080, 1920), (1080, 1080), (1920, 1080)):
        ass = build_ass_subtitles(_sample_words(), tmp_path / f"ok_{w}x{h}.ass", width=w, height=h)
        res = audit_ass_readability(ass, width=w, height=h)
        assert res["passed"] is True, f"{w}x{h} failed: {res['issues']}"
        assert res["size_gate_passed"] is True
        assert res["placement_gate_passed"] is True
        assert res["contrast_gate_passed"] is True
        assert res["max_lines_gate_passed"] is True
        assert res["max_lines_per_event"] <= 2
        if h > w:
            assert 5.5 <= res["font_size_pct"] <= 9.5

    # 2. Tiny mid-frame 3-line caption fails mandatory gates
    bad_ass = tmp_path / "bad.ass"
    bad_ass.write_text(
        r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,DejaVu Sans,42,&H00FFFFFF,&H004FD5FF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,1,0,5,90,90,850,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:02.00,Caption,,0,0,0,,LINE ONE\NLINE TWO\NLINE THREE
""",
        encoding="utf-8",
    )
    bad = audit_ass_readability(bad_ass, width=1080, height=1920)
    assert bad["passed"] is False
    assert bad["size_gate_passed"] is False
    assert bad["placement_gate_passed"] is False
    assert bad["contrast_gate_passed"] is False
    assert bad["max_lines_gate_passed"] is False


def test_qc_rejects_blurry_client_footage_shot(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    scenes = [
        Scene(
            index=1,
            narration="Freshly ground beans meet stovetop brewing.",
            visual_prompt="stovetop coffee brewing",
            duration=4.0,
            visual_audit={
                "source": "client_footage_video",
                "shot_id": "moka_01",
                "source_file": "moka.webm",
                "start_sec": 0.0,
                "end_sec": 4.0,
                "license": "CC BY 3.0",
                "license_verified": True,
                "commercial_safe": True,
                "relevance_score": 92,
                "cleanliness": 70,
                "sharpness": 57.8,  # blurry (< 110.0 gate)
            },
        )
    ]
    c_score, c_passed, c_issues, _ = _run_creative_qc(
        video_path=tmp_path / "dummy.mp4",
        scenes=scenes,
        script_text=scenes[0].narration,
        title="RoastCraft",
        hook="Fresh coffee",
    )
    assert c_passed is False
    assert any("blurry client footage" in i for i in c_issues)
    assert c_score < 90


def test_platform_presets_metadata_and_export_bundle(tmp_path: Path) -> None:
    assert set(PLATFORM_PRESETS.keys()) >= {
        "youtube_shorts",
        "youtube_long",
        "instagram_reels",
        "tiktok",
        "facebook_reels",
        "linkedin",
    }
    assert resolve_platform("ig").key == "instagram_reels"
    assert resolve_platform("tt").key == "tiktok"

    long_title = "A " * 90 + "Very Long Title That Exceeds Every Platform Limit"
    long_summary = "Detailed explanation " * 250
    for key, preset in PLATFORM_PRESETS.items():
        meta = generate_platform_metadata(
            key,
            title=long_title,
            hook="Hook line",
            summary=long_summary,
            brand_name="RoastCraft",
            niche="specialty coffee",
        )
        assert meta.approval_required is True
        if preset.title_max_chars > 0:
            assert len(meta.title) <= preset.title_max_chars
        else:
            assert meta.title == ""
        assert len(meta.description) <= preset.description_max_chars
        assert len(meta.hashtags) <= preset.max_hashtags

    # Mock ffprobe & ffmpeg so export_platform_bundle works even in lightweight CI without ffmpeg
    src_mp4 = tmp_path / "source.mp4"
    src_mp4.write_bytes(b"fake-mp4-bytes" * 200)

    def _fake_run(cmd, **kwargs):
        out = Path(cmd[-1])
        out.write_bytes(b"fake-output-bytes")
        return MagicMock(returncode=0)

    with patch("aico.video.platforms._probe_basic", return_value=(1080, 1920, 38.0)), patch(
        "aico.video.platforms.subprocess.run", side_effect=_fake_run
    ):
        bundle = export_platform_bundle(
            src_mp4,
            "instagram_reels",
            tmp_path / "exports",
            title="RoastCraft Promo",
            hook="From cherry to cup",
            summary="Small-batch specialty coffee.",
            brand_name="RoastCraft",
        )
        assert bundle.video_path.is_file()
        assert bundle.caption_path.is_file()
        assert bundle.thumbnail_path.is_file()
        assert bundle.metadata_path.is_file()
        meta_json = json.loads(bundle.metadata_path.read_text(encoding="utf-8"))
        assert meta_json["platform"] == "instagram_reels"
        assert meta_json["metadata"]["approval_required"] is True


def test_reliability_retry_idempotency_recovery_usage_and_50mb_fallback(tmp_path: Path) -> None:
    # 1. retry_with_backoff succeeds after transient errors
    attempts = {"n": 0}
    sleeps: list[float] = []

    def _flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("transient HTTP 503")
        return "ok"

    assert retry_with_backoff(_flaky, max_attempts=3, base_delay=0.5, sleep_fn=sleeps.append) == "ok"
    assert sleeps == [0.5, 1.0]

    # 2. Idempotency deduplication & interrupted-job recovery
    mem = MemoryStore(tmp_path / "rel.db")
    j1 = enqueue_video_job(mem, kind="makevideo", payload="Compound interest explained", duration=40)
    j2 = enqueue_video_job(mem, kind="makevideo", payload="Compound interest explained", duration=40)
    assert j1["id"] == j2["id"]
    assert j2["deduplicated"] is True

    # Simulate stale interrupted render (60 min ago)
    old_ts = (datetime.now(timezone.utc) - timedelta(minutes=60)).isoformat(timespec="seconds")
    update_video_job(mem, j1["id"], status="rendering", heartbeat_at=old_ts, updated_at=old_ts)
    rec1 = recover_interrupted_jobs(mem, stale_after_minutes=35)
    assert len(rec1) == 1
    assert rec1[0]["status"] == "queued"
    assert rec1[0]["attempt"] == 2

    # Simulate second interruption -> exceeds max_attempts=2 -> marked failed with clear user message
    update_video_job(mem, j1["id"], status="rendering", heartbeat_at=old_ts, updated_at=old_ts)
    rec2 = recover_interrupted_jobs(mem, stale_after_minutes=35)
    assert len(rec2) == 1
    assert rec2[0]["status"] == "failed"

    # 3. UsageMonitor: Gemini 429 counter & cooldown + Actions minutes
    um = UsageMonitor(mem)
    um.record_gemini_call(ok=True, status_code=200)
    um.record_gemini_call(ok=False, status_code=429)
    um.record_actions_minutes(12.5)
    s = um.summary()
    assert s["gemini_calls"] == 2
    assert s["gemini_429_count"] == 1
    assert s["gemini_cooling_down"] is True
    assert s["actions_minutes_est"] == 12.5

    # 4. Clear user-facing errors & secret redaction
    assert "429" in format_user_error("HTTP 429 RESOURCE_EXHAUSTED")
    assert "50 MB" in format_user_error("413 Request Entity Too Large")
    assert "[REDACTED]" in format_user_error("failed with AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234")

    # 5. Telegram 50 MB delivery: direct, auto-compressed, and artifact fallback
    small_mp4 = tmp_path / "small.mp4"
    small_mp4.write_bytes(b"x" * 1024)
    p_dir = prepare_telegram_delivery(small_mp4, max_mb=49.0, run_id="999", repo="org/repo")
    assert p_dir.method == "telegram_direct"

    big_mp4 = tmp_path / "big.mp4"
    big_mp4.write_bytes(b"x" * (2 * 1024 * 1024))  # 2 MB, test with max_mb=1.0

    def _ok_comp(src: Path, dst: Path, target_mb: float) -> Path:
        dst.write_bytes(b"y" * (300 * 1024))
        return dst

    p_comp = prepare_telegram_delivery(big_mp4, max_mb=1.0, compressor=_ok_comp)
    assert p_comp.method == "telegram_compressed"

    def _fail_comp(src: Path, dst: Path, target_mb: float) -> Path:
        raise RuntimeError("ffmpeg failed")

    p_fb = prepare_telegram_delivery(big_mp4, max_mb=1.0, run_id="12345", repo="org/repo", compressor=_fail_comp)
    assert p_fb.method == "artifact_fallback"
    assert "https://github.com/org/repo/actions/runs/12345" in p_fb.fallback_url

    # 6. dispatch_github_render retries transient 503 then succeeds
    call_count = {"n": 0}

    class _FakeResp:
        def __init__(self, code: int, text: str = ""):
            self.status_code = code
            self.text = text

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def post(self, *a, **kw):
            call_count["n"] += 1
            return _FakeResp(503, "busy") if call_count["n"] == 1 else _FakeResp(204)

    with patch.dict("os.environ", {"GITHUB_TOKEN": "tok", "GITHUB_REPOSITORY": "org/repo"}), patch(
        "aico.video.jobs.httpx.Client", _FakeClient
    ), patch("aico.video.reliability.time.sleep", lambda _: None):
        from aico.video.models import VideoSettings
        ok, url = dispatch_github_render(j1, VideoSettings())
        assert ok is True
        assert call_count["n"] == 2
        assert "render-video.yml" in url


def test_telegram_platforms_export_and_usage_commands(tmp_path: Path) -> None:
    base = load_settings()
    settings = replace(
        base,
        db_path=tmp_path / "tg.db",
        llm_provider="mock",
        telegram_token="fake-token",
        telegram_allowed_user_ids=(5430983955,),
    )
    company = Company(settings)
    bot = TelegramBot(company)

    # /platforms
    out_p = bot.dispatch("/platforms")
    assert "instagram_reels" in out_p and "tiktok" in out_p and "linkedin" in out_p

    # /usage
    out_u = bot.dispatch("/usage")
    assert "Gemini calls:" in out_u and "GitHub Actions est:" in out_u

    # /export_platform creates bundle + pending approval gate (never publishes)
    client = onboard_client(company.memory, ClientBrief(name="DemoBrand", industry="Coffee"))
    proj = create_project(company.memory, client_id=client["id"], title="DemoBrand Promo")
    src = tmp_path / "promo.mp4"
    src.write_bytes(b"fake-mp4" * 100)

    def _fake_run(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"fake")
        return MagicMock(returncode=0)

    with patch("aico.video.platforms._probe_basic", return_value=(1080, 1920, 35.0)), patch(
        "aico.video.platforms.subprocess.run", side_effect=_fake_run
    ):
        out_exp = bot.dispatch(f"/export_platform {proj['id']} tiktok {src}")
    assert "Approval Gate #" in out_exp
    assert "nothing published" in out_exp
    assert "tiktok" in out_exp
