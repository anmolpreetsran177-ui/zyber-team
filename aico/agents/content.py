"""Content Bot: scripts, hooks, titles, thumbnail concepts, captions, optional voiceover."""

from __future__ import annotations

from pathlib import Path

from aico.agents.base import Agent
from aico.agents.context import parent_goal, sibling_results
from aico.models import AgentResult, Task
from aico.tools.tts import synthesize


class ContentAgent(Agent):
    role = "content"
    instructions = (
        "You are the Content Bot. Draft scripts and posts. Do not publish anything. "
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
        voice_note = "Voiceover skipped. Set AICO_TTS=1 and install optional edge-tts to generate an mp3."
        if self.tts_enabled:
            audio = synthesize(_voice_text(summary), self.output_dir / f"task-{task.id}.mp3")
            voice_note = f"Voiceover file: {audio}" if audio else "Voiceover requested but not created."
        summary = f"{summary.rstrip()}\n\nDraft file: {script_path}\n{voice_note}"
        self.memory.kv_set("latest_content", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary, data={"draft": str(script_path)})


def _voice_text(summary: str) -> str:
    for marker in ("Shorts script:", "YouTube script:", "Hook:"):
        idx = summary.find(marker)
        if idx >= 0:
            return summary[idx : idx + 500]
    return summary[:500]
