"""Script and scene planner for Script-to-Video Shorts."""

from __future__ import annotations

import json
import re
from typing import Any

from aico.llm.base import ChatMessage, LLMClient
from aico.video.grammar import clean_promo_copy
from aico.video.models import Scene, ScriptPlan


def _detect_mood(text: str) -> str:
    low = text.lower()
    if any(w in low for w in ("crime", "mystery", "murder", "heist", "disappear", "detective", "cold case", "unsolved", "secret", "dark", "horror")):
        return "mystery"
    if any(w in low for w in ("fitness", "workout", "business", "money", "growth", "hack", "tips", "energy")):
        return "upbeat"
    return "documentary"


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _is_full_script(text: str) -> bool:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    return len(text.split()) >= 45 and len(sentences) >= 4


def _split_into_scenes(text: str, mood: str, target_scenes: int) -> ScriptPlan:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not sentences:
        sentences = [text.strip() or "An unsolved mystery that baffled investigators for decades."]
    chunks: list[str] = []
    for sent in sentences:
        words = sent.split()
        if len(words) <= 13:
            chunks.append(sent)
        else:
            mid = len(words) // 2
            # Split near the middle but at a phrase boundary: after punctuation, or before a
            # preposition/conjunction, and never right after a function word or determiner.
            func = {"a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with", "from",
                    "and", "or", "but", "its", "his", "her", "their", "last", "my", "our"}
            starters = {"and", "but", "or", "in", "on", "at", "from", "with", "of", "to", "for", "which", "that"}

            def _c(w: str) -> str:
                return re.sub(r"[^a-z0-9]", "", w.lower())

            best_k, best_score = mid, -1e9
            for k in range(max(4, mid - 4), min(len(words) - 4, mid + 4) + 1):
                prev_w, next_w = words[k - 1], words[k]
                score = -abs(k - mid) * 1.0
                if prev_w.endswith((".", ",", ";", ":")):
                    score += 6
                if _c(next_w) in starters:
                    score += 4
                if _c(prev_w) in func:
                    score -= 8
                if score > best_score:
                    best_k, best_score = k, score
            mid = best_k
            chunks.append(" ".join(words[:mid]))
            chunks.append(" ".join(words[mid:]))
    while len(chunks) > max(target_scenes + 2, 14):
        chunks[-2] = f"{chunks[-2]} {chunks[-1]}"
        chunks.pop()
    title = " ".join(chunks[0].split()[:6]).rstrip(".,!?:;")
    scenes: list[Scene] = []
    for i, chunk in enumerate(chunks, start=1):
        kws = [w.strip(".,!?:;'\"") for w in chunk.split() if len(w.strip(".,!?:;'\"")) >= 4][:4]
        style = "dark moody noir cinematography, dramatic lighting, vertical 9:16" if mood == "mystery" else "cinematic atmospheric vertical 9:16 photography, dramatic lighting"
        scenes.append(
            Scene(
                index=i,
                narration=chunk,
                visual_prompt=f"{chunk}, {style}, ultra detailed, no text, no watermark",
                keywords=kws or ["cinematic", "scene"],
            )
        )
    return ScriptPlan(title=title, hook=scenes[0].narration, mood=mood, scenes=scenes)


def _fallback_crime_or_topic_plan(topic: str, duration: int, mood: str) -> ScriptPlan:
    clean_topic = topic.strip().rstrip(".")
    _cooper = any(k in clean_topic.lower() for k in ("cooper", "norjak"))
    if mood == "mystery" and _cooper and len(clean_topic.split()) <= 18:
        raw_scenes = [
            (
                "In 1971, a man in a dark suit vanished from mid-air with two hundred thousand dollars.",
                "man in dark suit and sunglasses boarding a rainy 1970s commercial airplane at night, noir cinematography, dramatic rim lighting",
                ["Boeing 727", "airplane night", "commercial jet"],
            ),
            (
                "He bought a one-way ticket from Portland to Seattle under the name Dan Cooper.",
                "vintage 1970s airport boarding pass and dimly lit terminal counter, moody film grain, cinematic",
                ["airport terminal", "boarding gate", "runway night"],
            ),
            (
                "Minutes after takeoff, he handed a flight attendant a quiet note.",
                "hand passing a folded paper note inside a dimly lit vintage airplane cabin, suspenseful close up",
                ["airplane cabin", "aircraft interior", "airplane window"],
            ),
            (
                "Inside his briefcase, he claimed, was a ticking bomb.",
                "open black leather briefcase in dark cabin shadows showing mysterious red wires, thriller lighting",
                ["leather briefcase", "black suitcase", "dark corridor"],
            ),
            (
                "The FBI scrambled on the ground, gathering marked twenty-dollar bills and four parachutes.",
                "stack of vintage twenty dollar bills under a desk lamp in a 1970s detective office, noir",
                ["twenty dollar bill", "dollar banknotes", "cash stack"],
            ),
            (
                "Once the ransom was aboard, Cooper ordered the pilots back into a freezing thunderstorm.",
                "commercial jet flying through dark storm clouds with distant lightning at night, cinematic",
                ["thunderstorm lightning", "dark storm clouds", "night sky"],
            ),
            (
                "At ten thousand feet, he lowered the rear airstair into the pitch-black sky.",
                "open rear aircraft stairway facing dark rainy night clouds above pine forests, dramatic",
                ["aircraft stairs", "night clouds", "storm sky"],
            ),
            (
                "Then, without a single trace, he stepped out into the storm and disappeared forever.",
                "lone silhouette jumping from an aircraft into foggy Pacific Northwest pine forest at night",
                ["pine forest fog", "misty forest", "evergreen trees"],
            ),
            (
                "Nine years later, a boy digging by a river found crumbling bundles of the ransom cash.",
                "weathered old banknotes half buried in wet sandy riverbank beside misty evergreen trees",
                ["sandy riverbank", "misty river", "forest stream"],
            ),
            (
                "Over fifty years later, the FBI closed the case, and no one ever solved who Dan Cooper really was.",
                "vintage manila FBI case file stamped unsolved on a dark wooden desk under a single lamp",
                ["vintage desk lamp", "detective desk", "archive folder"],
            ),
        ]
        target = max(6, min(len(raw_scenes), round(duration / 3.8)))
        scenes = [
            Scene(
                index=i,
                narration=n,
                visual_prompt=f"{p}, vertical 9:16, no text, no watermark",
                keywords=k,
            )
            for i, (n, p, k) in enumerate(raw_scenes[:target], start=1)
        ]
        return ScriptPlan(title=clean_topic[:50] or "Unsolved Mystery", hook=scenes[0].narration, mood="mystery", scenes=scenes, wiki_topic="D. B. Cooper")

    # Generic structured fallback for any non-mystery topic
    lines = [
        f"Most people miss the real story behind {clean_topic}.",
        f"At first glance, {clean_topic} looks ordinary, but one detail changes everything.",
        "Look closely at how it actually started and why nobody noticed early on.",
        "Once the pattern became clear, experts had to rethink every assumption.",
        "That single turning point reshaped how people look at it today.",
        "What do you think really happened? Drop your theory below.",
    ]
    return _split_into_scenes(" ".join(lines), mood, max(6, round(duration / 4)))


def generate_script_plan(llm: LLMClient | None, topic_or_script: str, duration: int = 40) -> ScriptPlan:
    """Create a paced, scene-by-scene Short script with a strong 2-second hook."""
    text = topic_or_script.strip()
    mood = _detect_mood(text)
    target_scenes = max(6, min(14, round(duration / 3.5)))
    target_words = max(55, min(195, int(duration * 2.55)))

    if _is_full_script(text):
        return _split_into_scenes(text, mood, target_scenes)

    if llm is None:
        return _fallback_crime_or_topic_plan(text, duration, mood)

    prompt = (
        "You are a viral YouTube Shorts director and scriptwriter. "
        f"Create a tightly paced {duration}-second vertical video script about: {text}\n"
        f"Target total narration: about {target_words} words across {target_scenes} visual scenes "
        "(so visuals change every 2.5 to 4 seconds).\n"
        "Requirements:\n"
        "- Scene 1 MUST be a gripping hook delivered in the first 2-3 seconds (6-12 words).\n"
        "- Tell a real, compelling story with concrete details, tension, and a memorable ending.\n"
        "- Each scene has: narration (8-16 words, grammatically spotless spoken English with correct 'a'/'an' articles, verified historical numbers/dates, no hype clichés like 'ultra potent' or 'magic liquid', no stage directions, no markdown), "
        "visual_prompt (rich cinematic vertical 9:16 scene description, NO text/letters/watermarks in image), "
        "and keywords (2-3 concrete 2-3 word photographic search phrases anchored to the story setting and era — e.g. '19th century sailing ship', 'stormy atlantic ocean', 'wooden ship deck'; NEVER generic domestic terms like 'wooden crates', 'empty hallway', 'cookies', or ambiguous single words like 'money', 'note', 'case').\n"
        "- Respond with ONLY valid JSON matching this schema:\n"
        '{"title": "Short Punchy Title", "wiki_topic": "Exact Wikipedia article title if real event/person/place, else empty string", "mood": "mystery|documentary|upbeat", '
        '"scenes": [{"narration": "...", "visual_prompt": "...", "keywords": ["...", "..."]}]}'
    )
    try:
        raw = llm.complete(
            [
                ChatMessage(role="system", content="Return strict JSON only. No markdown commentary outside JSON."),
                ChatMessage(role="user", content=prompt),
            ],
            temperature=0.5,
        )
    except Exception:
        return _fallback_crime_or_topic_plan(text, duration, mood)

    parsed = _extract_json(raw)
    if not parsed or not isinstance(parsed.get("scenes"), list) or len(parsed["scenes"]) < 4:
        return _fallback_crime_or_topic_plan(text, duration, mood)

    scenes: list[Scene] = []
    for idx, item in enumerate(parsed["scenes"][:15], start=1):
        if not isinstance(item, dict):
            continue
        narr = str(item.get("narration", "")).strip()
        if not narr:
            continue
        vprompt = str(item.get("visual_prompt", "")).strip() or f"{narr}, cinematic vertical 9:16 photography"
        if "no text" not in vprompt.lower():
            vprompt = f"{vprompt}, cinematic vertical 9:16, dramatic lighting, no text, no watermark"
        kws_raw = item.get("keywords") or []
        kws = [str(k).strip() for k in kws_raw if str(k).strip()][:4]
        scenes.append(Scene(index=idx, narration=narr, visual_prompt=vprompt, keywords=kws))

    if len(scenes) < 4:
        return _fallback_crime_or_topic_plan(text, duration, mood)

    title = str(parsed.get("title", "")).strip() or text[:50]
    plan_mood = str(parsed.get("mood", mood)).strip().lower()
    if plan_mood not in {"mystery", "documentary", "upbeat"}:
        plan_mood = mood
    is_promo_txt = plan_mood == "upbeat" or any(
        w in text.lower() for w in ("promo", "ad", "brand", "roasters", "coffee", "product", "launch")
    )
    for sc in scenes:
        sc.narration = clean_promo_copy(sc.narration, is_promo=is_promo_txt)
    wiki_topic = str(parsed.get("wiki_topic", "")).strip()[:80]
    return ScriptPlan(title=title[:60], hook=scenes[0].narration, mood=plan_mood, scenes=scenes, wiki_topic=wiki_topic)
