"""Specialized commercial AI agency roles completing the 13-agent Zyber workforce.

All external actions (publishing, client communication, outreach, money) are strictly
prepared as drafts behind approval gates in aico.approvals — never executed autonomously.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from aico.agents.base import Agent
from aico.agents.context import sibling_results
from aico.approvals import request_approval
from aico.bus import TaskBus
from aico.llm.base import LLMClient
from aico.memory import MemoryStore
from aico.models import AgentResult, Task
from aico.video.models import ASPECT_PRESETS
from aico.video.scriptgen import generate_script_plan
from aico.video.semantic import check_story_continuity, detect_story_era


class StrategistAgent(Agent):
    role = "strategist"
    instructions = (
        "You are Zyber's Content Strategist. Build concrete, platform-specific content strategies "
        "for YouTube (long-form & Shorts), Instagram Reels, TikTok, and Facebook. "
        "Define target audience, content pillars, posting cadence, hook angles, and measurable KPIs. "
        "Stay strictly at $0 tool cost and never fabricate audience metrics or case studies."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        prompt = (
            f"Objective: {task.description}\n\n"
            f"Prior team context:\n{prior or '(none)'}\n\n"
            "Produce a concise, actionable multi-platform strategy with:\n"
            "1. Target audience & pain points\n"
            "2. Core content pillars (3-4)\n"
            "3. Platform format plan (YouTube, Shorts, Reels, TikTok, Facebook)\n"
            "4. Weekly cadence & measurable delivery KPIs"
        )
        body = self.ask(prompt)
        self.remember(f"strategy:{task.id}", body[:1200])
        return AgentResult(ok=True, summary=body, data={"role": self.role})


class ScriptwriterAgent(Agent):
    role = "scriptwriter"
    instructions = (
        "You are Zyber's Scriptwriter. Write high-retention scripts with a 3-second opening hook, "
        "clear scene-by-scene storytelling beats, visual cues, and an honest call to action. "
        "Never fabricate testimonials, client names, or guaranteed earnings."
    )

    def handle(self, task: Task) -> AgentResult:
        duration = 40
        m = re.search(r"\b(\d{2,3})\s*(?:s|sec|seconds)\b", task.description.lower())
        if m:
            duration = max(15, min(300, int(m.group(1))))
        plan = generate_script_plan(self.llm, task.description, duration=duration)
        continuity = check_story_continuity(plan.scenes, title=plan.title, hook=plan.hook)
        lines = [
            f"Title: {plan.title}",
            f"Mood: {plan.mood} | Scenes: {len(plan.scenes)} | Continuity: {continuity['score']}/100",
            f"Hook: {plan.hook}",
            "",
        ]
        for s in plan.scenes:
            lines.append(f"Scene {s.index} ({s.duration:.1f}s): {s.narration}")
            lines.append(f"  Visual cue: {s.visual_prompt} | Keywords: {', '.join(s.keywords)}")
        summary = "\n".join(lines)
        self.remember(f"script:{task.id}", summary[:2000])
        return AgentResult(
            ok=True,
            summary=summary,
            data={
                "title": plan.title,
                "mood": plan.mood,
                "scenes": len(plan.scenes),
                "continuity_score": continuity["score"],
            },
        )


class VisualDirectorAgent(Agent):
    role = "visual_director"
    instructions = (
        "You are Zyber's Visual Director. Plan historically accurate, commercially licensed "
        "(CC0 / Public Domain / CC-BY / CC-BY-SA only — never NC/ND) visuals for every scene, "
        "rejecting off-topic photos, modern anachronisms, and duplicate frames."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        era = detect_story_era(f"{task.description} {prior}")
        plan = generate_script_plan(self.llm, task.description, duration=40)
        lines = [
            f"Visual Direction Plan — {plan.title}",
            f"Detected Era: {era.label}",
            "License Policy: Commercial-safe only (CC0, Public Domain, CC-BY, CC-BY-SA; NC/ND rejected)",
            "Semantic Gate: Metadata + Era Check + Perceptual dHash Dedup + Gemini Vision (>=65/100)",
            "",
        ]
        for s in plan.scenes:
            lines.append(f"- Scene {s.index}: {s.visual_prompt} [keywords: {', '.join(s.keywords)}]")
        if era.is_historical:
            lines.append(f"\nForbidden anachronisms: {', '.join(era.forbidden_terms[:10])}...")
        summary = "\n".join(lines)
        self.remember(f"visual_plan:{task.id}", summary[:2000])
        return AgentResult(
            ok=True,
            summary=summary,
            data={"era": era.label, "is_historical": era.is_historical, "scenes": len(plan.scenes)},
        )


class VideoProducerAgent(Agent):
    role = "video_producer"
    instructions = (
        "You are Zyber's Video Producer. Prepare end-to-end production specifications "
        "(aspect ratio, resolution, voice, captions, music mood, QC gates) using Zyber's $0 FFmpeg/Piper studio."
    )

    def __init__(self, memory: MemoryStore, bus: TaskBus, llm: LLMClient, *, output_dir: Path | None = None) -> None:
        super().__init__(memory, bus, llm)
        self.output_dir = output_dir or Path("data/production")

    def handle(self, task: Task) -> AgentResult:
        low = task.description.lower()
        if any(k in low for k in ("long-form", "long form", "documentary", "16:9", "landscape", "youtube video")):
            aspect = "16:9"
            duration = 120
        elif any(k in low for k in ("square", "1:1", "facebook post")):
            aspect = "1:1"
            duration = 45
        else:
            aspect = "9:16"
            duration = 40
        width, height = ASPECT_PRESETS[aspect]
        spec = {
            "aspect_ratio": aspect,
            "resolution": f"{width}x{height}",
            "target_duration_sec": duration,
            "voice": "en_US-ryan-medium",
            "caption_style": "karaoke",
            "visual_source": "auto",
            "qc_policy": "dual_gate (technical >= 75 AND creative >= 75)",
            "deliverables": ["video.mp4", "captions.ass", "credits.json", "credits.txt", "qc_report.json"],
        }
        summary = (
            f"Video Production Spec ({aspect}, {width}x{height}, ~{duration}s):\n"
            + json.dumps(spec, indent=2)
        )
        self.remember(f"prod_spec:{task.id}", summary)
        return AgentResult(ok=True, summary=summary, data=spec)


class EditorAgent(Agent):
    role = "editor"
    instructions = (
        "You are Zyber's Video Editor. Review pacing, opening hook clarity, audio loudness (-15 LUFS), "
        "caption readability, scene transition flow, and visual consistency. Output specific, testable edits."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        prompt = (
            f"Editing review for: {task.description}\n\n"
            f"Pipeline draft/context:\n{prior or '(none)'}\n\n"
            "Provide a concrete editorial pass covering:\n"
            "1. Opening 3-second hook punch-up\n"
            "2. Pacing & scene cut cadence\n"
            "3. Audio mix (-15 LUFS voice, ducked music bed) & subtitle clarity\n"
            "4. Visual continuity & era/brand consistency checks"
        )
        body = self.ask(prompt)
        self.remember(f"edit_notes:{task.id}", body[:1500])
        return AgentResult(ok=True, summary=body, data={"role": self.role})


class PublisherAgent(Agent):
    role = "publisher"
    instructions = (
        "You are Zyber's Publisher. Prepare platform-specific upload packages (title, description, "
        "hashtags, tags, thumbnail prompt, and publishing schedule). NEVER publish or post directly; "
        "every upload package MUST wait for explicit owner approval."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        prompt = (
            f"Prepare a platform publishing package (DRAFT ONLY, DO NOT PUBLISH) for: {task.description}\n\n"
            f"Context:\n{prior or '(none)'}\n\n"
            "Include:\n"
            "1. Platform-ready title & description\n"
            "2. Hashtags & keyword tags\n"
            "3. Recommended publishing schedule (IST + target audience timezone)\n"
            "4. Pre-publish compliance checklist (credits, licenses, brand disclosure)"
        )
        package = self.ask(prompt)
        gate = request_approval(
            self.memory,
            category="publishing",
            action_type="publish_content_package",
            summary=f"Publishing package for task #{task.id}: {task.description[:100]}",
            requested_by=self.role,
            payload={"task_id": task.id, "package_preview": package[:600]},
        )
        summary = (
            f"[APPROVAL REQUIRED — Gate #{gate.id} ({gate.category}) | Status: {gate.status}]\n"
            f"Nothing has been published. Review and approve before uploading.\n\n{package}"
        )
        self.remember(f"publish_pkg:{task.id}", summary[:2000])
        return AgentResult(
            ok=True,
            summary=summary,
            data={"approval_id": gate.id, "published": False},
        )


class ClientManagerAgent(Agent):
    role = "client_manager"
    instructions = (
        "You are Zyber's Client Manager. Structure client briefs, track project stages and revision requests, "
        "prepare delivery checklists, and draft clear client status updates. NEVER send external emails or "
        "messages without explicit owner approval."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        prompt = (
            f"Client management task: {task.description}\n\n"
            f"Context:\n{prior or '(none)'}\n\n"
            "Produce:\n"
            "1. Structured brief / scope summary\n"
            "2. Deliverable checklist & revision SLA\n"
            "3. Draft client update message (DRAFT ONLY — awaiting owner approval before sending)"
        )
        draft = self.ask(prompt)
        gate = request_approval(
            self.memory,
            category="external_communication",
            action_type="send_client_update",
            summary=f"Client update draft for task #{task.id}: {task.description[:100]}",
            requested_by=self.role,
            payload={"task_id": task.id, "draft_preview": draft[:600]},
        )
        summary = (
            f"[APPROVAL REQUIRED — Gate #{gate.id} ({gate.category}) | Status: {gate.status}]\n"
            f"Draft only — no message sent.\n\n{draft}"
        )
        self.remember(f"client_update:{task.id}", summary[:2000])
        return AgentResult(
            ok=True,
            summary=summary,
            data={"approval_id": gate.id, "sent": False},
        )


class AnalyticsAgent(Agent):
    role = "analytics"
    instructions = (
        "You are Zyber's Analytics Agent. Analyze ONLY real performance data supplied in the task or database. "
        "NEVER fabricate views, CTR, watch time, or revenue numbers. If no real metrics are provided, "
        "explicitly state that data is missing and list the exact metrics to collect."
    )

    def handle(self, task: Task) -> AgentResult:
        prior = sibling_results(self.memory, task)
        # Extract any explicit real numeric metrics from task description (e.g. views=1200, ctr=5.2%)
        found_metrics: dict[str, str] = {}
        for key in ("views", "impressions", "ctr", "watch_time", "retention", "clicks", "conversions", "revenue"):
            m = re.search(rf"\b{key}\s*[:=]\s*([0-9.,%$]+)", task.description, re.IGNORECASE)
            if m:
                found_metrics[key] = m.group(1)

        if not found_metrics:
            summary = (
                "Analytics Review — No Verified Metrics Provided\n"
                "No real performance metrics were supplied in this task (Zyber never fabricates analytics).\n"
                "To generate a real performance report, provide actual platform exports containing:\n"
                "- Views & Impressions\n- Click-Through Rate (CTR %)\n"
                "- Average View Duration / Retention (%)\n- Conversions / Leads / Revenue (if applicable)"
            )
            return AgentResult(ok=True, summary=summary, data={"metrics_provided": False})

        prompt = (
            f"Analyze these REAL provided metrics (do NOT invent any additional numbers):\n"
            f"{json.dumps(found_metrics, indent=2)}\n\n"
            f"Goal/Context: {task.description}\n{prior[:800]}\n\n"
            "Provide: (1) factual summary of the provided numbers, (2) bottlenecks, (3) 3 concrete next tests."
        )
        body = self.ask(prompt)
        self.remember(f"analytics:{task.id}", body[:1500])
        return AgentResult(ok=True, summary=body, data={"metrics_provided": True, "metrics": found_metrics})
