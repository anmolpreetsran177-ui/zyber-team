"""CLI: python -m aico <command>."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from aico.config import load_settings
from aico.demo import run_demo
from aico.logutil import setup_logging
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.scheduler import add_schedule, ensure_default_schedule, tick
from aico.security import ValidationError, validate_goal
from aico.telegram_bot import TelegramBot, poll_once, poll_window, run_polling
from aico.video.jobs import (
    enqueue_video_job,
    list_video_jobs,
    load_video_settings,
    update_video_job,
    update_video_setting,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aico", description="Zyber Team control CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="Run the Manager pipeline and print the message log")
    demo.add_argument("goal", nargs="+", help="Goal text")

    goal = sub.add_parser("goal", help="Run one goal")
    goal.add_argument("goal", nargs="+")

    sub.add_parser("status", help="Print memory counts")
    sub.add_parser("tasks", help="List recent tasks")

    mem = sub.add_parser("memory", help="Search shared memory")
    mem.add_argument("query", nargs="*", default=[])

    sub.add_parser("telegram", help="Long-poll Telegram (needs an always-on machine)")
    sub.add_parser("poll-telegram", help="Process pending Telegram updates once")
    window = sub.add_parser("poll-window", help="Long-poll Telegram for a number of seconds (used by GitHub Actions)")
    window.add_argument("--seconds", type=float, default=300.0)
    sub.add_parser("schedule-tick", help="Run due scheduled goals")

    handle = sub.add_parser("handle-update", help="Handle one Telegram update JSON from stdin or --json")
    handle.add_argument("--json", dest="update_json", default="")

    sched = sub.add_parser("schedule-add", help="Add a recurring goal")
    sched.add_argument("name")
    sched.add_argument("interval_seconds", type=int)
    sched.add_argument("goal", nargs="+")

    vmake = sub.add_parser("video-make", help="Pipeline A: Script-to-Video 1080x1920 MP4")
    vmake.add_argument("topic", nargs="+", help="Topic or full script")
    vmake.add_argument("--duration", type=int, default=0)
    vmake.add_argument("--voice", default="")
    vmake.add_argument("--caption-style", default="")
    vmake.add_argument("--visual-source", default="")
    vmake.add_argument("--aspect-ratio", default="", choices=["", "9:16", "16:9", "1:1"])
    vmake.add_argument("--output", default="")
    vmake.add_argument("--job-id", type=int, default=0)
    vmake.add_argument("--send-telegram", action="store_true")
    vmake.add_argument("--chat-id", type=int, default=0)
    vmake.add_argument("--brand-client", type=int, default=0, help="Client id whose stored /brand profile (colors, logo, CTA) is applied")
    vmake.add_argument("--project", type=int, default=0, help="Project id whose client footage/photos are used for product_promo")
    vmake.add_argument("--genre", default="", help="Genre preset: historical_doc, crime_mystery, educational, business_finance, product_promo, podcast_clip")

    vclip = sub.add_parser("video-clip", help="Pipeline B: Long-Video-to-Shorts vertical clipper")
    vclip.add_argument("source", help="Local video path, direct URL, or telegram_file:<file_id>")
    vclip.add_argument("--max-clips", type=int, default=2)
    vclip.add_argument("--clip-len", type=float, default=28.0)
    vclip.add_argument("--output-dir", default="")
    vclip.add_argument("--job-id", type=int, default=0)
    vclip.add_argument("--send-telegram", action="store_true")
    vclip.add_argument("--chat-id", type=int, default=0)
    vclip.add_argument("--genre", default="podcast_clip", help="Genre preset applied to clips (default podcast_clip)")

    sub.add_parser("video-status", help="Show latest video job status")
    sub.add_parser("video-queue", help="List recent video jobs")
    vset = sub.add_parser("video-settings", help="View or update video settings")
    vset.add_argument("key", nargs="?", default="")
    vset.add_argument("value", nargs="?", default="")

    args = parser.parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level)

    try:
        if args.command == "demo":
            print(run_demo(" ".join(args.goal)))
            return 0
        if args.command == "goal":
            company = Company(settings)
            report = company.run_goal(validate_goal(" ".join(args.goal), settings.max_goal_chars))
            print(report.summary)
            return 0
        if args.command == "status":
            memory = MemoryStore(settings.db_path)
            print(json.dumps(memory.counts(), indent=2))
            return 0
        if args.command == "tasks":
            memory = MemoryStore(settings.db_path)
            for task in memory.list_tasks():
                print(f"#{task.id} [{task.status}] {task.assignee} {task.title}")
            return 0
        if args.command == "memory":
            memory = MemoryStore(settings.db_path)
            query = " ".join(args.query).strip()
            if not query:
                for key, value, _ts in memory.kv_list():
                    print(f"{key}: {value[:200]}")
            else:
                for hit in memory.search(query):
                    print(f"{hit['kind']} {hit['ref_id']}: {hit['body'][:240]}")
            return 0
        if args.command == "telegram":
            run_polling(Company(settings))
            return 0
        if args.command == "poll-window":
            handled = poll_window(args.seconds, Company(settings))
            print(f"handled: {handled}")
            return 0
        if args.command == "poll-telegram":
            poll_once(Company(settings))
            return 0
        if args.command == "schedule-tick":
            company = Company(settings)
            ensure_default_schedule(company.memory)
            ran = tick(company)
            print("ran: " + (", ".join(ran) if ran else "none"))
            return 0
        if args.command == "schedule-add":
            memory = MemoryStore(settings.db_path)
            add_schedule(memory, args.name, " ".join(args.goal), args.interval_seconds)
            print(f"scheduled {args.name}")
            return 0
        if args.command == "handle-update":
            raw = args.update_json or sys.stdin.read()
            update = json.loads(raw)
            company = Company(settings)
            bot = TelegramBot(company)
            bot.handle_update(update)
            return 0
        if args.command == "video-status":
            memory = MemoryStore(settings.db_path)
            jobs = list_video_jobs(memory, limit=1)
            print(json.dumps(jobs[-1] if jobs else {}, indent=2))
            return 0
        if args.command == "video-queue":
            memory = MemoryStore(settings.db_path)
            print(json.dumps(list_video_jobs(memory, limit=10), indent=2))
            return 0
        if args.command == "video-settings":
            memory = MemoryStore(settings.db_path)
            if args.key and args.value:
                ok, msg, cfg = update_video_setting(memory, args.key, args.value)
                print(msg)
                return 0 if ok else 2
            print(json.dumps(load_video_settings(memory).to_dict(), indent=2))
            return 0
        if args.command == "video-make":
            from aico.video.render import render_script_to_video

            company = Company(settings)
            cfg = load_video_settings(company.memory)
            env_duration = os.environ.get("DURATION", "").strip()
            if not args.duration and env_duration.isdigit():
                args.duration = int(env_duration)
            if args.voice:
                cfg.voice = args.voice
            if getattr(args, "aspect_ratio", ""):
                from aico.video.models import ASPECT_PRESETS
                cfg.aspect_ratio = args.aspect_ratio
                cfg.width, cfg.height = ASPECT_PRESETS[args.aspect_ratio]
            genre_arg = getattr(args, "genre", "") or os.environ.get("GENRE", "")
            if not genre_arg and os.environ.get("KIND", "") not in ("", "makevideo", "clipvideo"):
                genre_arg = os.environ.get("KIND", "")
            if genre_arg:
                from aico.video.genres import apply_genre_preset, resolve_genre

                if resolve_genre(genre_arg) is None:
                    print(f"Unknown genre '{genre_arg}'")
                    return 2
                cfg, _preset = apply_genre_preset(
                    cfg,
                    genre_arg,
                    keep_caption_style=bool(args.caption_style),
                    keep_visual_source=bool(args.visual_source),
                    keep_duration=bool(args.duration),
                )
            if args.duration:
                cfg.duration = max(15, min(90, args.duration))
            if args.caption_style:
                cfg.caption_style = args.caption_style
            if args.visual_source:
                cfg.visual_source = args.visual_source
            topic = " ".join(args.topic).strip()
            brand_client = getattr(args, "brand_client", 0) or int(os.environ.get("BRAND_CLIENT", "0") or 0)
            if brand_client:
                from aico.agency.clients import get_brand_profile

                stored = get_brand_profile(company.memory, brand_client)
                if stored:
                    cfg.stored_brand = stored
                    print(f"Using stored brand profile for client {brand_client}")
                else:
                    print(f"No stored brand profile for client {brand_client}")
            # Client footage/photos: --project, project:<id> in the payload (Telegram /request_video), or projects of --brand-client
            import re as _re
            project_id = getattr(args, "project", 0) or 0
            pm = _re.match(r"\s*project:(\d+)\|(?:aspect:[^|]*\|)?(.*)$", topic, flags=_re.S)
            if pm:
                project_id = project_id or int(pm.group(1))
                topic = pm.group(2).strip()
            try:
                from aico.agency.clients import get_project, list_project_media, list_projects
                media: list = []
                if project_id:
                    media = list_project_media(company.memory, project_id)
                    proj = get_project(company.memory, project_id)
                    if proj and not brand_client:
                        from aico.agency.clients import get_brand_profile
                        stored = get_brand_profile(company.memory, int(proj["client_id"]))
                        if stored:
                            stored = dict(stored)
                            stored.setdefault("client_id", int(proj["client_id"]))
                            cfg.stored_brand = stored
                elif brand_client:
                    for pr in list_projects(company.memory):
                        if int(pr.get("client_id") or 0) == int(brand_client):
                            media.extend(list_project_media(company.memory, int(pr["id"])))
                if media:
                    cfg.client_media = media
                    print(f"Using {len(media)} client media file(s) for product_promo")
            except Exception as exc:
                print(f"Client media lookup skipped: {exc}")
            job_id = args.job_id
            if not job_id:
                job = enqueue_video_job(company.memory, kind="makevideo", payload=topic, duration=cfg.duration, chat_id=args.chat_id or None)
                job_id = job["id"]
            out_mp4 = Path(args.output) if args.output else settings.content_dir / "videos" / f"job-{job_id}.mp4"
            update_video_job(company.memory, job_id, status="rendering")
            res = render_script_to_video(topic, out_mp4, llm=company.llm, settings=cfg)
            update_video_job(
                company.memory,
                job_id,
                status="done" if res.ok else "failed",
                output_path=str(res.output_path or ""),
                qc_summary=res.qc.summary_line(),
                error=res.error,
            )
            print(json.dumps({
                "ok": res.ok,
                "job_id": job_id,
                "title": res.script_title,
                "output_path": str(res.output_path or ""),
                "attempts": res.attempts,
                "scenes": res.scenes,
                "qc": res.qc.summary_line(),
                "metrics": res.qc.metrics,
                "credits": res.credits,
                "error": res.error,
            }, indent=2))
            if args.send_telegram and settings.telegram_configured:
                bot = TelegramBot(company)
                target_chat = args.chat_id or settings.telegram_allowed_user_ids[0]
                if res.ok and res.output_path:
                    bot.send_video(
                        target_chat,
                        res.output_path,
                        caption=f"Zyber Studio — {res.script_title}\n{res.qc.summary_line()}\nNot published to YouTube (awaiting your approval).",
                    )
                else:
                    bot.send(target_chat, f"Video Job #{job_id} failed QC: {res.error}")
            return 0 if res.ok else 1
        if args.command == "video-clip":
            from aico.video.clipper import render_long_to_shorts

            company = Company(settings)
            cfg = load_video_settings(company.memory)
            from aico.video.genres import apply_genre_preset
            cfg, _clip_preset = apply_genre_preset(cfg, getattr(args, "genre", "podcast_clip") or "podcast_clip", keep_duration=True)
            src = args.source.strip()
            job_id = args.job_id
            if not job_id:
                job = enqueue_video_job(company.memory, kind="clipvideo", payload=src, duration=cfg.duration, chat_id=args.chat_id or None)
                job_id = job["id"]
            out_dir = Path(args.output_dir) if args.output_dir else settings.content_dir / "clips" / f"job-{job_id}"
            update_video_job(company.memory, job_id, status="rendering")

            if src.startswith("telegram_file:") and settings.telegram_configured:
                bot = TelegramBot(company)
                file_id = src.split(":", 1)[1]
                src = str(bot.download_file(file_id, out_dir / "uploaded_source.mp4"))

            results = render_long_to_shorts(
                src,
                out_dir,
                llm=company.llm,
                settings=cfg,
                max_clips=args.max_clips,
                clip_len=args.clip_len,
            )
            passed = [r for r in results if r.ok and r.output_path]
            update_video_job(
                company.memory,
                job_id,
                status="done" if passed else "failed",
                output_path=", ".join(str(r.output_path) for r in passed),
                qc_summary=" | ".join(r.qc.summary_line() for r in results),
            )
            print(json.dumps([
                {
                    "ok": r.ok,
                    "title": r.script_title,
                    "output_path": str(r.output_path or ""),
                    "qc": r.qc.summary_line(),
                    "metrics": r.qc.metrics,
                }
                for r in results
            ], indent=2))
            if args.send_telegram and settings.telegram_configured:
                bot = TelegramBot(company)
                target_chat = args.chat_id or settings.telegram_allowed_user_ids[0]
                for r in passed:
                    assert r.output_path is not None
                    bot.send_video(
                        target_chat,
                        r.output_path,
                        caption=f"Clip: {r.script_title}\n{r.qc.summary_line()}",
                    )
                if not passed:
                    bot.send(target_chat, f"Clip Job #{job_id} produced no QC-passing clips.")
            return 0 if passed else 1
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
