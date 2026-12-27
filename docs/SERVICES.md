# Zyber Commercial Service Packages & Delivery Standards

All packages are engineered for repeatable execution on Zyber's $0 open-source production stack (Piper TTS, faster-whisper, OpenCV, FFmpeg, Wikimedia/Openverse commercial-safe media, Gemini free-tier Vision & LLM). Every external publish or client message requires explicit owner approval.

---

## 1. Shorts, Reels & TikTok (9:16 Vertical)
- **Pricing:** Free Trial (1 sample clip) | Starter: **$25 / 5 videos** | Growth: **$49 / 10 videos**
- **Format:** `1080x1920`, 30 fps, H.264/AAC, 25–60s
- **Workflow:** Brief -> Researcher -> Scriptwriter (3s hook) -> Visual Director (era + commercial license + Vision check) -> Video Producer -> Editor -> Dual Technical+Creative QC -> Delivery Bundle -> Approval Gate
- **Measurable Delivery Standards:**
  - Technical QC >= 75/100 (exact `1080x1920`, loudness `[-22, -10] LUFS`, A/V sync drift `<= 0.6s`, zero black segments `>= 0.45s`, zero long silences `>= 2.0s`)
  - Creative QC >= 75/100 (Vision-verified visual relevance, zero era mismatches, zero perceptual duplicate frames, 100% commercial-safe licenses in `credits.json`, subtitle accuracy >= 75%)
  - Turnaround: 24–48 hours | Includes 1 revision round

## 2. YouTube Long-Form & Documentary (16:9 Landscape)
- **Pricing:** **$75 / video** (up to 5 minutes; custom quote for longer)
- **Format:** `1920x1080`, 30 fps, H.264/AAC, 90–300s
- **Workflow:** Brief -> Researcher (Wikipedia/web sources) -> Strategist -> Scriptwriter -> Visual Director (historical era guardrails + archival media) -> Video Producer -> Editor -> Dual QC -> Delivery Bundle
- **Measurable Delivery Standards:**
  - Technical QC >= 75/100 (`1920x1080`, responsive 16:9 captions, normalized narration + ducked ambient bed)
  - Creative QC >= 75/100 (historical era check passed, full source attribution in `credits.json` & `credits.txt`, story continuity >= 80/100)
  - Turnaround: 48–72 hours | Includes 2 revision rounds
  - *Current infrastructure limit:* GitHub Actions free runner timeout is 30 min; videos up to ~5 minutes render reliably on CPU. Longer documentaries require chunked rendering.

## 3. Business Advertisements & Product Promos
- **Pricing:** **$49 / 2 ad creatives** (2 hook variations for A/B testing)
- **Format:** `9:16` (`1080x1920`), `1:1` (`1080x1080`), or `16:9` (`1920x1080`), 20–45s
- **Workflow:** Client Brief -> Strategist (pain point + offer angle) -> Scriptwriter (2 hook variants + honest CTA) -> Visual Director (commercial-safe visuals only, zero NC/ND) -> Video Producer -> Dual QC -> Delivery Bundle
- **Measurable Delivery Standards:**
  - Strict commercial-safe license verification (`CC0`, `PD`, `CC-BY`, `CC-BY-SA` only; `NC`/`ND` hard-rejected)
  - Clear CTA in final 5 seconds, brand-accurate claims only (no fabricated testimonials or guarantees)
  - Turnaround: 24–48 hours | Includes 2 revision rounds

## 4. Podcast Clipping (Long-Video-to-Shorts)
- **Pricing:** Free Trial (1 clip) | **$25 / 5 clips** | **$49 / 10 clips** | **$119 / month (24 clips)**
- **Format:** `1080x1920`, 25–60s extracted from client's long-form video/podcast
- **Workflow:** Source ingest -> faster-whisper transcription -> Hook moment selection -> OpenCV face-centered vertical crop -> Wrapped ASS title card + karaoke captions -> Technical QC -> Delivery Bundle
- **Measurable Delivery Standards:**
  - Speaker face centered without awkward cuts, wrapped 2-line title card (never clipped off-screen), loudness normalized to `-15 LUFS`
  - Turnaround: 24–48 hours per batch | Includes 1 revision round per batch

## 5. Client-Specific Branded Content
- **Pricing:** **$99 / 6 branded assets** (mix of educational Shorts, explainers, and quote/story reels)
- **Format:** Multi-aspect (`9:16`, `1:1`, `16:9`) matched to client's tone and platforms
- **Workflow:** Client onboarding via `ClientBrief` -> Custom content pillars -> Batch script approval -> Production -> Dual QC -> Delivery packaging with `DELIVERY_MANIFEST.json`
- **Measurable Delivery Standards:**
  - Consistent voice, caption style, and tone across all 6 assets; full revision log tracked in SQLite

## 6. Social Media Management (Ops & Reporting — Approval-Gated)
- **Pricing:** **$149 / month** (12 videos + platform metadata packages + publishing schedule + monthly real-data performance report)
- **Workflow:** Monthly content strategy -> Batch production -> Publisher prepares titles, descriptions, hashtags, and IST/EST posting calendar -> Owner/client approves each publish gate -> Analytics Agent generates monthly report strictly from real exported platform metrics
- **Measurable Delivery Standards:**
  - Zero unauthorized posting (every upload sits behind an explicit `publishing` approval gate)
  - 100% honest reporting (no fabricated views/CTR/ROI; missing data flagged explicitly)
