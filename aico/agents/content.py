"""Content Bot: scripts, hooks, titles, thumbnails, captions, and autonomous MP4 video production."""

from __future__ import annotations

import os
import re
from pathlib import Path

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Task
from aico.tools.tts import synthesize

_VIDEO_PROD_RE = re.compile(
    r"\b(make|create|render|produce|export|build|generate|clip)\b.{0,30}\b(video|mp4|short|shorts|reel|reels)\b",
    re.IGNORECASE,
)


def is_video_production_goal(goal: str) -> bool:
    return bool(_VIDEO_PROD_RE.search(goal or ""))


class ContentAgent(Agent):
    role = "content"
    instructions = (
        "You are the Content Bot. Draft scripts and posts, and produce finished 1080x1920 MP4 videos "
        "when video production is requested. Never publish to YouTube without explicit owner approval. "
        "Do not promise views or income. Keep claims tied to the provided context."
    )

    def __init__(self, memory, bus, llm, *, output_dir: Path, tts_enabled: bool) -> None:
        super().__init__(memory, bus, llm)
        self.output_dir = output_dir
        self.tts_enabled = tts_enabled

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        context = sibling_results(self.memory, task)

        # If this is an explicit video production goal and video rendering is enabled, produce an actual MP4 or dispatch render.
        render_flag = os.environ.get("AICO_VIDEO_RENDER", "").strip().lower() in {"1", "true", "yes", "on"}
        if is_video_production_goal(goal) and render_flag:
            return self._handle_video_production(task, goal)

        summary = self.ask(
            "TASK: CONTENT_PACK\n"
            f"GOAL: {goal}\n"
            "CONTEXT:\n"
            f"{context or 'No earlier bot output was available.'}\n"
            "Include hooks, titles, a YouTube script, a Shorts/TikTok/Instagram script, "
            "thumbnail concepts, and post captions. Mark everything as a draft."
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        script_path = self.output_dir / f"task-{task.id}.md"
        script_path.write_text(summary, encoding="utf-8")
        voice_note = "Voiceover skipped. Set AICO_TTS=1 or use /makevideo to render a full voiced MP4."
        if self.tts_enabled:
            audio = synthesize(_voice_text(summary), self.output_dir / f"task-{task.id}.mp3")
            voice_note = f"Voiceover file: {audio}" if audio else "Voiceover requested but not created."
        summary = f"{summary.rstrip()}\n\nDraft file: {script_path}\n{voice_note}"
        self.memory.kv_set("latest_content", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary, data={"draft": str(script_path)})

    def _handle_video_production(self, task: Task, goal: str) -> AgentResult:
        from aico.video.jobs import (
            dispatch_github_render,
            enqueue_video_job,
            load_video_settings,
            parse_makevideo_args,
            update_video_job,
        )

        cfg = load_video_settings(self.memory)
        topic, dur = parse_makevideo_args(goal, default_duration=cfg.duration)
        cfg.duration = dur
        job = enqueue_video_job(self.memory, kind="makevideo", payload=topic, duration=dur)

        # Prefer dispatching the dedicated GitHub Actions render workflow when running on Actions
        dispatched, wf_info = dispatch_github_render(job, cfg)
        if dispatched:
            update_video_job(self.memory, job["id"], status="rendering", workflow_url=wf_info)
            summary = (
                f"Video Job #{job['id']} dispatched to GitHub Actions render studio.\n"
                f"Topic: {topic[:160]}\n"
                f"Target duration: {dur}s | Voice: {cfg.voice} | Captions: {cfg.caption_style}\n"
                f"Workflow: {wf_info}\n"
                "Note: Not published to YouTube (requires explicit owner approval)."
            )
            self.memory.kv_set("latest_content", summary)
            self.bus.complete(task.id, self.role, summary, notify="manager")
            return AgentResult(ok=True, summary=summary, data={"job_id": job["id"], "workflow_url": wf_info})

        # Local / direct render path
        from aico.video.render import render_script_to_video

        out_dir = self.output_dir / "videos"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = out_dir / f"job-{job['id']}.mp4"
        update_video_job(self.memory, job["id"], status="rendering")
        res = render_script_to_video(topic, out_mp4, llm=self.llm, settings=cfg)
        if res.ok and res.output_path:
            update_video_job(
                self.memory,
                job["id"],
                status="done",
                output_path=str(res.output_path),
                qc_summary=res.qc.summary_line(),
            )
            summary = (
                f"Video Job #{job['id']} rendered and passed QC.\n"
                f"Title: {res.script_title}\n"
                f"MP4 file: {res.output_path}\n"
                f"{res.qc.summary_line()}\n"
                f"Scenes: {res.scenes} | Render attempts: {res.attempts}\n"
                "Not published to YouTube (requires explicit owner approval)."
            )
            self.memory.kv_set("latest_content", summary)
            self.bus.complete(task.id, self.role, summary, notify="manager")
            return AgentResult(ok=True, summary=summary, data={"job_id": job["id"], "mp4": str(res.output_path)})

        update_video_job(
            self.memory,
            job["id"],
            status="failed",
            qc_summary=res.qc.summary_line(),
            error=res.error,
        )
        summary = f"Video Job #{job['id']} failed QC after {res.attempts} attempts: {res.error}"
        self.memory.kv_set("latest_content", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=False, summary=summary, data={"job_id": job["id"], "error": res.error})


def _voice_text(summary: str) -> str:
    for marker in ("Shorts script:", "YouTube script:", "Hook:"):
        idx = summary.find(marker)
        if idx >= 0:
            return summary[idx : idx + 500]
    return summary[:500]
