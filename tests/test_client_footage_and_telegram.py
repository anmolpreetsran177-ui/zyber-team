"""Unit tests for Phase 3: Client-footage product workflow, QC gates, and Telegram client commands."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from aico.agency.clients import (
    ClientBrief,
    attach_project_media,
    create_project,
    get_brand_profile,
    get_latest_project_script,
    get_project,
    list_delivery_history,
    list_project_media,
    onboard_client,
    record_delivery,
    save_project_script,
    set_brand_profile,
)
from aico.approvals import ApprovalRequiredError, request_approval, resolve_approval
from aico.config import load_settings
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.telegram_bot import TelegramBot
from aico.video.footage import (
    BrandProfile,
    CandidateShot,
    IngestedMedia,
    analyze_shot_quality,
    compute_smart_crop,
    generate_preview_video,
    match_shots_to_scenes,
    render_brand_cta_card,
)
from aico.video.models import Scene
from aico.video.qc import _run_creative_qc


def _make_company(tmp_path: Path) -> Company:
    base = load_settings()
    settings = replace(
        base,
        db_path=tmp_path / "test.db",
        llm_provider="mock",
        telegram_token="123456:TESTTOKEN",
        telegram_allowed_user_ids=(5430983955,),
    )
    return Company(settings=settings)


def _make_test_mp4(path: Path, dur: float = 1.5) -> Path:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=24:duration={dur}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ]
    subprocess.run(cmd, check=True, timeout=30)
    return path


def test_client_brand_media_script_and_approval_gated_delivery(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "agency.db")
    client = onboard_client(mem, ClientBrief(name="RoastCraft", industry="Coffee", package="ad_promo"))
    bp = set_brand_profile(mem, client["id"], accent_color="#D9822B", tagline="Freshly Roasted")
    assert bp["accent_color"] == "#D9822B"
    assert get_brand_profile(mem, client["id"])["tagline"] == "Freshly Roasted"

    proj = create_project(mem, client_id=client["id"], title="Coffee Promo", service_type="ad_promo")
    s1 = save_project_script(mem, proj["id"], "Scene 1 narration here.")
    s2 = save_project_script(mem, proj["id"], "Scene 1 updated narration.")
    assert s1["version"] == 1 and s2["version"] == 2
    assert get_latest_project_script(mem, proj["id"])["version"] == 2

    m = attach_project_media(
        mem, proj["id"], file_path="/tmp/clip.mp4", media_type="video",
        duration_sec=8.5, width=1920, height=1080, license_label="client-supplied",
    )
    assert m["license_label"] == "client-supplied"
    assert len(list_project_media(mem, proj["id"])) == 1

    # Pending approval MUST block final delivery
    req = request_approval(
        mem, category="external_communication", action_type="deliver_client_video",
        summary="Deliver final", requested_by="test",
    )
    with pytest.raises(ApprovalRequiredError):
        record_delivery(mem, proj["id"], approval_id=req.id, file_path="/tmp/final.mp4")

    # Approve gate -> delivery succeeds and updates project status -> delivered
    resolve_approval(mem, req.id, decision="approved", decided_by="owner")
    rec = record_delivery(
        mem, proj["id"], approval_id=req.id, file_path="/tmp/final.mp4",
        file_size_bytes=12_000_000, delivery_method="telegram", delivery_ref="999",
    )
    assert rec["approval_id"] == req.id
    assert get_project(mem, proj["id"])["status"] == "delivered"
    assert len(list_delivery_history(mem, project_id=proj["id"])) == 1


def test_smart_crop_geometry() -> None:
    cw, ch, cx, cy = compute_smart_crop(1920, 1080, 1080, 1920, saliency_cx=0.75, saliency_cy=0.5)
    assert ch == 1080 and 600 <= cw <= 610 and cx > 600 and cy == 0
    cw2, ch2, cx2, cy2 = compute_smart_crop(1080, 1920, 1920, 1080, saliency_cx=0.5, saliency_cy=0.8)
    assert cw2 == 1080 and 600 <= ch2 <= 610 and cy2 > 800


def test_shot_quality_filtering_cv2(tmp_path: Path) -> None:
    pytest.importorskip("cv2")
    PIL = pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    black_path = tmp_path / "black.png"
    Image.new("RGB", (400, 400), (2, 2, 2)).save(black_path)
    black_shot = analyze_shot_quality(
        IngestedMedia(path=black_path, media_type="photo", width=400, height=400),
        0.0, 4.0, tmp_path / "kf",
    )
    assert not black_shot.usable
    assert "underexposed" in black_shot.reject_reason or "black" in black_shot.reject_reason

    sharp_path = tmp_path / "sharp.png"
    im = Image.new("RGB", (600, 600), (130, 110, 90))
    dr = ImageDraw.Draw(im)
    for x in range(0, 600, 20):
        dr.line([(x, 0), (x, 600)], fill=(230, 210, 190), width=3)
    for y in range(0, 600, 20):
        dr.line([(0, y), (600, y)], fill=(40, 30, 20), width=3)
    im.save(sharp_path)
    sharp_shot = analyze_shot_quality(
        IngestedMedia(path=sharp_path, media_type="photo", width=600, height=600),
        0.0, 4.0, tmp_path / "kf",
    )
    assert sharp_shot.usable and sharp_shot.sharpness > 35.0


def test_shot_matching_unique_and_429_fallback(tmp_path: Path) -> None:
    kf = tmp_path / "kf.jpg"
    kf.write_bytes(b"dummy")
    shots = [
        CandidateShot("s1", Path("espresso_pull.mp4"), "video", 0, 4, 4, 1920, 1080, kf, 100, 120, 0.0, 0.05, 0.05, 90, True, source_notes="espresso extraction portafilter"),
        CandidateShot("s2", Path("roasting_beans.mp4"), "video", 0, 4, 4, 1920, 1080, kf, 100, 120, 0.0, 0.05, 0.05, 90, True, source_notes="roasted coffee beans cooling drum"),
    ]
    scenes = [
        Scene(index=1, narration="We roast coffee beans in small drums.", visual_prompt="roasted beans", keywords=["roast", "beans", "drum"]),
        Scene(index=2, narration="Pull a rich espresso shot every morning.", visual_prompt="espresso", keywords=["espresso", "extraction"]),
    ]
    with patch("aico.video.footage.describe_shot_gemini", return_value=None):
        matched = match_shots_to_scenes(scenes, shots, gemini_api_key="fake-429-key")
    assert matched[1].shot_id == "s2"
    assert matched[2].shot_id == "s1"
    assert len({m.shot_id for m in matched.values()}) == 2


def test_brand_cta_card_and_preview_watermark(tmp_path: Path) -> None:
    pytest.importorskip("PIL")
    from PIL import Image

    brand = BrandProfile(brand_name="RoastCraft", tagline="Small-Batch Coffee", cta_text="Order Now")
    for w, h in [(1080, 1920), (1080, 1080), (1920, 1080)]:
        out_png = tmp_path / f"cta_{w}x{h}.png"
        render_brand_cta_card(brand, "Freshly Roasted", "Delivered to your door.", out_png, width=w, height=h)
        with Image.open(out_png) as im:
            assert im.size == (w, h)

    if shutil.which("ffmpeg"):
        src_mp4 = _make_test_mp4(tmp_path / "src.mp4", dur=1.5)
        prev_mp4 = generate_preview_video(src_mp4, tmp_path / "preview.mp4")
        assert prev_mp4.is_file() and prev_mp4.stat().st_size > 5000


def test_qc_client_footage_share_and_repeat_gates(tmp_path: Path) -> None:
    pytest.importorskip("numpy")
    good_scenes = [
        Scene(
            index=i, narration=f"Fresh specialty coffee step {i} crafted daily.", visual_prompt="coffee",
            duration=4.0,
            visual_audit={
                "source": "client_footage_video", "shot_id": f"shot_{i}", "source_file": f"clip_{i}.mp4",
                "start_sec": 0.0, "end_sec": 4.0, "license": "client-supplied", "ownership": "client-supplied",
                "commercial_safe": True, "relevance_score": 92,
            },
        )
        for i in range(1, 5)
    ] + [
        Scene(
            index=5, narration="Order RoastCraft Coffee fresh today.", visual_prompt="cta",
            duration=4.0,
            visual_audit={
                "source": "brand_graphics", "license": "client-brand-asset", "ownership": "client-brand-asset",
                "commercial_safe": True, "relevance_score": 95,
                "brand_meta": {"rendered_headline": "ORDER FRESH TODAY", "illustration_type": "cta_card"},
            },
        )
    ]
    _, passed, issues, metrics = _run_creative_qc(video_path=tmp_path / "dummy.mp4", scenes=good_scenes, title="RoastCraft Coffee")
    assert passed, f"Expected pass, got issues={issues}"
    assert metrics["footage_share_time"] == 0.8

    # Too much graphics (50% footage < 70% mandatory) -> MUST FAIL
    bad_share_scenes = good_scenes[:2] + [
        Scene(
            index=3, narration="RoastCraft quality guarantee for you.", visual_prompt="card",
            duration=4.0,
            visual_audit={"source": "brand_graphics", "license": "client-brand-asset", "ownership": "client-brand-asset", "commercial_safe": True, "relevance_score": 92, "brand_meta": {"rendered_headline": "SMALL BATCH CRAFT", "illustration_type": "badge"}},
        ),
        Scene(
            index=4, narration="Order RoastCraft Coffee fresh today.", visual_prompt="cta",
            duration=4.0,
            visual_audit={"source": "brand_graphics", "license": "client-brand-asset", "ownership": "client-brand-asset", "commercial_safe": True, "relevance_score": 95, "brand_meta": {"rendered_headline": "ORDER FRESH TODAY", "illustration_type": "cta_card"}},
        ),
    ]
    _, passed_bad_share, issues_bad_share, _ = _run_creative_qc(video_path=tmp_path / "dummy.mp4", scenes=bad_share_scenes, title="RoastCraft Coffee")
    assert not passed_bad_share
    assert any("real footage share too low" in i for i in issues_bad_share)

    # Duplicate shot_id -> MUST FAIL
    dup_scenes = [good_scenes[0]] + [
        Scene(
            index=2, narration="Another line about coffee beans.", visual_prompt="coffee",
            duration=4.0,
            visual_audit={**good_scenes[0].visual_audit},
        )
    ] + good_scenes[2:]
    _, passed_dup, issues_dup, _ = _run_creative_qc(video_path=tmp_path / "dummy.mp4", scenes=dup_scenes, title="RoastCraft Coffee")
    assert not passed_dup
    assert any("duplicate_footage_shot_id" in i for i in issues_dup)


def test_telegram_client_workflow_handlers_mocked(tmp_path: Path) -> None:
    company = _make_company(tmp_path)
    bot = TelegramBot(company)
    bot.send = MagicMock()
    bot.send_video = MagicMock(return_value={"ok": True, "result": {"message_id": 777}})

    owner_id = 5430983955

    # 1. Create client & project
    r_new = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": "/client_new RoastCraft | Coffee | ad_promo"}})
    assert "Created Project #1" in (r_new or "")

    # 2. Upload script via command
    r_scr = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": "/project_script 1 Freshly roasted coffee beans brewed to perfection."}})
    assert "Saved Script v1" in (r_scr or "")

    # 3. Upload footage > 20 MB -> rejected with clear getFile limit message
    r_big = bot.handle_update({
        "message": {
            "chat": {"id": owner_id}, "from": {"id": owner_id},
            "caption": "/upload_footage 1 espresso clip",
            "video": {"file_id": "BIG1", "file_size": 25 * 1024 * 1024, "file_name": "huge.mp4"},
        }
    })
    assert "20 MB" in (r_big or "") and "getFile" in (r_big or "")

    # 4. Upload footage <= 20 MB -> downloaded and attached
    def _fake_dl(file_id: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"fake-jpeg-bytes")
        return dest

    bot.download_file = MagicMock(side_effect=_fake_dl)
    r_ok = bot.handle_update({
        "message": {
            "chat": {"id": owner_id}, "from": {"id": owner_id},
            "caption": "/upload_footage 1 espresso product shot",
            "photo": [{"file_id": "PH1", "file_size": 120_000, "width": 640, "height": 480}],
        }
    })
    assert "Attached photo Media #1" in (r_ok or "")
    assert "client-supplied" in (r_ok or "")

    # 5. Request video
    with patch("aico.telegram_bot.dispatch_github_render", return_value=(False, "local")):
        r_req = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": "/request_video 1 9:16 35"}})
    assert "Queued production Job" in (r_req or "")
    assert get_project(company.memory, 1)["status"] == "production"

    # 6. Send preview (watermarked, owner chat only, creates approval gate #1)
    src_mp4 = tmp_path / "demo_final.mp4"
    src_mp4.write_bytes(b"fake-mp4-data" * 100)

    def _fake_preview(src: Path, dst: Path, **kw) -> Path:
        dst.write_bytes(b"watermarked-preview-bytes" * 50)
        return dst

    with patch("aico.video.footage.generate_preview_video", side_effect=_fake_preview):
        r_prev = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": f"/send_preview 1 {src_mp4}"}})
    assert "Sent watermarked PREVIEW" in (r_prev or "")
    assert "Approval Gate #1" in (r_prev or "")
    assert bot.send_video.call_count == 1
    assert get_project(company.memory, 1)["status"] == "awaiting_approval"

    # 7. Request revision with notes
    r_rev = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": "/request_revision 1 Make opening faster"}})
    assert "Revision Round #1" in (r_rev or "")
    assert get_project(company.memory, 1)["status"] == "revisions"

    # 8. Approve final -> delivers and records in delivery history
    r_app = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": f"/approve_final 1 1 {src_mp4}"}})
    assert "Final Delivery #1 completed" in (r_app or "")
    assert get_project(company.memory, 1)["status"] == "delivered"

    # 9. List delivery history
    r_hist = bot.handle_update({"message": {"chat": {"id": owner_id}, "from": {"id": owner_id}, "text": "/delivery_history 1"}})
    assert "Project #1" in (r_hist or "") and "Approval #1" in (r_hist or "")


def test_deliver_video_over_50mb_fallback_to_link(tmp_path: Path) -> None:
    company = _make_company(tmp_path)
    bot = TelegramBot(company)
    bot.send = MagicMock()
    bot.send_video = MagicMock()

    big_mp4 = tmp_path / "oversized.mp4"
    big_mp4.write_bytes(b"0")
    fake_stat = MagicMock(st_size=62 * 1024 * 1024, st_mode=0o100644)

    with patch.object(Path, "stat", return_value=fake_stat), \
         patch("aico.video.footage.compress_video_for_telegram", side_effect=RuntimeError("still too big")):
        res = bot.deliver_video_with_fallback(
            5430983955,
            big_mp4,
            caption="Big export",
            artifact_url="https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/12345",
        )
    assert res["method"] == "alternative_link"
    assert "actions/runs/12345" in res["link"]
    bot.send_video.assert_not_called()
    bot.send.assert_called_once()
