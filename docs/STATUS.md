# Zyber Commercial AI Agency — Verified Status & Evidence Ledger

**Updated:** 2026-12-27 (IST)  
**Backup Tags:** `backup-before-agency-v1` (`d358798`), `backup-before-portfolio-polish` (`6d6e452`), `backup-before-qc-polish-v2` (`c961593`), `backup-before-qc-polish-v3` (`dfc6f71`), `backup-before-directive-v1` (`ba85a1a`), `backup-before-directive-p2` (`c2b1736`), `backup-before-directive-p3` (`d85bac3`), `backup-before-directive-p4` (`3a6d2bc`)  
**Live Dashboard & Portfolio:** https://anmolpreetsran177-ui.github.io/zyber-team/ (HTTP 200 verified)  
**Budget Spent:** $0.00  
**Unit Tests:** 120/120 passing locally (`pytest -q`); CI green on `main`.

---

## 1. Completed & Verified Features

| Phase | Feature | Code / Docs | Verification Evidence |
|---|---|---|---|
| **Phase 1** | Full system audit with file-referenced weaknesses | `docs/AUDIT.md` | Commit `c35f610` |
| **Phase 2** | Semantic visual QC engine: commercial license verification (blocks NC/ND), 64-bit perceptual dHash + source-title/URL duplicate rejection, historical-era & artifact filter, Wikimedia Commons Category archival fetcher, non-consecutive Ken Burns detail re-crops, Gemini free-tier Vision (`gemini-3.5-flash-lite`) hard gate with 429 backoff & cache | `aico/video/semantic.py`, `aico/video/visuals.py` | Commits `c1b8f48`, `16fa669`, `b2cfbef`; `tests/test_semantic_qc.py`, `tests/test_portfolio_fixes.py` |
| **Phase 2** | Brand / Motion-Graphics visual engine for commercial ads & product promos (4 distinct studio layouts, 2x-supersampled Pillow vector illustrations, honest headline/illustration relevance scoring — never blindly whitelisted; procedural blur fallback hard-failed in promos) | `aico/video/brand_graphics.py`, `aico/video/qc.py` | Commits `b2cfbef`, `4809e07`, `0fe8d72`; `test_brand_graphics_detection_rendering_and_honest_qc` |
| **Phase 2** | Dual-score Technical + Creative QC (`overall = min(tech, creative)`), safe ASS caption wrapping (`WrapStyle: 0`, character budgets, dynamic auto-shrinking), subtitle accuracy (WER/similarity), story continuity, `credits.json`/`credits.txt`/`*_qc.json` exports | `aico/video/qc.py`, `aico/video/captions.py`, `aico/video/models.py`, `aico/video/render.py` | `test_captions_safe_wrapping_and_autoshrink`, `test_dual_qc_fails_technically_perfect_video_with_bad_creative` |
| **Phase 2** | Multi-aspect output formats (`9:16` 1080x1920, `16:9` 1920x1080, `1:1` 1080x1080) + durations up to 300s | `aico/video/models.py`, `aico/video/captions.py`, `.github/workflows/render-video.yml` | `test_multi_aspect_settings_and_ass_subtitles` |
| **Phase 3** | Complete 13-role commercial agency workforce + SQLite Approval Gates (`money`, `external_communication`, `account_access`, `publishing`) | `aico/agents/agency_roles.py`, `aico/approvals.py` | Commit `bb9346b`; `tests/test_agency_workforce.py` |
| **Phase 4** | Client onboarding (`ClientBrief`), 9-stage project lifecycle, revision loop, delivery packager (`DELIVERY_MANIFEST.json`), real-data-only performance report, secret-free dashboard JSON export, Telegram agency commands | `aico/agency/clients.py`, `aico/telegram_bot.py` | Commit `b00bd16`; `tests/test_client_agency.py` |
| **Phase 4–5** | Static Client Dashboard & Commercial Portfolio live on GitHub Pages + full documentation | `docs/index.html`, `docs/dashboard.json`, `docs/*.md` | Live HTTP 200 at https://anmolpreetsran177-ui.github.io/zyber-team/ |

---

## 2. Final Verified Portfolio Renders (3/3 Dual-QC PASS)

| Demo | Final Run URL | Tech QC | Creative QC | Overall | Honest Visual Inspection Notes |
|---|---|---|---|---|---|
| **Demo 1:** Mary Celeste (1872 Historical Mystery) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52091231813 | **100/100 (PASS)** | **97/100 (PASS)** | **97/100 (PASS)** | 41.20s, 17.63 MB, 1080x1920, -15.4 LUFS, 100% script-reconciled captions (WER 0.0), 11/11 Vision-verified scenes, 0 fallbacks, 0 modern interiors, max 1 re-crop per source image. Honest notes: Scene 3/8 still shows Arthur Conan Doyle (accepted by Vision as Mary Celeste lore), and Scene 6's re-crop frames yellow harbor sky without the ship. |
| **Demo 2:** Apex Coffee Roasters (Fictional Demo Brand Promo) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52091234737 | **100/100 (PASS)** | **93/100 (PASS)** | **93/100 (PASS)** | 45.47s, 10.53 MB, 1080x1920, -15.3 LUFS, 100% script-reconciled captions (WER 0.0), 0 creative issues, 4 real Vision-verified cold-brew/workspace B-roll photos mixed with 7 distinct brand motion-graphics cards, 0 repeated headlines, single closing CTA. Honest note: Scenes 2 &amp; 8 are two different angles from the same Wikimedia cold-brew grinder photo series. |
| **Demo 3:** Public-Domain NASA Interview Vertical Clip | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52079024916 | **100/100 (PASS)** | **100/100 (PASS)** | **100/100 (PASS)** | 28.1s, 12.8 MB, 1080x1920, -15.2 LUFS. Cut from a clean, uncaptioned public-domain NASA HD interview source: crisp single karaoke captions (no double-caption stacking) and no ellipsis truncation. |

*(Earlier rejected runs retained for transparency: Mary Celeste `52064908264` creative 59 FAIL & `52066175152` creative 29 FAIL; Apex Coffee `52065412525` creative 25 FAIL, `52068683128` creative 65 FAIL, `52069796609` creative 72 FAIL — all honestly blocked by Dual QC until fixed.)*

---

## 3. Verified Limitations & Honest Weaknesses Remaining

1. **Promo Live B-Roll Variety (Demo 2):** Fixed in commit `33827b3` — run `52091234737` now mixes 4 real Vision-verified commercial-safe Wikimedia coffee & workspace B-roll photos with 7 designed motion-graphics cards (Creative QC 93/100, 0 creative issues, no premature mid-video CTA). Two of the four photos come from the same Wikimedia cold-brew grinder series (`02.jpg` and `03.jpg`); adding a free **Pexels API** or **Pixabay API** key ($0 free tier) would broaden visual variety further.
2. **Clipper Fallback Titles When LLM Is Rate-Limited (Demo 3):** When free Gemini rate-limits during `clipvideo` moment ranking, the clipper falls back to a content-derived keyword title (e.g., *"Those Chips Soon"*), which is readable and avoids *"..."* truncation but less polished than an LLM-written hook title.
3. **Archival Painting Re-Crops & Lore Portraits (Demo 1):** Commit `33827b3` capped re-crops at 1 per source image (max 2 appearances total) and added a Vision-rejection blacklist across scenes, eliminating 3x reuse and modern interiors. In run `52091231813`, 5 scenes still use single non-consecutive re-crops of 6 unique 19th-century images (with Scene 6 framing harbor sky), and Arthur Conan Doyle's portrait passed Vision as Mary Celeste lore on Scene 3/8.
4. **16:9 Long-Form Live Render Timing:** `16:9` (`1920x1080`) and durations up to 300s are implemented and unit-tested, but a full 3–5 minute 16:9 live Actions render has not yet been benchmarked end-to-end.
5. **External Actions Strictly Controlled:** Zero outreach messages sent to third parties, zero YouTube/social uploads performed, zero money spent. Final portfolio MP4s delivered only to the owner's own Telegram chat.

---

## Phase 1 Engineering Directive — Video Quality Upgrade (2026-12-27)

- **Plan:** `docs/DEV_PLAN.md`
- **Backup Tag:** `backup-before-directive-v1` (`ba85a1a`)
- **Automated Tests:** **102/102 passing** (including 7 new regression tests in `tests/test_phase1_video_quality.py`)
- **Before-and-After Honest Benchmark Results (Phase 1 Strict Detectors):**

| Demo | Old v3 QC Score | New Detectors on Old v3 Video | New Phase 1 Render Score | New Run ID | Per-Scene Frame Audit |
|---|---:|---:|---:|---|---|
| **Demo 1: Mary Celeste (1872)** | 97/100 (PASS — missed bugs) | **22/100 FAIL** (5 re-crops, `dup_pen=35`, Arthur Conan Doyle misattribution on S3 & S8) | **97/100 PASS** (tech 100, creative 97, vis_rel 82, dup_pen 0, cap_read 100) | `52103640228` (job 304) | 12/12 unique scenes (7 Vision-verified archival paintings/artifacts + 5 distinct archival editorial cards); 0 repeats, 0 misattributed people, 0 broken captions |
| **Demo 2: Apex Coffee Promo** | 93/100 (PASS — missed bugs) | **FAIL** (3 Wikimedia series repeats `02/03/06`, `dup_pen=35`, consecutive `coffee_beans` S3&S4) | **99/100 PASS** (tech 100, creative 99, vis_rel 84, dup_pen 0, cap_read 100) | `52102987560` (job 303) | 12/12 unique scenes (4 distinct real coffee/workspace photos + 8 distinct brand cards); 0 series repeats, 0 duplicate headlines, 0 consecutive templates, 0 broken captions |
| **Demo 3: NASA Interview Clip** | 100/100 (PASS) | Untouched (clipper path unchanged) | **100/100 PASS** | `52079024916` | Single clean caption layer on public-domain NASA interview |

- **Remaining Honest Limitations:**
  - Free-tier Gemini Vision (`gemini-3.5-flash-lite`) still hits occasional HTTP 429 rate limits; strict fallback (`meta_score >= 84`) now blocks unverified off-topic photos when rate-limited, falling back to honest archival editorial cards instead.
  - Product promos for real paying businesses still need **client-supplied product footage** (Phase 4 / Phase 7) rather than generic stock coffee photos + motion graphics.
  - Piper TTS voiceover is clear and $0, though less expressive than paid neural voices.

---

## Phase 2 Engineering Directive — Editorial Language Gate, Archival Expansion & Editing Polish (2026-12-27)

- **Backup Tag:** `backup-before-directive-p2` (`c2b1736`)
- **Automated Tests:** **107/107 passing locally** (5 new regression tests in `tests/test_phase2_editorial_and_editing.py`), CI green on `main`.
- **Before-and-After Honest Benchmark Results (Phase 2 Strict Grammar, Slideshow Cap & Vessel-Type Gates):**

| Demo | Phase 1 Render (Re-Scored by Phase 2 QC) | Phase 2 Render (Verified by Frame Inspection) | Key Improvements |
|---|---|---|---|
| **Mary Celeste 9:16** | Run `52103640228` — Old QC 97 -> **New QC 38 (FAIL)** (5/12 = 42% cards, fragment titles `INSIDE THE CARGO`, `YET THE VESSEL`, `WHAT ACTUALLY HAPPENED`, late 3-masted clipper) | Run `52107789188` — **98/100 (PASS)** (Tech 100, Creative 98, Editorial Lang 100, Visual Rel 82, 0 duplicates, -15.4 LUFS) | Capped at **3/12 (25%)** varied editorial cards (nautical map, embossed date stamp, dossier) with complete fact titles (`1,701 BARRELS OF ALCOHOL`, `SEAWORTHY AND STOCKED`, `SINGLE LIFEBOAT MISSING`); 9 authentic PD/CC archival visuals (brigantine painting, barrels woodcut, captain's cabin, Atlantic & Gibraltar maps); 0 modern boats/liners/museum displays. |
| **Apex Coffee Promo 9:16** | Run `52102987560` — Old QC 99 -> **New QC 28 (FAIL)** (`'a ultra'`, `ADD SPLASH OAT`, repeated `ZERO HARSH CRASH` & `SMOOTH CLEAN ENERGY` pills) | Run `52106194909` — **98/100 (PASS)** (Tech 100, Creative 98, Editorial Lang 100, Visual Rel 82, 0 duplicates, 0 repeated checklist pills, -15.2 LUFS) | Fixed `a/an` agreement & hype phrases in scriptgen; eliminated `ADD SPLASH OAT`; 100% unique checklist pills across cards; 2 real iced-coffee B-roll photos + 10 distinct motion-graphics cards. |
| **Mary Celeste 16:9 Test** | Not previously rendered | Run `52106199688` — **97/100 (PASS)** (1920x1080, 1/8 editorial card, 7 archival visuals, 0 duplicates, -15.8 LUFS) | Verified full 16:9 landscape layout, nautical-map editorial card, and safe 16:9 caption typography. |
| **Apex Coffee 1:1 Test** | Not previously rendered | Run `52106204288` — **100/100 (PASS)** (1080x1080, 0 duplicates, 0 repeated pills, -15.3 LUFS) | Verified full 1:1 square layout (`SILKY OAT MILK SWIRL`, `BARISTA IN SECONDS`, real iced-coffee B-roll). |

### Directive Phase 3 (Steps 5 & 6) — Client-Footage Product Workflow & Telegram Production Commands (2026-12-27)
- **Client-footage pipeline (`aico/video/footage.py`):** ffprobe ingest, FFmpeg scene detection (auto-skipping intro slates), OpenCV sharpness/exposure/motion/shakiness filtering, perceptual deduplication, Gemini Vision shot matching with 429 fallback, Sobel saliency smart reframing (`9:16`, `1:1`, `16:9`), client brand profile + logo badge + CTA end card (<=30% graphics screen time).
- **QC gates (`aico/video/qc.py`):** mandatory `footage_share_time >= 0.70` (<=30% graphics), shot-ID and overlapping-segment repeat blocking, and `client-supplied` / stand-in license ownership verification.
- **Telegram client workflow (`aico/telegram_bot.py`, `aico/agency/clients.py`):** `/project_script`, `/upload_footage` (enforces 20 MB `getFile` cap), `/project_media`, `/request_video`, `/send_preview` (watermarked low-res PREVIEW, owner chat only), `/request_revision`, `/approve_final` (enforces `aico/approvals.py` gate + >50 MB compression/link fallback), `/delivery_history`.
- **Verified Stand-In Client-Footage Demo (`RoastCraft Specialty Coffee` — using openly licensed Wikimedia Commons coffee clips in place of client footage):**
  - `9:16` (`demo4_product_footage_promo.mp4`): 35.6s, 23.84 MB, **QC 100/100 PASS**, **87.8% real footage** (8/9 scenes), 12.2% CTA card, 0 repeats.
  - `1:1` (`test_1x1_product_footage_promo.mp4`): 35.6s, 15.63 MB, **QC 100/100 PASS**, 87.8% real footage.
  - `16:9` (`test_16x9_product_footage_promo.mp4`): 35.6s, 24.67 MB, **QC 100/100 PASS**, 87.8% real footage.
  - Live watermarked Telegram preview sent to owner chat `5430983955` (`ok: true`, `message_id: 22`, 2.67 MB).

---

## Phase 4 Engineering Directive — Caption/Sharpness Polish, Multi-Platform Exports, Reliability & 5-Video Benchmarks (2026-12-27)

- **Backup Tag:** `backup-before-directive-p4` (`3a6d2bc`)
- **RoastCraft (Demo 4) Frame-Review Fixes:**
  - Upgraded ASS captions in `aico/video/captions.py` to phone-readable size (126px base / 108px min = 5.6–6.6% of 1920p in 9:16; 78px = 7.2% in 1:1; 76px = 7.0% in 16:9), lower-third safe zone (`MarginV=350` in 9:16, `110` in 1:1, `80` in 16:9), dark semi-opaque backdrop box (`BorderStyle=3`), and strict 2-line max.
  - Added mandatory QC caption size, placement, contrast, and max-2-line gates (`audit_ass_readability` + `qc.py`) plus a client-footage sharpness QC gate (`<110.0` hard-fails).
  - Raised footage `min_sharpness` to `110.0` + center-ROI sharpness, rejecting all blurry moka-pot shots and replacing Scene 4 with a crisp 4000×2662 CC0 coffee burr-grinder shot.
  - Fixed `xfade` A/V sync drift in `aico/video/footage.py` and tightened domain-aware best-first shot matching. Re-rendered 9:16, 1:1, and 16:9 (100/100 across all 3; old renders backed up as `*_p3.*`).
- **Multi-Platform Export System (`aico/video/platforms.py`, `docs/PLATFORMS.md`):**
  - Presets, safe zones, character-limit-enforced metadata, and `mp4 + caption.txt + thumbnail.jpg + metadata.json` export bundles for YouTube Shorts, YouTube 16:9, Instagram Reels, TikTok, Facebook Reels, and LinkedIn.
  - Telegram `/platforms` and `/export_platform <project_id> <platform|all> [mp4_path]` commands (strictly approval-gated; manual upload bundles for non-YouTube platforms; no unofficial automation).
- **Reliability (`aico/video/reliability.py`, `aico/video/jobs.py`, `.github/workflows/render-video.yml`):**
  - Exponential backoff retries, `job_id` concurrency group + idempotency deduplication, persistent `data` cache in `render-video.yml`, interrupted-job recovery, free-tier Gemini 429 & Actions minutes monitor (`/usage`), user-friendly error translator with secret redaction, and Telegram 50 MB auto-compression with GitHub Actions artifact URL fallback.
- **5-Video Benchmark Suite (`docs/BENCHMARKS.md`):**
  - Added **Demo 5: 1962 Alcatraz Escape** crime-mystery documentary (100/100, 9 FBI/Wikimedia PD/CC archival photos) and **Demo 6: Compound Interest Explainer** (98/100, 8 code-generated Pillow charts, 0 AI images), and compiled full before/after benchmark table for all 5 videos.
- **Tests:** 120/120 passing (`pytest -q`). Zero published, zero spent.

## Phase 5 Directive Fixes (backup tag `backup-before-directive-p5`, previous outputs kept as `*_p4.*`)
- **Duplicate captions:** root cause was the karaoke segment end `max(start + 0.04, next.start - 0.01)` plus a minimum-duration floor, so very short words (e.g. "a" in "ADD A TOUCH") overlapped the next event and libass drew the same caption twice, stacked. Segments now end exactly at the next word start, and `_prevent_caption_event_overlaps` clamps any remaining overlap. New mandatory `duplicate_caption_gate` fails on identical lines inside one event or caption events visible at the same time.
- **Narration/shot conflicts:** `detect_narration_shot_conflicts` compares narration domain terms with shot metadata. Replaying the previous RoastCraft credits flags S4 ("stovetop" over grinder) and S8 ("farm" over cup); each conflict lowers visual relevance by 18 and hard-fails. S4/S8 narration rewritten to match the shots; current render reports 0 conflicts.
- **CTA button:** the end-card button was forced down to >=68% of frame height, under the burned captions in 9:16, 1:1 and 16:9. It is now clamped above the caption band; the 1:1 card uses a smaller logo/headline and higher start so the button stays below the subline.
- **Genre presets (Phase 2):** `aico/video/genres.py` defines historical_doc, crime_mystery, educational, business_finance, product_promo, podcast_clip (source priority, card cap, pacing, music mood/volume, caption style). Select with `video-make --genre`, `render-video.yml` input `genre` or `kind=<genre>`, and Telegram `/makevideo genre:<name> <topic>`; `/genres` lists them. Card cap and music mood are applied in the renderer. Defaults are unchanged when no genre is given.
- **Client branding + calendar (Phase 4):** `/brand <client_id> [field=value]` reads/updates `client_brand_profiles`. `aico/agency/calendar.py` adds `content_calendar` (project, date, title, platform, genre, status). `/calendar`, `/calendar add ...`, `/calendar status ...`. Marking an entry `delivered` is refused until the project has a recorded approved delivery.
- **Tests:** 128/128 passing locally.
