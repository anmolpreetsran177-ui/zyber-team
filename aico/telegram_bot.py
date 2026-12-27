"""Telegram control bot using the Bot API directly (no paid service)."""

from __future__ import annotations

import os
import time
import re
from pathlib import Path
from typing import Any

import httpx

from aico.logutil import get_logger
from aico.orchestrator import Company
from aico.scheduler import tick
from aico.security import ValidationError, validate_goal, validate_memory_query
from aico.video.jobs import (
    dispatch_github_render,
    enqueue_video_job,
    list_video_jobs,
    load_video_settings,
    parse_makevideo_args,
    sync_github_render_status,
    update_video_job,
    update_video_setting,
)

log = get_logger("aico.telegram")

HELP_TEXT = """Zyber Team control bot

/goal <text> — give the Manager a goal
(or just type your goal as a normal message)
/makevideo <topic or script> [45s] — create a 1080x1920 voiced Short MP4
/clipvideo <url> — turn a long video URL into vertical Shorts (or upload a video <=20MB with caption /clipvideo)
/video_status — latest video job status and QC report
/video_queue — recent video production jobs
/video_settings [key value] — view or change voice, duration, caption_style, visual_source
/client_new <name> | <industry> | [package] | [platforms] — onboard client & create project
/projects — list agency projects
/project_script <project_id> <script> — upload/save a script for a project
/upload_footage <project_id> [notes] — attach a video/photo (<=20MB) to a project
/project_media <project_id> — list footage attached to a project
/request_video <project_id> [9:16|1:1|16:9] [40s] — request a product video render
/send_preview <project_id> [mp4_path] — send watermarked low-res PREVIEW to owner chat
/request_revision <project_id> <notes> — log revision notes and move project to revisions
/approve_final <project_id> <approval_id> [mp4_path] — approve gate & deliver final video
/delivery_history [project_id] — list approved deliveries
/tasks — list recent tasks
/status — company status
/memory [query] — show or search shared memory
/schedule — run due scheduled goals now
/expense <amount> <category> [note] — record an expense
/income <amount> <category> [note] — record income
/finance [YYYY-MM] — monthly ledger summary
/help — this message

Working bots: manager, research, business, content, marketing, sales, automation, finance, quality.
Sales drafts are never sent automatically. Videos are never published to YouTube without your approval.
Only allowlisted Telegram user IDs can use this bot.
"""


TELEGRAM_LIMIT = 4000
TELEGRAM_BOT_DOWNLOAD_LIMIT_BYTES = 20 * 1024 * 1024


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Split a long reply into Telegram-sized parts, preferably at line breaks."""
    text = text or ""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    total = len(parts)
    return [f"({i}/{total})\n{part}" for i, part in enumerate(parts, start=1)]


class TelegramBot:
    def __init__(self, company: Company) -> None:
        self.company = company
        self.token = company.settings.telegram_token
        self.allowed = set(company.settings.telegram_allowed_user_ids)
        if not self.token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not set.")
        if not self.allowed:
            raise RuntimeError("TELEGRAM_ALLOWED_USER_IDS is empty. Refusing to start an open bot.")
        self.api = f"https://api.telegram.org/bot{self.token}"
        self._current_chat_id: int | None = None

    def poll_forever(self) -> None:
        offset = int(self.company.memory.kv_get("telegram:offset") or "0")
        log.info("telegram polling started")
        while True:
            offset = self.poll_once(offset, timeout=25)
            try:
                tick(self.company)
            except Exception as exc:  # noqa: BLE001
                log.warning("scheduler tick failed: %s", exc)

    def poll_once(self, offset: int = 0, timeout: int = 0) -> int:
        updates = self._get_updates(offset, timeout=timeout)
        for update in updates:
            self.handle_update(update)
            offset = max(offset, int(update.get("update_id", 0)) + 1)
        self.company.memory.kv_set("telegram:offset", str(offset))
        if updates:
            try:
                self._get_updates(offset, timeout=0)
            except Exception as exc:  # noqa: BLE001
                log.warning("telegram offset confirm failed: %s", type(exc).__name__)
        return offset

    def handle_update(self, update: dict[str, Any]) -> str | None:
        message = update.get("message") or update.get("edited_message") or {}
        chat = message.get("chat") or {}
        user = message.get("from") or {}
        text = (message.get("text") or message.get("caption") or "").strip()
        doc_obj = message.get("document")
        doc_mime = str((doc_obj or {}).get("mime_type", ""))
        video_obj = message.get("video") or (doc_obj if doc_mime.startswith("video/") else None)
        photo_list = message.get("photo") or []
        photo_obj = (photo_list[-1] if photo_list else None) or (doc_obj if doc_mime.startswith("image/") else None)
        script_doc = doc_obj if (doc_obj and (doc_mime.startswith("text/") or str(doc_obj.get("file_name", "")).lower().endswith(".txt"))) else None
        chat_id = chat.get("id")
        user_id = user.get("id")
        if not chat_id or (not text and not video_obj and not photo_obj and not script_doc):
            return None
        if user_id not in self.allowed:
            self.send(chat_id, "Access denied. This bot only answers its owner.")
            log.warning("rejected telegram user %s", user_id)
            return "denied"
        try:
            self._current_chat_id = chat_id
            low = text.lower()
            if (video_obj or photo_obj) and low.startswith("/upload_footage"):
                m_obj = video_obj or photo_obj
                m_type = "video" if video_obj else "photo"
                reply = self._handle_uploaded_footage(chat_id, m_obj, m_type, text)
            elif script_doc and low.startswith("/project_script"):
                reply = self._handle_uploaded_script_doc(chat_id, script_doc, text)
            elif video_obj and (not text or low.startswith("/clipvideo")):
                reply = self._handle_uploaded_video(chat_id, video_obj)
            else:
                reply = self.dispatch(text)
        except Exception as exc:  # noqa: BLE001
            log.exception("telegram command failed: %s", exc)
            reply = f"Command failed: {exc}"
        for part in split_message(reply or ""):
            self.send(chat_id, part)
        return reply

    def dispatch(self, text: str) -> str:
        chat_id = getattr(self, "_current_chat_id", None)
        raw = text.strip()
        head, _, rest = raw.partition(" ")
        cmd = head.split("@", 1)[0].lower()
        arg = rest.strip()
        if cmd in {"/start", "/help"}:
            return HELP_TEXT
        if cmd == "/status":
            return self._status()
        if cmd == "/tasks":
            return self._tasks()
        if cmd == "/memory":
            return self._memory(arg)
        if cmd == "/schedule":
            ran = tick(self.company)
            if not ran:
                return "No scheduled goals were due."
            return "Ran schedules: " + ", ".join(ran)
        if cmd == "/expense":
            return self._ledger("expense", arg)
        if cmd == "/income":
            return self._ledger("income", arg)
        if cmd == "/finance":
            return self._finance(arg)
        if cmd == "/makevideo":
            return self._makevideo(arg, chat_id=chat_id)
        if cmd == "/clipvideo":
            return self._clipvideo(arg, chat_id=chat_id)
        if cmd == "/video_status":
            return self._video_status()
        if cmd == "/video_queue":
            return self._video_queue()
        if cmd == "/video_settings":
            return self._video_settings(arg)
        if cmd == "/client_new":
            return self._client_new(arg)
        if cmd == "/projects":
            return self._projects()
        if cmd == "/project_status":
            return self._project_status(arg)
        if cmd == "/approvals":
            return self._approvals()
        if cmd == "/approve":
            return self._resolve_approval(arg, "approved")
        if cmd == "/reject":
            return self._resolve_approval(arg, "rejected")
        if cmd == "/project_script":
            return self._project_script(arg)
        if cmd == "/upload_footage":
            return self._upload_footage_help(arg)
        if cmd == "/project_media":
            return self._project_media(arg)
        if cmd == "/request_video":
            return self._request_video(arg, chat_id=chat_id)
        if cmd == "/send_preview":
            return self._send_preview(arg, chat_id=chat_id)
        if cmd == "/request_revision":
            return self._request_revision(arg)
        if cmd == "/approve_final":
            return self._approve_final(arg, chat_id=chat_id)
        if cmd == "/delivery_history":
            return self._delivery_history(arg)
        if cmd == "/platforms":
            return self._platforms()
        if cmd == "/export_platform":
            return self._export_platform(arg)
        if cmd == "/usage":
            return self._usage()
        if cmd == "/genres":
            from aico.video.genres import describe_genres

            return describe_genres()
        if cmd == "/brand":
            return self._brand(arg)
        if cmd == "/calendar":
            return self._calendar(arg)
        if cmd == "/goal":
            try:
                cleaned = validate_goal(arg, self.company.settings.max_goal_chars)
            except ValidationError as exc:
                return f"Invalid goal: {exc}"
            report = self.company.run_goal(cleaned, created_by="telegram")
            summary = report.summary.strip()
            if summary.startswith(f"Final report — Goal #{report.goal_task.id}"):
                return summary
            return f"Goal #{report.goal_task.id} finished.\n\n{summary}"
        if not raw.startswith("/"):
            return self.dispatch("/goal " + raw)
        return "Unknown command. Send /help."

    def _makevideo(self, arg: str, *, chat_id: int | None = None) -> str:
        if not arg.strip():
            return "Usage: /makevideo <topic or script> [45s]\nExample: /makevideo The unsolved mystery of D.B. Cooper 40s"
        cfg = load_video_settings(self.company.memory)
        genre_key = ""
        gm = re.match(r"\s*genre:([A-Za-z_/-]+)\s*(.*)$", arg, re.IGNORECASE | re.DOTALL)
        if gm:
            from aico.video.genres import apply_genre_preset, resolve_genre

            preset = resolve_genre(gm.group(1))
            if preset is None:
                from aico.video.genres import describe_genres

                return f"Unknown genre '{gm.group(1)}'.\n" + describe_genres()
            genre_key = preset.key
            arg = gm.group(2)
            cfg, _ = apply_genre_preset(cfg, genre_key)
        explicit_duration = bool(re.search(r"(?:\s+)\d{2}s?$", arg.strip(), re.IGNORECASE))
        topic, dur = parse_makevideo_args(arg, default_duration=cfg.duration)
        if not topic.strip():
            return "Usage: /makevideo [genre:<preset>] <topic or script> [45s]"
        cfg.duration = dur
        job = enqueue_video_job(self.company.memory, kind="makevideo", payload=topic, duration=dur, chat_id=chat_id)
        if genre_key:
            job["genre"] = genre_key
            job["explicit_duration"] = explicit_duration

        dispatched, info = dispatch_github_render(job, cfg)
        if dispatched:
            update_video_job(self.company.memory, job["id"], status="rendering", workflow_url=info)
            return (
                f"Queued Video Job #{job['id']} (Script-to-Video).\n"
                f"Topic: {topic[:140]}\n"
                f"Settings: {dur}s · voice={cfg.voice} · captions={cfg.caption_style}\n"
                f"Rendering on free GitHub Actions now. The finished 1080x1920 MP4 will be sent here automatically (usually 1-2 min).\n"
                f"Workflow: {info}"
            )

        if os.environ.get("AICO_INLINE_VIDEO", "").strip().lower() in {"1", "true", "yes"}:
            from aico.video.render import render_script_to_video

            out_mp4 = self.company.settings.content_dir / "videos" / f"job-{job['id']}.mp4"
            update_video_job(self.company.memory, job["id"], status="rendering")
            res = render_script_to_video(topic, out_mp4, llm=self.company.llm, settings=cfg)
            if res.ok and res.output_path:
                update_video_job(
                    self.company.memory,
                    job["id"],
                    status="done",
                    output_path=str(res.output_path),
                    qc_summary=res.qc.summary_line(),
                )
                if chat_id:
                    self.send_video(
                        chat_id,
                        res.output_path,
                        caption=f"Video Job #{job['id']}: {res.script_title}\n{res.qc.summary_line()}",
                    )
                return f"Video Job #{job['id']} finished and passed QC.\n{res.qc.summary_line()}\nFile: {res.output_path}"
            update_video_job(self.company.memory, job["id"], status="failed", qc_summary=res.qc.summary_line(), error=res.error)
            return f"Video Job #{job['id']} failed QC: {res.error}"

        return (
            f"Queued Video Job #{job['id']} locally ({dur}s, voice={cfg.voice}).\n"
            f'Run: python -m aico video-make "{topic[:120]}" --duration {dur}'
        )

    def _clipvideo(self, arg: str, *, chat_id: int | None = None) -> str:
        url = arg.strip()
        if not url:
            return (
                "Usage: /clipvideo <direct video URL or legally usable URL>\n"
                "Or upload a video directly to this chat with caption /clipvideo (Telegram bot download limit: 20 MB)."
            )
        cfg = load_video_settings(self.company.memory)
        job = enqueue_video_job(self.company.memory, kind="clipvideo", payload=url, duration=cfg.duration, chat_id=chat_id)
        dispatched, info = dispatch_github_render(job, cfg)
        if dispatched:
            update_video_job(self.company.memory, job["id"], status="rendering", workflow_url=info)
            return (
                f"Queued Video Job #{job['id']} (Long-Video-to-Shorts).\n"
                f"Source: {url[:180]}\n"
                f"Rendering on free GitHub Actions now. Clips will arrive here once QC passes.\n"
                f"Workflow: {info}"
            )
        return (
            f"Queued Video Job #{job['id']} (clipvideo) locally.\n"
            f'Run: python -m aico video-clip "{url[:180]}"'
        )

    def _handle_uploaded_video(self, chat_id: int, video_obj: dict[str, Any]) -> str:
        file_size = int(video_obj.get("file_size") or 0)
        if file_size > TELEGRAM_BOT_DOWNLOAD_LIMIT_BYTES:
            mb = file_size / (1024 * 1024)
            return (
                f"That uploaded video is {mb:.1f} MB, which exceeds Telegram's 20 MB bot download limit (getFile).\n"
                "Please send a direct download link with /clipvideo <url> instead (e.g., a public direct MP4 link)."
            )
        file_id = str(video_obj.get("file_id") or "")
        if not file_id:
            return "Could not read uploaded video file_id."
        cfg = load_video_settings(self.company.memory)
        job = enqueue_video_job(self.company.memory, kind="clipvideo", payload=f"telegram_file:{file_id}", duration=cfg.duration, chat_id=chat_id)
        dispatched, info = dispatch_github_render(job, cfg)
        if dispatched:
            update_video_job(self.company.memory, job["id"], status="rendering", workflow_url=info)
            return (
                f"Queued Video Job #{job['id']} from your uploaded Telegram video ({file_size / (1024 * 1024):.1f} MB).\n"
                f"Rendering on free GitHub Actions now. Vertical Shorts will be sent back here.\n"
                f"Workflow: {info}"
            )
        return f"Queued Video Job #{job['id']} for Telegram file_id {file_id}."

    def _video_status(self) -> str:
        sync_github_render_status(self.company.memory)
        jobs = list_video_jobs(self.company.memory, limit=1)
        if not jobs:
            return "No video jobs yet. Start one with /makevideo <topic>."
        j = jobs[-1]
        lines = [
            f"Latest Video Job #{j['id']} [{j['status']}] ({j['kind']})",
            f"Payload: {str(j.get('payload', ''))[:160]}",
            f"Duration target: {j.get('duration', '?')}s",
            f"Updated: {j.get('updated_at', '')}",
        ]
        if j.get("qc_summary"):
            lines.append(f"QC: {j['qc_summary']}")
        if j.get("output_path"):
            lines.append(f"Output: {j['output_path']}")
        if j.get("workflow_url"):
            lines.append(f"Workflow: {j['workflow_url']}")
        if j.get("error"):
            lines.append(f"Error: {j['error']}")
        return "\n".join(lines)

    def _video_queue(self) -> str:
        sync_github_render_status(self.company.memory)
        jobs = list_video_jobs(self.company.memory, limit=10)
        if not jobs:
            return "Video queue is empty. Use /makevideo <topic> to start."
        lines = ["Video queue (latest 10):"]
        for j in reversed(jobs):
            lines.append(
                f"#{j['id']} [{j['status']}] {j['kind']} ({j.get('duration', '?')}s) — {str(j.get('payload', ''))[:70]}"
            )
        return "\n".join(lines)

    def _video_settings(self, arg: str) -> str:
        if not arg.strip():
            cfg = load_video_settings(self.company.memory)
            return (
                "Video Studio settings\n"
                f"voice: {cfg.voice}\n"
                f"duration: {cfg.duration}s\n"
                f"caption_style: {cfg.caption_style}\n"
                f"visual_source: {cfg.visual_source}\n"
                f"music_volume: {cfg.music_volume}\n\n"
                "Change any setting with: /video_settings <key> <value>\n"
                "Voices: en_US-ryan-medium, en_US-lessac-medium, en_GB-alba-medium\n"
                "Caption styles: karaoke, bold, minimal"
            )
        parts = arg.split(None, 1)
        if len(parts) < 2:
            return "Usage: /video_settings <key> <value> (e.g. /video_settings duration 45)"
        ok, msg, _cfg = update_video_setting(self.company.memory, parts[0], parts[1])
        return msg if ok else f"Could not update setting: {msg}"

    def delete_webhook(self) -> bool:
        try:
            with httpx.Client(timeout=20) as client:
                response = client.post(f"{self.api}/deleteWebhook", json={"drop_pending_updates": False})
            ok = response.status_code == 200 and bool(response.json().get("ok"))
        except httpx.HTTPError as exc:
            log.warning("deleteWebhook failed: %s", type(exc).__name__)
            return False
        log.info("deleteWebhook ok=%s", ok)
        return ok

    def poll_window(self, seconds: float, *, poll_timeout: int = 25) -> int:
        offset = int(self.company.memory.kv_get("telegram:offset") or "0")
        deadline = time.monotonic() + max(0.0, seconds)
        handled = 0
        log.info("telegram poll window started for %s seconds (offset %s)", int(seconds), offset)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            timeout = int(max(0, min(poll_timeout, remaining)))
            try:
                before = offset
                updates = self._get_updates(offset, timeout=timeout)
                for update in updates:
                    self.handle_update(update)
                    handled += 1
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                if updates:
                    self.company.memory.kv_set("telegram:offset", str(offset))
                    try:
                        self._get_updates(offset, timeout=0)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("telegram offset confirm failed: %s", type(exc).__name__)
                    log.info("handled %s telegram update(s); offset %s -> %s", len(updates), before, offset)
            except httpx.HTTPError as exc:
                log.warning("telegram poll error: %s", type(exc).__name__)
                time.sleep(5)
            except RuntimeError as exc:
                log.warning("telegram poll error: %s", str(exc).replace(self.token, "***"))
                time.sleep(5)
        log.info("telegram poll window finished; handled %s update(s)", handled)
        return handled

    def send(self, chat_id: int, text: str) -> None:
        payload = {"chat_id": chat_id, "text": text[:4096]}
        with httpx.Client(timeout=30) as client:
            response = client.post(f"{self.api}/sendMessage", json=payload)
            response.raise_for_status()

    def send_video(self, chat_id: int, video_path: Path, *, caption: str = "") -> dict[str, Any]:
        """Upload and send an MP4 (<=50MB) via Telegram sendVideo."""
        if not video_path.is_file():
            raise FileNotFoundError(f"Video file not found: {video_path}")
        size = video_path.stat().st_size
        if size > 50 * 1024 * 1024:
            raise ValueError(f"Video is {size / (1024 * 1024):.1f} MB (Telegram sendVideo limit is 50 MB).")
        with video_path.open("rb") as fh, httpx.Client(timeout=180) as client:
            response = client.post(
                f"{self.api}/sendVideo",
                data={
                    "chat_id": str(chat_id),
                    "caption": caption[:1024],
                    "supports_streaming": "true",
                },
                files={"video": (video_path.name, fh, "video/mp4")},
            )
            response.raise_for_status()
            return response.json()

    def download_file(self, file_id: str, dest_path: Path) -> Path:
        """Download a Telegram-uploaded file via getFile (subject to Telegram's 20 MB bot limit)."""
        with httpx.Client(timeout=60) as client:
            resp = client.get(f"{self.api}/getFile", params={"file_id": file_id})
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"Telegram getFile failed: {data}")
            file_path = data["result"]["file_path"]
            file_size = int(data["result"].get("file_size") or 0)
            if file_size > TELEGRAM_BOT_DOWNLOAD_LIMIT_BYTES:
                raise ValueError("File exceeds Telegram's 20 MB bot download limit.")
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dl_url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
            with client.stream("GET", dl_url) as stream:
                stream.raise_for_status()
                with dest_path.open("wb") as fh:
                    for chunk in stream.iter_bytes(chunk_size=131072):
                        fh.write(chunk)
        return dest_path

    def _get_updates(self, offset: int, timeout: int) -> list[dict[str, Any]]:
        params = {"offset": offset, "timeout": timeout}
        with httpx.Client(timeout=timeout + 10) as client:
            response = client.get(f"{self.api}/getUpdates", params=params)
            if response.status_code == 409:
                log.info("Telegram getUpdates skipped (HTTP 409: webhook or another poller is active)")
                return []
            response.raise_for_status()
            data = response.json()
        if not data.get("ok"):
            if data.get("error_code") == 409:
                log.info("Telegram getUpdates skipped (409: webhook or another poller is active)")
                return []
            raise RuntimeError(f"Telegram getUpdates failed: {data}")
        return list(data.get("result") or [])


    def _client_new(self, arg: str) -> str:
        from aico.agency.clients import ClientBrief, create_project, onboard_client

        parts = [p.strip() for p in arg.split("|")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            return (
                "Usage: /client_new <name> | <industry> | [package] | [platforms]\n"
                "Example: /client_new Apex Coffee | E-Commerce | ad_promo | youtube_shorts,instagram_reels"
            )
        name = parts[0]
        industry = parts[1]
        package = parts[2] if len(parts) >= 3 and parts[2] else "starter_shorts"
        platforms = [p.strip() for p in parts[3].split(",") if p.strip()] if len(parts) >= 4 and parts[3] else ["youtube_shorts"]
        client = onboard_client(
            self.company.memory,
            ClientBrief(name=name, industry=industry, package=package, platforms=platforms),
        )
        proj = create_project(
            self.company.memory,
            client_id=client["id"],
            title=f"{name} — {package} kickoff",
            service_type=package,
        )
        return (
            f"Onboarded Client #{client['id']}: {client['name']} ({client['industry']})\n"
            f"Created Project #{proj['id']} [{proj['status']}] — package={package}, platforms={', '.join(platforms)}"
        )

    def _projects(self) -> str:
        from aico.agency.clients import list_projects

        projs = list_projects(self.company.memory)
        if not projs:
            return "No agency projects yet. Use /client_new <name> | <industry> to start one."
        lines = ["Agency Projects:"]
        for p in projs[:15]:
            qc = ""
            if p["qc_technical_score"] is not None:
                qc = f" | QC tech={p['qc_technical_score']}/creative={p['qc_creative_score']}"
            lines.append(f"#{p['id']} [{p['status']}] {p['title']} ({p['aspect_ratio']}, rev={p['revision_count']}{qc})")
        return "\n".join(lines)

    def _project_status(self, arg: str) -> str:
        from aico.agency.clients import PROJECT_STATUSES, advance_project_status

        parts = arg.split(None, 2)
        if len(parts) < 2:
            return f"Usage: /project_status <id> <status> [note]\nStatuses: {', '.join(PROJECT_STATUSES)}"
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        status = parts[1].strip().lower()
        note = parts[2].strip() if len(parts) >= 3 else ""
        updated = advance_project_status(self.company.memory, pid, status, note=note)
        return f"Project #{updated['id']} ({updated['title']}) -> {updated['status']}"

    def _approvals(self) -> str:
        from aico.approvals import list_approvals

        items = list_approvals(self.company.memory, status="pending", limit=15)
        if not items:
            return "No pending approval gates."
        lines = ["Pending Approval Gates (use /approve <id> or /reject <id>):"]
        for a in items:
            lines.append(f"#{a.id} [{a.category}] {a.action_type} (by {a.requested_by}): {a.summary[:100]}")
        return "\n".join(lines)

    def _resolve_approval(self, arg: str, decision: str) -> str:
        from aico.approvals import resolve_approval

        parts = arg.split(None, 1)
        if not parts:
            return f"Usage: /{'approve' if decision == 'approved' else 'reject'} <id> [note]"
        try:
            aid = int(parts[0])
        except ValueError:
            return "Approval ID must be an integer."
        note = parts[1].strip() if len(parts) > 1 else ""
        req = resolve_approval(self.company.memory, aid, decision=decision, decided_by="owner", note=note)
        return f"Approval #{req.id} ({req.category}: {req.action_type}) marked {req.status.upper()}."

    def deliver_video_with_fallback(
        self,
        chat_id: int,
        video_path: Path,
        *,
        caption: str = "",
        artifact_url: str = "",
        release_url: str = "",
    ) -> dict[str, Any]:
        """Deliver MP4 via Telegram sendVideo (<=50MB), compressing if >50MB or falling back to a free link."""
        if not video_path.is_file():
            raise FileNotFoundError(f"Video file not found: {video_path}")
        size = video_path.stat().st_size
        limit = 50 * 1024 * 1024
        if size <= limit:
            resp = self.send_video(chat_id, video_path, caption=caption)
            msg_id = (resp.get("result") or {}).get("message_id")
            return {"ok": bool(resp.get("ok", True)), "method": "telegram", "message_id": msg_id, "size_bytes": size}

        compressed = video_path.with_name(f"{video_path.stem}_tg50mb.mp4")
        try:
            from aico.video.footage import compress_video_for_telegram

            compress_video_for_telegram(video_path, compressed, target_mb=46.0)
            if compressed.is_file() and compressed.stat().st_size <= limit:
                c_size = compressed.stat().st_size
                resp = self.send_video(
                    chat_id,
                    compressed,
                    caption=(caption + f" (compressed to {c_size / (1024 * 1024):.1f} MB for Telegram)").strip()[:1024],
                )
                msg_id = (resp.get("result") or {}).get("message_id")
                return {
                    "ok": bool(resp.get("ok", True)),
                    "method": "telegram_compressed",
                    "message_id": msg_id,
                    "size_bytes": c_size,
                    "compressed_path": str(compressed),
                }
        except Exception as exc:  # noqa: BLE001
            log.warning("Compression for >50MB Telegram fallback failed: %s", exc)

        repo = os.environ.get("GITHUB_REPOSITORY", "anmolpreetsran177-ui/zyber-team").strip()
        alt_link = artifact_url or release_url or f"https://github.com/{repo}/actions"
        mb = size / (1024 * 1024)
        self.send(
            chat_id,
            f"Video '{video_path.name}' is {mb:.1f} MB, which exceeds Telegram's 50 MB upload limit even after compression.\n"
            f"Download the full-resolution file here instead:\n{alt_link}",
        )
        return {"ok": True, "method": "alternative_link", "link": alt_link, "size_bytes": size}

    def _project_script(self, arg: str) -> str:
        from aico.agency.clients import save_project_script, advance_project_status

        parts = arg.split(None, 1)
        if len(parts) < 2:
            return "Usage: /project_script <project_id> <script text> (or upload a .txt file with caption /project_script <project_id>)"
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        try:
            rec = save_project_script(self.company.memory, pid, parts[1], uploaded_by="telegram_owner")
            advance_project_status(self.company.memory, pid, "scripts", note=f"Saved script v{rec['version']} via Telegram")
        except (KeyError, ValueError) as exc:
            return str(exc)
        return f"Saved Script v{rec['version']} for Project #{pid} ({len(rec['script_text'])} chars). Stage -> scripts."

    def _handle_uploaded_script_doc(self, chat_id: int, doc_obj: dict[str, Any], caption: str) -> str:
        from aico.agency.clients import save_project_script, advance_project_status

        parts = caption.split()
        if len(parts) < 2:
            return "Usage: attach a .txt file with caption /project_script <project_id>"
        try:
            pid = int(parts[1])
        except ValueError:
            return "Project ID must be an integer."
        file_size = int(doc_obj.get("file_size") or 0)
        if file_size > TELEGRAM_BOT_DOWNLOAD_LIMIT_BYTES:
            return f"Script file is {file_size / (1024 * 1024):.1f} MB (exceeds Telegram's 20 MB bot download limit)."
        file_id = str(doc_obj.get("file_id") or "")
        dest = Path("data/clients") / f"project_{pid}" / "scripts" / (str(doc_obj.get("file_name") or "script.txt"))
        self.download_file(file_id, dest)
        text = dest.read_text(encoding="utf-8", errors="replace").strip()
        rec = save_project_script(self.company.memory, pid, text, uploaded_by="telegram_owner")
        advance_project_status(self.company.memory, pid, "scripts", note=f"Uploaded script file v{rec['version']}")
        return f"Uploaded Script v{rec['version']} ({dest.name}, {len(text)} chars) for Project #{pid}. Stage -> scripts."

    def _upload_footage_help(self, arg: str) -> str:
        if arg.strip():
            return self._project_media(arg)
        return (
            "Attach a video or photo and set the caption to:\n"
            "/upload_footage <project_id> [source notes]\n"
            "Note: Telegram bots can download files up to 20 MB via getFile. For larger clips, trim/compress under 20 MB or attach a direct URL."
        )

    def _handle_uploaded_footage(
        self,
        chat_id: int,
        media_obj: dict[str, Any],
        media_type: str,
        caption: str,
    ) -> str:
        from aico.agency.clients import attach_project_media, get_project

        parts = caption.split(None, 2)
        if len(parts) < 2:
            return "Usage: send a video or photo with caption /upload_footage <project_id> [notes]"
        try:
            pid = int(parts[1])
        except ValueError:
            return "Project ID must be an integer."
        if not get_project(self.company.memory, pid):
            return f"Project #{pid} not found."
        notes = parts[2].strip() if len(parts) >= 3 else "Client-supplied footage via Telegram"

        file_size = int(media_obj.get("file_size") or 0)
        if file_size > TELEGRAM_BOT_DOWNLOAD_LIMIT_BYTES:
            mb = file_size / (1024 * 1024)
            return (
                f"Cannot download that {media_type}: it is {mb:.1f} MB, which exceeds Telegram's 20 MB bot getFile limit.\n"
                "Please trim or compress the clip under 20 MB, or share a direct download link for the project."
            )
        file_id = str(media_obj.get("file_id") or "")
        if not file_id:
            return "Could not read Telegram file_id from the uploaded attachment."

        default_ext = ".mp4" if media_type == "video" else ".jpg"
        orig_name = str(media_obj.get("file_name") or f"tg_{media_type}_{file_id[:10]}{default_ext}")
        dest = Path("data/clients") / f"project_{pid}" / "media" / orig_name
        self.download_file(file_id, dest)
        actual_size = dest.stat().st_size if dest.is_file() else file_size

        dur, w, h, fps = 0.0, int(media_obj.get("width") or 0), int(media_obj.get("height") or 0), 30.0
        try:
            from aico.video.footage import probe_media

            probed = probe_media(dest)
            dur, w, h, fps = probed.duration_sec, probed.width, probed.height, probed.fps
        except Exception:
            pass

        rec = attach_project_media(
            self.company.memory,
            pid,
            file_path=str(dest),
            media_type=media_type,
            original_name=orig_name,
            file_size_bytes=actual_size,
            duration_sec=dur,
            width=w,
            height=h,
            fps=fps,
            license_label="client-supplied",
            source_notes=notes,
            uploaded_by="telegram_owner",
        )
        return (
            f"Attached {media_type} Media #{rec['id']} to Project #{pid}: {orig_name} "
            f"({actual_size / (1024 * 1024):.2f} MB, {w}x{h}, {dur:.1f}s)\n"
            f"License: client-supplied | Notes: {notes}"
        )

    def _project_media(self, arg: str) -> str:
        from aico.agency.clients import list_project_media

        try:
            pid = int(arg.strip().split()[0])
        except (IndexError, ValueError):
            return "Usage: /project_media <project_id>"
        items = list_project_media(self.company.memory, pid)
        if not items:
            return f"No footage attached to Project #{pid} yet. Send a video/photo with caption /upload_footage {pid}."
        lines = [f"Project #{pid} Media ({len(items)} asset(s)):"]
        for m in items[:20]:
            lines.append(
                f"#{m['id']} [{m['media_type']}] {m['original_name']} "
                f"({m['width']}x{m['height']}, {m['duration_sec']:.1f}s, {m['license_label']})"
            )
        return "\n".join(lines)

    def _request_video(self, arg: str, *, chat_id: int | None = None) -> str:
        from aico.agency.clients import (
            get_latest_project_script,
            get_project,
            list_project_media,
            advance_project_status,
        )

        parts = arg.split()
        if not parts:
            return "Usage: /request_video <project_id> [9:16|1:1|16:9] [duration_sec]"
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        proj = get_project(self.company.memory, pid)
        if not proj:
            return f"Project #{pid} not found."
        aspect = parts[1] if len(parts) >= 2 and parts[1] in {"9:16", "1:1", "16:9"} else proj["aspect_ratio"]
        dur = 40
        for tok in parts[1:]:
            if tok.rstrip("s").isdigit():
                dur = max(15, min(90, int(tok.rstrip("s"))))
        script_rec = get_latest_project_script(self.company.memory, pid)
        media = list_project_media(self.company.memory, pid)
        payload = f"project:{pid}|aspect:{aspect}|{(script_rec['script_text'][:220] if script_rec else proj['title'])}"
        cfg = load_video_settings(self.company.memory)
        cfg.duration = dur
        cfg.aspect_ratio = aspect
        job = enqueue_video_job(
            self.company.memory,
            kind="makevideo",
            payload=payload,
            duration=dur,
            chat_id=chat_id,
        )
        advance_project_status(
            self.company.memory,
            pid,
            "production",
            note=f"Requested video Job #{job['id']} ({aspect}, {dur}s, media={len(media)})",
        )
        dispatched, info = dispatch_github_render(job, cfg)
        if dispatched:
            update_video_job(self.company.memory, job["id"], status="rendering", workflow_url=info)
            return (
                f"Started production Job #{job['id']} for Project #{pid} ({proj['title']}).\n"
                f"Format: {aspect}, ~{dur}s | Attached footage: {len(media)} | Script: {'v' + str(script_rec['version']) if script_rec else 'auto'}\n"
                f"Workflow: {info}"
            )
        return (
            f"Queued production Job #{job['id']} for Project #{pid} ({aspect}, ~{dur}s, {len(media)} media asset(s)).\n"
            "Stage -> production. Ready to render and send preview via /send_preview."
        )

    def _send_preview(self, arg: str, *, chat_id: int | None = None) -> str:
        from aico.agency.clients import get_project, advance_project_status
        from aico.approvals import request_approval
        from aico.video.footage import generate_preview_video

        parts = arg.split(None, 1)
        if not parts:
            return "Usage: /send_preview <project_id> [video_path]"
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        if chat_id is None or chat_id not in self.allowed:
            return "Preview delivery blocked: previews may only be sent to the allowlisted owner chat."
        proj = get_project(self.company.memory, pid)
        if not proj:
            return f"Project #{pid} not found."
        src_path = Path(parts[1].strip()) if len(parts) >= 2 else Path(proj["delivery_path"] or "")
        if not str(src_path) or not src_path.is_file():
            return f"No rendered video found for Project #{pid}. Pass a valid MP4 path: /send_preview {pid} <path>"

        preview_path = src_path.with_name(f"{src_path.stem}_preview.mp4")
        generate_preview_video(src_path, preview_path, watermark_text=f"PREVIEW — PROJECT #{pid}")
        caption = f"PREVIEW ONLY — Project #{pid}: {proj['title']}. Reply /request_revision {pid} <notes> or approve final."
        delivery = self.deliver_video_with_fallback(chat_id, preview_path, caption=caption)
        req = request_approval(
            self.company.memory,
            category="external_communication",
            action_type="deliver_client_video",
            summary=f"Deliver final video for Project #{pid}: {proj['title']}",
            requested_by="telegram_preview",
            payload={"project_id": pid, "video_path": str(src_path), "preview_path": str(preview_path)},
        )
        advance_project_status(
            self.company.memory,
            pid,
            "awaiting_approval",
            note=f"Sent watermarked preview (approval #{req.id} pending)",
        )
        return (
            f"Sent watermarked PREVIEW for Project #{pid} to owner chat (method={delivery['method']}, "
            f"msg_id={delivery.get('message_id')}).\n"
            f"Created Approval Gate #{req.id} [pending].\n"
            f"Approve & deliver final: /approve_final {pid} {req.id} {src_path}\n"
            f"Or request changes: /request_revision {pid} <notes>"
        )

    def _request_revision(self, arg: str) -> str:
        from aico.agency.clients import add_revision_request

        parts = arg.split(None, 1)
        if len(parts) < 2:
            return "Usage: /request_revision <project_id> <revision notes>"
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        try:
            rev = add_revision_request(self.company.memory, pid, parts[1], requested_by="telegram_owner")
        except (KeyError, ValueError) as exc:
            return str(exc)
        return (
            f"Logged Revision Round #{rev['round_num']} for Project #{pid} (status -> revisions).\n"
            f"Notes: {rev['feedback']}"
        )

    def _approve_final(self, arg: str, *, chat_id: int | None = None) -> str:
        from aico.agency.clients import get_project, record_delivery
        from aico.approvals import ApprovalRequiredError, get_approval, resolve_approval

        parts = arg.split(None, 2)
        if len(parts) < 2:
            return "Usage: /approve_final <project_id> <approval_id> [video_path]"
        try:
            pid = int(parts[0])
            aid = int(parts[1])
        except ValueError:
            return "Project ID and Approval ID must be integers."
        proj = get_project(self.company.memory, pid)
        if not proj:
            return f"Project #{pid} not found."
        appr = get_approval(self.company.memory, aid)
        if appr is None:
            return f"Final delivery blocked: Approval #{aid} not found."
        if appr.status == "rejected":
            return f"Final delivery blocked: Approval #{aid} was rejected."
        if appr.status == "pending":
            appr = resolve_approval(
                self.company.memory,
                aid,
                decision="approved",
                decided_by="telegram_owner",
                note=f"Approved final delivery for Project #{pid}",
            )

        src_str = parts[2].strip() if len(parts) >= 3 else str((appr.payload or {}).get("video_path") or proj["delivery_path"] or "")
        src_path = Path(src_str)
        if not src_str or not src_path.is_file():
            return f"Approval #{aid} is approved, but final MP4 was not found at '{src_str}'."

        target_chat = chat_id if (chat_id is not None and chat_id in self.allowed) else next(iter(self.allowed))
        delivery = self.deliver_video_with_fallback(
            target_chat,
            src_path,
            caption=f"FINAL APPROVED DELIVERY — Project #{pid}: {proj['title']} (Approval #{aid})",
        )
        ref = str(delivery.get("message_id") or delivery.get("link") or "")
        try:
            rec = record_delivery(
                self.company.memory,
                pid,
                approval_id=aid,
                file_path=str(src_path),
                file_size_bytes=int(delivery.get("size_bytes") or src_path.stat().st_size),
                delivery_method=str(delivery.get("method") or "telegram"),
                delivery_ref=ref,
                notes=f"Approved via gate #{aid}",
            )
        except ApprovalRequiredError as exc:
            return str(exc)
        return (
            f"Final Delivery #{rec['id']} completed for Project #{pid} (Approval #{aid}).\n"
            f"Method: {rec['delivery_method']} | Ref: {rec['delivery_ref']} | Stage -> delivered."
        )

    def _delivery_history(self, arg: str) -> str:
        from aico.agency.clients import list_delivery_history

        pid: int | None = None
        if arg.strip():
            try:
                pid = int(arg.strip().split()[0])
            except ValueError:
                return "Usage: /delivery_history [project_id]"
        rows = list_delivery_history(self.company.memory, project_id=pid, limit=15)
        if not rows:
            scope = f"Project #{pid}" if pid is not None else "any project"
            return f"No approved deliveries recorded for {scope} yet."
        lines = ["Approved Delivery History:"]
        for r in rows:
            mb = r["file_size_bytes"] / (1024 * 1024)
            lines.append(
                f"#{r['id']} Project #{r['project_id']} | Approval #{r['approval_id']} | "
                f"{r['delivery_method']} ({mb:.1f} MB) | ref={r['delivery_ref']} | {r['delivered_at']}"
            )
        return "\n".join(lines)

    def _platforms(self) -> str:
        from aico.video.platforms import PLATFORM_PRESETS

        lines = ["Supported Multi-Platform Export Presets ($0, policy-compliant, approval-gated):"]
        for key, p in PLATFORM_PRESETS.items():
            mode = "OAuth API (approval-gated)" if p.auto_publish_supported else "Manual bundle (approval-gated)"
            lines.append(
                f"• {key} ({p.display_name}): {p.aspect_ratio} {p.width}x{p.height}, max {p.max_duration_sec}s, {mode}"
            )
        lines.append("Use /export_platform <project_id> <platform|all> [mp4_path] to build export bundles.")
        return "\n".join(lines)

    def _export_platform(self, arg: str) -> str:
        from aico.agency.clients import get_project
        from aico.approvals import request_approval
        from aico.video.platforms import PLATFORM_PRESETS, export_platform_bundle, resolve_platform

        parts = arg.split(None, 2)
        if len(parts) < 2:
            return (
                "Usage: /export_platform <project_id> <platform|all> [mp4_path]\n"
                "Platforms: youtube_shorts, youtube_long, instagram_reels, tiktok, facebook_reels, linkedin, or all"
            )
        try:
            pid = int(parts[0])
        except ValueError:
            return "Project ID must be an integer."
        proj = get_project(self.company.memory, pid)
        if not proj:
            return f"Project #{pid} not found."

        plat_arg = parts[1].strip().lower()
        targets = list(PLATFORM_PRESETS.keys()) if plat_arg == "all" else [resolve_platform(plat_arg).key]
        src_str = parts[2].strip() if len(parts) >= 3 else str(proj.get("delivery_path") or "")
        src_path = Path(src_str)
        if not src_str or not src_path.is_file():
            return f"Source MP4 not found at '{src_str}'. Pass an existing MP4 path as the 3rd argument."

        out_root = Path("data/exports") / f"project_{pid}"
        bundles = []
        for pkey in targets:
            b = export_platform_bundle(
                src_path,
                pkey,
                out_root,
                title=str(proj.get("title") or f"Project {pid}"),
                hook=str(proj.get("title") or ""),
                summary=str(proj.get("notes") or ""),
                niche=str(proj.get("service_type") or ""),
            )
            bundles.append(b)

        req = request_approval(
            self.company.memory,
            category="publishing",
            action_type="publish_platform_export",
            summary=f"Approve publishing/delivery of {len(bundles)} platform export bundle(s) for Project #{pid}",
            payload={"project_id": pid, "platforms": targets, "bundle_dirs": [str(b.bundle_dir) for b in bundles]},
            requested_by="telegram_bot",
        )
        lines = [f"Exported {len(bundles)} platform bundle(s) for Project #{pid} (Approval Gate #{req.id} pending — nothing published):"]
        for b in bundles:
            lines.append(f"• {b.platform}: {b.video_path} ({b.size_mb:.1f} MB, {b.duration_sec:.1f}s) + caption.txt + thumbnail.jpg")
        return "\n".join(lines)

    def _usage(self) -> str:
        from aico.video.jobs import recover_interrupted_jobs
        from aico.video.reliability import UsageMonitor

        recovered = recover_interrupted_jobs(self.company.memory)
        s = UsageMonitor(self.company.memory).summary()
        return (
            f"Zyber Free-Tier Usage ({s['month']}):\n"
            f"• Gemini calls: {s['gemini_calls']} (429 rate-limits: {s['gemini_429_count']}, cooling down: {s['gemini_cooling_down']})\n"
            f"• GitHub Actions est: {s['actions_minutes_est']:.1f} min ({s['actions_budget_pct']:.1f}% of 2,000 min private-repo free tier; public repos unlimited)\n"
            f"• Renders: started={s['renders_started']}, ok={s['renders_succeeded']}, failed={s['renders_failed']}, recovered={s['renders_recovered']}\n"
            f"• Interrupted jobs recovered this check: {len(recovered)}"
        )


    def _status(self) -> str:
        counts = self.company.memory.counts()
        settings = self.company.settings
        return (
            "Status\n"
            f"LLM provider: {settings.llm_provider} / {settings.llm_model}\n"
            f"Live search: {settings.live_search}\n"
            f"Tasks: {counts['tasks']} (open {counts['open_tasks']})\n"
            f"Messages: {counts['messages']}\n"
            f"Memory keys: {counts['memory_keys']}\n"
            "Working bots: manager, research, business, content, marketing, sales, automation, finance, quality"
        )

    def _tasks(self) -> str:
        tasks = self.company.memory.list_tasks(limit=12)
        if not tasks:
            return "No tasks yet."
        lines = []
        for task in tasks:
            lines.append(f"#{task.id} [{task.status}] {task.assignee or '-'} — {task.title}")
        return "\n".join(lines)

    def _memory(self, query: str) -> str:
        if not query:
            items = self.company.memory.kv_list(limit=12)
            if not items:
                return "Shared memory is empty."
            return "\n".join(f"{key}: {value[:180]}" for key, value, _ts in items)
        try:
            cleaned = validate_memory_query(query)
        except ValidationError as exc:
            return str(exc)
        hits = self.company.memory.search(cleaned, limit=8)
        if not hits:
            return "No memory matches."
        return "\n\n".join(f"{hit['kind']} {hit['ref_id']}: {hit['body'][:240]}" for hit in hits)

    def _ledger(self, kind: str, payload: str) -> str:
        parts = payload.split()
        if len(parts) < 2:
            return f"Usage: /{kind} <amount> <category> [note]"
        try:
            amount = float(parts[0])
        except ValueError:
            return "Amount must be a number."
        category = parts[1]
        note = " ".join(parts[2:])
        try:
            entry = self.company.memory.add_ledger_entry(
                kind=kind,
                amount=amount,
                category=category,
                note=note,
            )
        except ValidationError as exc:
            return str(exc)
        return (
            f"Recorded {entry['kind']} #{entry['id']}: "
            f"{entry['amount']} {entry['currency']} {entry['category']} {entry['note']}"
        ).strip()

    def _finance(self, month: str) -> str:
        from datetime import datetime, timezone

        if not month:
            now = datetime.now(timezone.utc)
            month = f"{now.year:04d}-{now.month:02d}"
        try:
            summary = self.company.memory.monthly_summary(month)
        except ValidationError as exc:
            return str(exc)
        return (
            f"{summary['month']} income {summary['income']} · "
            f"expense {summary['expense']} · net {summary['net']} {summary['currency']}"
        )


def run_polling(company: Company | None = None) -> None:
    company = company or Company()
    bot = TelegramBot(company)
    bot.poll_forever()


def poll_window(seconds: float, company: Company | None = None) -> int:
    company = company or Company()
    bot = TelegramBot(company)
    bot.delete_webhook()
    return bot.poll_window(seconds)


def poll_once(company: Company | None = None) -> int:
    company = company or Company()
    bot = TelegramBot(company)
    offset = int(company.memory.kv_get("telegram:offset") or "0")
    return bot.poll_once(offset, timeout=0)


def _brand_cmd(self: Any, arg: str) -> str:
    """/brand <client_id> [key=value ...] — show or update a client's branding profile."""
    from aico.agency.clients import get_brand_profile, set_brand_profile

    parts = arg.split()
    if not parts or not parts[0].isdigit():
        return (
            "Usage: /brand <client_id> [primary=#hex] [accent=#hex] [bg=#hex] [text=#hex] "
            "[font=Name] [tagline=...] [cta=...]\nExample: /brand 1 accent=#D9822B cta=Order_Fresh_Today"
        )
    cid = int(parts[0])
    current = get_brand_profile(self.company.memory, cid) or {}
    updates: dict[str, str] = {}
    keymap = {
        "primary": "primary_color", "accent": "accent_color", "bg": "bg_color", "text": "text_color",
        "font": "font_family", "tagline": "tagline", "cta": "cta_text", "logo": "logo_path",
    }
    for tok in parts[1:]:
        if "=" not in tok:
            return f"Bad option '{tok}'. Use key=value."
        k, v = tok.split("=", 1)
        if k.lower() not in keymap:
            return f"Unknown brand field '{k}'. Fields: {', '.join(keymap)}"
        updates[keymap[k.lower()]] = v.replace("_", " ")
    if updates:
        merged = {k: current.get(k) for k in keymap.values() if current.get(k) is not None}
        merged.update(updates)
        try:
            current = set_brand_profile(self.company.memory, cid, **merged)
        except Exception as exc:  # FK failure etc.
            return f"Could not save brand profile for client #{cid}: {exc}"
    if not current:
        return f"Client #{cid} has no brand profile yet. Set one with /brand {cid} accent=#D9822B"
    return (
        f"Brand profile for client #{cid}:\n"
        f"primary {current['primary_color']} · accent {current['accent_color']} · bg {current['bg_color']} · text {current['text_color']}\n"
        f"font {current['font_family']} · tagline: {current['tagline'] or '-'} · CTA: {current['cta_text']}\n"
        f"logo: {current['logo_path'] or '-'}"
    )


def _calendar_cmd(self: Any, arg: str) -> str:
    """/calendar [project_id] | add ... | status ... — content calendar (planning only; delivery stays approval-gated)."""
    from aico.agency.calendar import (
        CALENDAR_STATUSES,
        add_calendar_entry,
        format_calendar,
        list_calendar,
        set_calendar_status,
    )

    a = arg.strip()
    mem = self.company.memory
    try:
        if a.lower().startswith("add "):
            body = a[4:]
            platform = ""
            if "|" in body:
                body, platform = [x.strip() for x in body.split("|", 1)]
            bits = body.split(maxsplit=2)
            if len(bits) < 3 or not bits[0].isdigit():
                return "Usage: /calendar add <project_id> <YYYY-MM-DD> <title> [| platform]"
            e = add_calendar_entry(mem, int(bits[0]), bits[1], bits[2], platform=platform)
            return f"Calendar entry #{e['id']} added: {e['scheduled_date']} · P{e['project_id']} · {e['title']} · [planned]"
        if a.lower().startswith("status "):
            bits = a.split()
            if len(bits) != 3 or not bits[1].isdigit():
                return "Usage: /calendar status <entry_id> <" + "|".join(CALENDAR_STATUSES) + ">"
            e = set_calendar_status(mem, int(bits[1]), bits[2])
            return f"Calendar entry #{e['id']} is now [{e['status']}]."
        pid = int(a) if a.isdigit() else None
        return format_calendar(list_calendar(mem, project_id=pid))
    except (ValueError, PermissionError) as exc:
        return str(exc)


TelegramBot._brand = _brand_cmd  # type: ignore[attr-defined]
TelegramBot._calendar = _calendar_cmd  # type: ignore[attr-defined]
