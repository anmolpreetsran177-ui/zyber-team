"""Pipeline A: Script-to-Video end-to-end 1080x1920 MP4 studio renderer with QC retry loop."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from aico.llm.base import LLMClient
from aico.logutil import get_logger
from aico.video.audio import generate_ambient_bed
from aico.video.captions import align_words_whisper, build_ass_subtitles
from aico.video.models import QCReport, RenderResult, Scene, VideoSettings
from aico.video.qc import run_qc
from aico.video.scriptgen import generate_script_plan
from aico.video.tts import synthesize_scenes
from aico.video.semantic import write_credits_manifest
from aico.video.visuals import acquire_scene_visuals

log = get_logger("aico.video.render")


def _render_scene_clip(
    scene: Scene,
    out_mp4: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    is_last: bool = False,
) -> Path:
    """Render one scene image into a smooth Ken Burns motion clip with varied camera paths."""
    assert scene.image_path is not None
    dur = max(1.2, scene.duration)
    frames = max(int(round(dur * fps)), fps)
    src_kind = str((scene.visual_audit or {}).get("source") or "")
    is_text_card = src_kind in ("brand_graphics", "archival_editorial", "finance_graphics")

    if is_text_card:
        # Subtle 4% crisp zoom on typography cards so headlines stay razor-sharp
        z_expr = "min(zoom+0.0004,1.04)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        # 4 varied documentary/commercial camera paths: zoom-in, zoom-out, pan-left, pan-right
        mode = (scene.index - 1) % 4
        if mode == 0:
            z_expr = "min(zoom+0.0012,1.15)"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 1:
            z_expr = "if(eq(on,1),1.14,max(zoom-0.0011,1.0))"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif mode == 2:
            z_expr = "1.10"
            x_expr = f"(iw-iw/zoom)*(0.25+0.50*on/{frames})"
            y_expr = "ih/2-(ih/zoom/2)"
        else:
            z_expr = "1.10"
            x_expr = f"(iw-iw/zoom)*(0.75-0.50*on/{frames})"
            y_expr = "ih/2-(ih/zoom/2)"

    fade_out = f",fade=t=out:st={max(0.1, dur - 0.42):.3f}:d=0.40" if is_last and dur >= 1.5 else ""
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps}"
        f"{fade_out},format=yuv420p"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-loop",
        "1",
        "-i",
        str(scene.image_path),
        "-t",
        f"{dur:.3f}",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, timeout=120)
    return out_mp4


def _concat_with_xfade(clips: list[Path], durations: list[float], out_mp4: Path, *, xfade_dur: float = 0.25) -> Path:
    """Join scene clips using smooth FFmpeg xfade transitions, or crisp hard cuts when xfade_dur <= 0."""
    if len(clips) == 1:
        shutil.copy2(clips[0], out_mp4)
        return out_mp4
    if xfade_dur <= 0.0:
        # Crisp hard cuts: prevents ghosted overlapping headlines on motion-graphics promo cards
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        for c in clips:
            cmd.extend(["-i", str(c)])
        in_labels = "".join(f"[{i}:v:0]" for i in range(len(clips)))
        cmd.extend(
            [
                "-filter_complex",
                f"{in_labels}concat=n={len(clips)}:v=1:a=0[vout]",
                "-map",
                "[vout]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "21",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ]
        )
        subprocess.run(cmd, check=True, timeout=240)
        return out_mp4

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for c in clips:
        cmd.extend(["-i", str(c)])

    transitions = ("fade", "dissolve", "smoothleft", "fadeblack", "fade", "smoothright")
    filters: list[str] = []
    cur_label = "[0:v]"
    offset = durations[0] - xfade_dur

    for i in range(1, len(clips)):
        next_label = f"[{i}:v]"
        out_label = f"[v{i}]" if i < len(clips) - 1 else "[vout]"
        trans = transitions[(i - 1) % len(transitions)]
        filters.append(
            f"{cur_label}{next_label}xfade=transition={trans}:duration={xfade_dur:.2f}:offset={max(0.1, offset):.3f}{out_label}"
        )
        cur_label = out_label
        offset += durations[i] - xfade_dur

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[vout]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ]
    )
    subprocess.run(cmd, check=True, timeout=240)
    return out_mp4


def _mix_audio_and_burn_captions(
    video_mp4: Path,
    narration_wav: Path,
    music_wav: Path,
    ass_path: Path,
    output_mp4: Path,
    *,
    music_volume: float = 0.14,
    target_lufs: float = -15.0,
) -> Path:
    """Mix voice + ducked ambient music, normalize loudness, and burn ASS captions into final MP4."""
    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")
    # Real sidechain ducking: music bed ducks cleanly whenever narrator speaks and lifts in pauses
    audio_filter = (
        f"[1:a]loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=9,asplit=2[voice_main][voice_sc];"
        f"[2:a]volume={min(0.28, music_volume * 1.25):.2f}[bg_pre];"
        "[bg_pre][voice_sc]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=300[bg_ducked];"
        "[voice_main][bg_ducked]amix=inputs=2:duration=first:dropout_transition=1.5[mixed];"
        f"[mixed]loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=9[aout]"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_mp4),
        "-i",
        str(narration_wav),
        "-i",
        str(music_wav),
        "-vf",
        f"ass='{ass_escaped}',setsar=1",
        "-filter_complex",
        audio_filter,
        "-map",
        "0:v:0",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-movflags",
        "+faststart",
        "-shortest",
        str(output_mp4),
    ]
    subprocess.run(cmd, check=True, timeout=240)
    return output_mp4


def render_script_to_video(
    topic_or_script: str,
    output_mp4: Path,
    *,
    llm: LLMClient | None = None,
    settings: VideoSettings | None = None,
    work_dir: Path | None = None,
    max_qc_retries: int = 2,
) -> RenderResult:
    """Run Pipeline A (Script-to-Video) with automated QC and up to 2 retries."""
    cfg = settings or VideoSettings()
    work = work_dir or output_mp4.parent / f".work_{output_mp4.stem}"
    work.mkdir(parents=True, exist_ok=True)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    plan = generate_script_plan(llm, topic_or_script, duration=cfg.duration)
    genre_mood = getattr(cfg, "music_mood", None)
    if genre_mood:
        plan.mood = str(genre_mood)
    genre_card_ratio = getattr(cfg, "max_card_ratio", None)
    log.info("Script plan '%s' (%s, %d scenes)", plan.title, plan.mood, len(plan.scenes))

    # 1. Voiceover synthesis (per scene -> exact durations)
    master_wav, spans = synthesize_scenes(plan.scenes, work / "audio", voice=cfg.voice)
    total_audio_dur = spans[-1][1] if spans else float(cfg.duration)

    # 2. Word-level alignment + ASS captions (skip top ASS TitleCard on brand promos since brand cards render their own header)
    from aico.video.brand_graphics import is_promo_or_brand_topic
    is_brand_promo = cfg.visual_source == "brand" or (
        cfg.visual_source == "auto" and is_promo_or_brand_topic(f"{plan.title} {topic_or_script[:140]}", plan.scenes)
    )
    words = align_words_whisper(master_wav, scenes=plan.scenes, spans=spans)
    ass_path = build_ass_subtitles(
        words,
        work / "captions.ass",
        title="" if (is_brand_promo or str(getattr(cfg, "genre", "") or "") == "business_finance") else plan.title,
        style=cfg.caption_style,
        width=cfg.width,
        height=cfg.height,
        scene_cuts=[e for _, e in spans[:-1]],
    )

    # 3. Ambient royalty-free music bed
    music_wav = generate_ambient_bed(work / "ambient.wav", total_audio_dur + 1.0, mood=plan.mood)

    # 4. Visuals + Render + QC retry loop
    visual_source = cfg.visual_source
    target_lufs = -15.0
    last_qc = QCReport(passed=False, score=0, issues=["not run"])
    credits: list[str] = []

    for attempt in range(1, max_qc_retries + 2):
        credits = acquire_scene_visuals(
            plan.scenes,
            work / f"visuals_a{attempt}",
            source=visual_source,
            mood=plan.mood,
            width=cfg.width,
            height=cfg.height,
            topic=f"{plan.title} | {topic_or_script[:140]}" if plan.title and topic_or_script and plan.title.lower() not in topic_or_script.lower() else (topic_or_script[:140] or plan.title),
            wiki_topic=plan.wiki_topic,
            max_card_ratio=genre_card_ratio,
            stored_brand=getattr(cfg, "stored_brand", None),
            genre=str(getattr(cfg, "genre", "") or ""),
            client_media=getattr(cfg, "client_media", None),
        )
        # Use crisp hard cuts on brand motion-graphics promos to eliminate ghosted double headlines
        has_brand_cards = is_brand_promo or any((s.visual_audit or {}).get("source") == "brand_graphics" for s in plan.scenes)
        xfade_dur = 0.0 if has_brand_cards else (0.22 if len(plan.scenes) > 1 else 0.0)
        clips: list[Path] = []
        clip_durs: list[float] = []
        for idx, scene in enumerate(plan.scenes):
            extra = xfade_dur if idx < len(plan.scenes) - 1 else 0.15
            orig_dur = scene.duration
            scene.duration = round(orig_dur + extra, 3)
            clip_path = _render_scene_clip(
                scene,
                work / f"clip_{attempt}_{scene.index:02d}.mp4",
                width=cfg.width,
                height=cfg.height,
                fps=cfg.fps,
                is_last=(idx == len(plan.scenes) - 1),
            )
            clips.append(clip_path)
            clip_durs.append(scene.duration)
            scene.duration = orig_dur

        joined_mp4 = _concat_with_xfade(clips, clip_durs, work / f"joined_{attempt}.mp4", xfade_dur=xfade_dur)
        _mix_audio_and_burn_captions(
            joined_mp4,
            master_wav,
            music_wav,
            ass_path,
            output_mp4,
            music_volume=cfg.music_volume,
            target_lufs=target_lufs,
        )

        script_text = " ".join(s.narration for s in plan.scenes)
        aligned_text = " ".join(w.word for w in words)
        last_qc = run_qc(
            output_mp4,
            expected_width=cfg.width,
            expected_height=cfg.height,
            min_duration=max(6.0, total_audio_dur * 0.65),
            max_duration=max(95.0, total_audio_dur * 1.4, float(cfg.duration) * 1.5),
            captions_path=ass_path,
            scenes=plan.scenes,
            script_text=script_text,
            title=plan.title,
            hook=plan.hook,
            aligned_transcript=aligned_text,
            verify_subtitles_whisper=False,
        )
        proc_count = sum(1 for c in credits if "procedural" in c.lower())
        last_qc.metrics["real_visuals"] = len(credits) - proc_count
        last_qc.metrics["procedural_visuals"] = proc_count
        credits_json, _ = write_credits_manifest(plan.scenes, output_mp4.parent, title=plan.title)
        qc_json = output_mp4.parent / f"{output_mp4.stem}_qc.json"
        qc_json.write_text(json.dumps(last_qc.to_dict(), indent=2), encoding="utf-8")
        log.info("Render attempt %d: %s", attempt, last_qc.summary_line())
        if last_qc.passed:
            return RenderResult(
                ok=True,
                output_path=output_mp4,
                qc=last_qc,
                attempts=attempt,
                duration=float(last_qc.metrics.get("duration", total_audio_dur)),
                scenes=len(plan.scenes),
                credits=credits,
                script_title=plan.title,
                credits_json_path=credits_json,
                qc_json_path=qc_json,
            )
        # Adjust parameters on retry
        if any("black-frame" in i for i in last_qc.issues):
            visual_source = "procedural"
        if any("loudness" in i for i in last_qc.issues):
            target_lufs = -15.0

    return RenderResult(
        ok=False,
        output_path=output_mp4 if output_mp4.is_file() else None,
        qc=last_qc,
        attempts=max_qc_retries + 1,
        duration=float(last_qc.metrics.get("duration", 0.0)),
        scenes=len(plan.scenes),
        credits=credits,
        script_title=plan.title,
        error="; ".join(list(last_qc.issues) + list(last_qc.creative_issues)),
    )
