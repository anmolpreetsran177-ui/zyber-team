# Zyber System Audit (Phase 1)

**Date:** 2026-12-27  
**Baseline Commit:** `d358798` (backup tag: `backup-before-agency-v1`)  
**Baseline Tests:** 64 passed (local `.venv`), CI green on `main`  
**Budget Constraint:** $0 (free, open-source tools & free API tiers only)

---

## 1. Executive Summary

Zyber already has a working foundation: a SQLite-backed multi-agent orchestrator (`aico/orchestrator.py`), 9 agent classes, a Telegram control bot (`aico/telegram_bot.py`) running via GitHub Actions long-polling, and a $0 video studio (`aico/video/`) using Piper TTS, Wikimedia/Openverse visuals, ASS karaoke captions, FFmpeg rendering, and faster-whisper clipping.

However, the current system is **not commercial-agency ready**. The Mary Celeste Short (Actions run `52060299851`) proved the core flaw: technical QC scored `100/100` while several visuals were semantically off-topic (a satellite island photo, a decorative souvenir box, a modern naval ship in an 1872 story). Beyond video QC, Zyber lacks the 13-role agency delegation model, commercial license enforcement, multi-aspect video formats (16:9 / 9:16 / 1:1), client/project lifecycle tracking, approval gates, and delivery packaging.

---

## 2. Verified Weaknesses (With Code References)

### 2.1 Video Quality Control Is Purely Technical (`aico/video/qc.py`)
- `run_qc()` checks only container/codec metrics: file size, `ffprobe` streams, resolution, pixel aspect ratio, duration, A/V sync drift, EBU R128 LUFS, `silencedetect`, `blackdetect`, and ASS file existence.
- **Missing checks:**
  - Scene-by-scene semantic visual relevance
  - Historical era / anachronism detection
  - Perceptual-hash duplicate image detection
  - Commercial copyright/license verification
  - Subtitle-to-script accuracy (ASR verification against narration)
  - Story continuity and pacing coherence
- **Impact:** A video with completely wrong visuals passes at `100/100`.

### 2.2 Visual Selection Lacks Vision Verification, Era Filtering & Commercial License Safety (`aico/video/visuals.py`)
- `_score_candidate()` scores images strictly by text metadata overlap (`title`, `description`, `categories`). Any photo whose metadata contains a location or noun (e.g., "Azores" satellite map, "Atlantic" modern destroyer, "ship" wooden box) can win without inspecting the actual image pixels.
- **No perceptual hashing:** `used_urls` and `used_titles` prevent exact URL reuse, but identical or cropped versions of the same photograph under different filenames pass undetected.
- **Commercial license bug:** `ALLOWED_WIKIMEDIA_LICENSES = ("public domain", "cc0", "cc by", "cc-by", "pd")` uses substring matching (`any(ok in lic ...)`). This accidentally allows `CC-BY-NC` (Non-Commercial) and `CC-BY-ND` (No Derivatives), which cannot be used in paid client deliverables.
- **No structured credits export:** Credits are plain strings on `Scene.source_credit` with no machine-readable license/author/URL manifest.

### 2.3 Video Pipeline Locked to 9:16 Vertical Shorts (`aico/video/models.py`, `render.py`, `captions.py`)
- `VideoSettings.from_dict()` drops `width` and `height` and clamps `duration` to `[15, 90]` seconds.
- `captions.py` hardcodes `PlayResX: 1080`, `PlayResY: 1920`, and vertical margin offsets.
- `render-video.yml` has no `aspect_ratio` or `format` input.
- **Impact:** Cannot produce 16:9 (`1920x1080`) YouTube long-form/documentary videos, landscape ads, or 1:1 (`1080x1080`) social creatives.

### 2.4 Workforce Incomplete & Missing Explicit Approval Gates (`aico/agents/registry.py`, `routing.py`, `orchestrator.py`)
- Only 9 roles exist: `manager`, `research`, `business`, `content`, `marketing`, `sales`, `automation`, `finance`, `quality`.
- Missing specialized commercial agency roles: `strategist`, `scriptwriter`, `visual_director`, `video_producer`, `editor`, `publisher`, `client_manager`, `analytics`.
- No central approval-gate registry enforcing human sign-off before external messaging, publishing, account access, or financial transactions.

### 2.5 No Client Onboarding, Project Lifecycle, Delivery Packaging, or Reporting (`aico/memory.py`, `telegram_bot.py`)
- SQLite schema has no tables for clients, briefs, projects, revision rounds, approval gates, or campaign performance metrics.
- No delivery packager bundling MP4 + ASS/SRT captions + `credits.json` + `qc_report.json` + publishing schedule.
- No static client dashboard or JSON export for zero-cost GitHub Pages hosting.
- No real-data client performance report generator.

### 2.6 CI Coverage Gap (`.github/workflows/ci.yml`)
- Minimal CI installs only `requirements.txt` (skipping `requirements-video.txt`), so PIL/NumPy visual relevance tests are skipped unless pure-Python fallbacks or video deps are tested.

---

## 3. Prioritized Remediation Plan

1. **Phase 2 (Top Priority — Video Pipeline & Semantic QC):**
   - Implement strict commercial license verification (explicitly rejecting `NC`/`ND`/unknown) + structured `credits.json`/`credits.txt`.
   - Implement perceptual dHash duplicate detection across scenes.
   - Implement historical era & anachronism detector + Gemini Free Vision (`gemini-3.5-flash-lite`) semantic inspector with hard rejection threshold and multi-source retry + tasteful topic-consistent fallback.
   - Upgrade `QCReport` to dual scoring: `technical_score` (0–100) + `creative_score` (0–100) with Whisper subtitle accuracy, story continuity, visual relevance, era check, duplicate check, and license audit. Both must pass.
   - Add multi-format support: `9:16` (`1080x1920`), `16:9` (`1920x1080`), `1:1` (`1080x1080`), and durations up to 300s.
   - Re-render Mary Celeste live on GitHub Actions and inspect extracted frames visually.
2. **Phase 3 (13-Role Workforce & Approval Gates):**
   - Implement all 13 roles in `aico/agents/` and `aico/agents/registry.py`, keeping backwards compatibility with existing role names.
   - Add `aico/approvals.py` enforcing approval gates for money, external communication, account access, and publishing.
3. **Phase 4 (Client System, Packaging, Reporting & Dashboard):**
   - Add `aico/agency/` (client onboarding, brief schema, 9-stage project tracker, revision loop, delivery packager, real-data performance report generator, JSON dashboard exporter) + Telegram commands + GitHub Pages dashboard.
4. **Phase 5 & 6 (Portfolio Demos, Services, Go-To-Market & Docs):**
   - Render 3 live portfolio demos on GitHub Actions, inspect frames, publish static portfolio + dashboard, and complete all documentation.
