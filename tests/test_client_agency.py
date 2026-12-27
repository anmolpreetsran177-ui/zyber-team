"""Tests for Phase 4: Client onboarding, 9-stage project tracking, revisions, delivery packaging, real-data reporting, dashboard JSON export, and Telegram agency commands."""

from __future__ import annotations

import json
from pathlib import Path

from aico.agency.clients import (
    PROJECT_STATUSES,
    ClientBrief,
    add_revision_request,
    advance_project_status,
    create_project,
    export_dashboard_json,
    generate_client_performance_report,
    onboard_client,
    package_delivery,
    record_performance_metric,
    resolve_revision,
)
from aico.approvals import request_approval
from aico.config import Settings
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.telegram_bot import TelegramBot


def test_full_client_project_revision_delivery_and_reporting(tmp_path: Path):
    mem = MemoryStore(tmp_path / "client.db")
    client = onboard_client(
        mem,
        ClientBrief(
            name="Apex Coffee Roasters (DEMO)",
            industry="Specialty Coffee",
            target_audience="Remote workers 25-40",
            platforms=["youtube_shorts", "instagram_reels"],
            package="ad_promo",
            contact_handle="private@example.com",
            is_demo=True,
        ),
    )
    assert client["id"] == 1

    proj = create_project(mem, client_id=client["id"], title="Cold Brew Promo Short", service_type="ad_promo", aspect_ratio="9:16")
    assert proj["status"] == "brief"

    # Advance through lifecycle
    for stage in ("research", "strategy", "scripts", "production", "qa", "awaiting_approval"):
        proj = advance_project_status(mem, proj["id"], stage, note=f"Completed {stage}")
        assert proj["status"] == stage

    # Revision loop
    rev = add_revision_request(mem, proj["id"], "Make opening hook 1 second faster")
    assert rev["round_num"] == 1
    proj_after_rev = advance_project_status(mem, proj["id"], "qa", qc_technical_score=98, qc_creative_score=88)
    assert proj_after_rev["revision_count"] == 1
    resolved = resolve_revision(mem, rev["id"], "Trimmed intro by 1.0s and re-rendered")
    assert resolved["status"] == "resolved"

    # Delivery packaging
    dummy_mp4 = tmp_path / "promo.mp4"
    dummy_mp4.write_bytes(b"fake-mp4-bytes")
    dummy_ass = tmp_path / "captions.ass"
    dummy_ass.write_text("Dialogue: 0,0:00:00.00,0:00:01.00,Caption,,0,0,0,,HELLO\n", encoding="utf-8")
    dummy_credits = tmp_path / "credits.json"
    dummy_credits.write_text('{"scenes": []}', encoding="utf-8")
    dummy_qc = tmp_path / "qc.json"
    dummy_qc.write_text('{"passed": true}', encoding="utf-8")

    manifest_path = package_delivery(
        proj_after_rev,
        mp4_path=dummy_mp4,
        output_dir=tmp_path / "delivery_bundle",
        captions_path=dummy_ass,
        credits_json_path=dummy_credits,
        qc_json_path=dummy_qc,
    )
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["published"] is False
    assert manifest["approval_required_before_publish"] is True
    assert "publishing_schedule.json" in manifest["files"]
    assert "credits.json" in manifest["files"]

    # Performance report with NO data must never fabricate numbers
    empty_rep = generate_client_performance_report(mem, proj["id"])
    assert empty_rep["status"] == "no_data"

    # Record real metrics and verify exact arithmetic
    record_performance_metric(mem, proj["id"], platform="youtube_shorts", views=1500, impressions=20000, clicks=1000, avg_watch_sec=28.5, retention_pct=62.0, conversions=14)
    rep = generate_client_performance_report(mem, proj["id"])
    assert rep["status"] == "ok"
    assert rep["totals"]["views"] == 1500
    assert rep["totals"]["ctr_pct"] == 5.0
    assert rep["totals"]["conversions"] == 14

    # Dashboard JSON export must NEVER leak contact_handle
    dash_path = export_dashboard_json(mem, tmp_path / "dashboard.json")
    dash_text = dash_path.read_text(encoding="utf-8")
    assert "private@example.com" not in dash_text
    dash = json.loads(dash_text)
    assert dash["pipeline_statuses"] == list(PROJECT_STATUSES)
    assert len(dash["projects"]) == 1
    mem.close()


def test_telegram_agency_and_approval_commands(tmp_path: Path):
    settings = Settings(
        llm_provider="mock",
        llm_model="mock",
        llm_base_url="",
        llm_api_key="",
        live_search=False,
        db_path=tmp_path / "tg_agency.db",
        log_level="WARNING",
        telegram_token="123:test",
        telegram_allowed_user_ids=(42,),
        telegram_webhook_secret="",
        http_timeout=5.0,
        max_goal_chars=1000,
        max_retries=1,
        tts_enabled=False,
        content_dir=tmp_path / "content",
    )
    company = Company(settings)
    bot = TelegramBot(company)

    r1 = bot.dispatch("/client_new Demo Brand | SaaS | ad_promo | youtube_shorts,tiktok")
    assert "Onboarded Client #1" in r1
    assert "Project #1" in r1

    r2 = bot.dispatch("/projects")
    assert "#1 [brief]" in r2

    r3 = bot.dispatch("/project_status 1 production Starting render")
    assert "-> production" in r3

    gate = request_approval(company.memory, category="publishing", action_type="upload_short", summary="Upload Demo Short", requested_by="publisher")
    r4 = bot.dispatch("/approvals")
    assert f"#{gate.id}" in r4

    r5 = bot.dispatch(f"/approve {gate.id} Looks great")
    assert "APPROVED" in r5
    company.memory.close()
