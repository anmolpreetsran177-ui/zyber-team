# Zyber AI Video Production Studio ($0 FOSS Architecture)

## Tool Selection & License Audit

| Project / Tool | License | Selected? | Notes |
|---|---|---|---|
| **FFmpeg 7.x** | LGPL/GPL CLI | **Yes** | Primary 1080x1920 H.264/AAC renderer, Ken Burns (`zoompan`), `xfade` transitions, ASS caption burn-in, `loudnorm`, and QC (`ffprobe`, `ebur128`, `blackdetect`, `silencedetect`). |
| **Piper TTS (`piper-tts`)** | MIT | **Yes** | Fast local ONNX CPU neural narration (`en_US-ryan-medium`, `en_US-lessac-medium`, `en_GB-alba-medium`). Zero paid APIs. |
| **faster-whisper** | MIT | **Yes** | INT8 CPU CTranslate2 transcription with accurate word-level timestamps for karaoke captions & Long-Video-to-Shorts. |
| **Pillow + numpy + OpenCV** | HPND / BSD / Apache-2.0 | **Yes** | Aspect-preserving 9:16 framing, cinematic grading, procedural ambient music bed (CC0), procedural fallback scenes, and Haar-cascade face-aware vertical cropping (Python 3.12 & 3.13 compatible). |
| **yt-dlp** | Unlicense | **Yes (optional)** | Downloads permitted URLs in Pipeline B (fails gracefully if YouTube blocks datacenter IPs). |
| **artbyjazi/autoclip** | MIT | Reference only | Inspired Pipeline B (Whisper -> LLM highlight ranking -> speaker crop -> ASS captions). Not installed directly because MediaPipe lacks Python 3.13 wheels and it bundles a full web stack. |
| **tylkokcr/ShortPulse** | MIT | Reference only | Validated the Piper + faster-whisper + FFmpeg ASS karaoke CPU pipeline. Not installed directly because it is a 122 MB Docker web app requiring GPU for local SDXL/LTX-Video. |
| **Anil-matcha/AI-Youtube-Shorts-Generator** | MIT | Not selected | Defaults to paid MuAPI / OpenAI APIs. |
| **alhazacod/clipforge** | GPL-3.0 | Not selected | Copyleft GPL-3.0 license and minimal maintenance. |
| **MoviePy** | MIT | Not selected | Slower wrapper over FFmpeg with v1/v2 API churn; direct FFmpeg filtergraphs are faster and more reliable. |
| **Remotion** | Custom (paid for companies >3) | Not selected | Requires Node.js + headless Chromium (heavy for CPU runners) and commercial license above 3 people. |

## Free ($0) Hosting & Execution Architecture

- **Control plane:** `.github/workflows/telegram-poller.yml` runs on GitHub Actions `ubuntu-latest` (free unlimited minutes for public repos) with SQLite shared memory cached via `actions/cache`.
- **Render plane:** `.github/workflows/render-video.yml` runs on GitHub Actions `ubuntu-latest` (4 vCPU, 16 GB RAM, ~14 GB free disk, 6h job limit). When you send `/makevideo` or `/clipvideo`, the poller enqueues the job and dispatches `render-video.yml` via `workflow_dispatch`.
- **Delivery:** `render-video.yml` runs QC (up to 2 automatic retries), sends the MP4 directly to your Telegram via `sendVideo` (<=50 MB), and uploads it as a GitHub Actions Artifact (14-day retention). MP4s are never committed to git and never published to YouTube without your approval.

## Telegram Commands

- `/makevideo <topic or script> [45s]` — Script-to-Video 1080x1920 MP4
- `/clipvideo <url>` — Long-Video-to-Shorts (or upload a video <=20 MB with caption `/clipvideo`)
- `/video_status` — Latest video job status & QC summary
- `/video_queue` — Last 10 video jobs
- `/video_settings [key value]` — View or update `voice`, `duration`, `caption_style`, `visual_source`, `music_volume`

## Honest Limitations

- **Telegram limits:** Bot file downloads (`getFile`) are capped at **20 MB**; bot video sends (`sendVideo`) are capped at **50 MB**. Larger sources must be passed as direct URLs.
- **YouTube datacenter blocks:** `yt-dlp` on GitHub Actions IPs is frequently blocked by YouTube bot checks; direct MP4 URLs, Wikimedia/Archive.org videos, or <=20 MB Telegram uploads work reliably.
- **Cold-start render time:** First render on a fresh Actions cache takes ~2–3 min (downloads Piper ~60 MB voice + Whisper `tiny.en` ~75 MB); cached runs take ~1–2 min.
- **Visuals:** Pollinations.ai is free and keyless, so occasional rate limits fall back to Wikimedia Commons (Public Domain/CC0/CC-BY) or procedural dark-cinematic backdrops.
