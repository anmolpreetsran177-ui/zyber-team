# Zyber Engineering & Development Plan

**Date:** 2026-12-27 (IST)  
**Baseline Commit:** `ba85a1a` (backup tag: `backup-before-directive-v1`)  
**Budget:** $0.00 (100% FOSS + free-tier public APIs only)  

---

## 1. Repository & System Inspection Summary

### Existing Components That Work
- **Core multi-agent workforce & bus** (`aico/bus.py`, `aico/agents/agency_roles.py`, `aico/approvals.py`): 13 agency roles, approval gates, zero-spend guardrails.
- **Script & scene planning** (`aico/video/scriptgen.py`, `aico/video/models.py`): Structured scene narration, duration budgets, mood, keywords, and Wikipedia topic hints.
- **Voiceover & audio mixing** (`aico/video/tts.py`, `aico/video/audio.py`, `aico/video/render.py`): Piper TTS per-scene synthesis with exact scene spans, FFmpeg `loudnorm` targeting -15 LUFS, ambient music ducking, 9:16 / 1:1 / 16:9 support.
- **Word-level caption alignment** (`aico/video/captions.py`): Script-reconciled Whisper alignment (eliminated ASR typos like "POOR" -> "POUR"), safe ASS wrapping, and font auto-shrinking.
- **Podcast/interview clipper** (`aico/video/clipper.py`): Vertical reframing and single-layer captioning on clean public-domain sources.
- **Archival & brand visual acquisition** (`aico/video/visuals.py`, `aico/video/brand_graphics.py`): Commercial license verification, historical era/anachronism filtering, Wikipedia/Commons Category fetching, Gemini Vision (`gemini-3.5-flash-lite`) verification with rate-limit caching, and Pillow 2x-supersampled brand motion-graphics.
- **GitHub Actions CI & render pipeline** (`.github/workflows/ci.yml`, `render-video.yml`, `telegram-poller.yml`): Automated pytest, headless FFmpeg/Piper/Whisper/OpenCV/Pillow rendering, artifact upload, and Telegram bot polling.

### Components Requiring Modification (Root Causes Found in v3 Demos)
1. **Duplicate visual loophole (`aico/video/visuals.py`, `aico/video/qc.py`, `aico/video/semantic.py`):**
   - `visuals.py` lines 1340–1385 deliberately fell back to `_create_detail_recrop` on already-used photos. In Mary Celeste v3 (`run_52091231813`), **5 of 11 scenes (S5, S6, S7, S8, S11)** were re-crops of earlier images — including a plain-sky corner crop of `George McCord - New York Harbor.jpg` (S6) and a second appearance of Arthur Conan Doyle (S8).
   - `qc.py` line 283 explicitly exempted `is_recrop=True` from `duplicate_source_pairs`, reporting `0` duplicates despite 5 repeated images.
   - `normalize_source_key` only checked exact string equality, missing Wikimedia numbered series such as `Preparation of cold brew coffee 02`, `03`, `06` (3 scenes from the exact same Wikimedia photo series in Apex Coffee v3, `run_52091234737`).
   - Perceptual similarity relied solely on 64-bit dHash (`dist <= 6`), which misses crops, color-matched series shots, and near-duplicate paintings.
2. **Scene accuracy & misattributed people (`aico/video/semantic.py`, `aico/video/visuals.py`):**
   - In Mary Celeste v3, Scene 3 & Scene 8 used `Arthur Conan Doyle by Herbert Rose Barraud 1893.jpg` to illustrate the ship's crew/captain. Arthur Conan Doyle was an *author* who wrote a fictionalized story about the Mary Celeste — not a historical crew member. Neither metadata filtering nor the Gemini Vision prompt distinguished authors/storytellers/biographers from the actual historical participants.
   - When no exact archival image existed for a scene, the pipeline reused an earlier photo via re-crop instead of generating an honest alternative (archival date/fact card, period map/navigation card, or era-appropriate non-misleading visual).
3. **Caption chunking grammar & readability (`aico/video/captions.py`, `aico/video/qc.py`):**
   - `_group_words_into_safe_chunks` splits strictly by word count (`words_per_chunk=3`) and character count, leaving dangling function/auxiliary words at the end of a chunk (e.g., `"ALCOHOL BARRELS WAS"` in Mary Celeste v3).
   - `qc.py` had no caption readability gate (line length, font size, contrast, dangling-grammar chunk check).
4. **QC honesty & mandatory gates (`aico/video/qc.py`, `aico/video/models.py`):**
   - No dedicated `visual_relevance_score` or `duplicate_penalty` breakdown in `QCReport`.
   - No check for near-identical brand headlines (only exact string match), no check for repeated brand illustration templates back-to-back, no scene transition sanity check, and no caption readability check.
   - Scene manifest (`credits.json`) lacked per-scene `start_sec`, `end_sec`, `duration`, and `narration`, making exact per-scene frame auditing harder.

### New Components Required
- **Multi-signal visual similarity detector (`aico/video/similarity.py`):** Combines 64-bit dHash + pHash (DCT), HSV color histogram correlation (NumPy/OpenCV), ORB/feature-match ratio (OpenCV, optional graceful fallback), canonical source-key + Wikimedia series-stem matching (e.g. `preparation of cold brew coffee 02` == `03` == `06`), and crop/sub-image overlap detection.
- **Historical subject vs. author/storyteller guard (`aico/video/semantic.py`):** Deterministic metadata check + strict Gemini Vision prompt rule that rejects portraits of authors, novelists, historians, filmmakers, or later commentators when the scene narration is about the actual historical event/people (unless the narration explicitly mentions that author).
- **Honest archival typographic/date/map card generator (`aico/video/editorial_cards.py`):** Generates high-contrast, period-styled archival fact/date/location cards (parchment/dark editorial aesthetic with era date, key location/stat, and decorative compass/divider) when no accurate, unused, non-misleading photo exists — replacing misleading photos and duplicate re-crops.
- **Grammar-aware caption chunker & readability auditor (`aico/video/captions.py`, `aico/video/qc.py`):** Prevents chunks ending on dangling auxiliaries/prepositions/articles/conjunctions (`WAS`, `WERE`, `THE`, `OF`, `IN`, `AND`, `TO`, `A`, etc.) and validates ASS font size, contrast, line length, and broken chunks in QC.
- **Per-scene manifest & contact sheet exporter (`aico/video/semantic.py`, `aico/video/render.py`):** Enriches `credits.json` with `start_sec`, `end_sec`, `duration`, `narration`, `visual_prompt`, and `headline` so QA can extract exact midpoint frames for every scene.

### Technical Limitations ($0 Free Tier)
- **Gemini Vision free tier (`gemini-3.5-flash-lite`):** Subject to HTTP 429 rate limits; every check must have a strong deterministic fallback so quota exhaustion never allows bad visuals through.
- **Free stock/archival pools (Wikimedia Commons, Wikipedia, Openverse):** Rich for historical/documentary topics, sparse for specific modern consumer brands/products (which require client-supplied footage in Phase 4/Phase 7).
- **Voiceover (Piper TTS):** Clear and free, but less expressive than paid neural voices.
- **GitHub Actions & Telegram:** 50 MB Telegram upload limit; ephemeral runner execution.

### Free Implementation Methods
- **Visual similarity:** `Pillow` + `numpy` + `opencv-python-headless` (all already in `requirements-video.txt`, $0, zero external API calls).
- **Editorial/archival cards:** `Pillow` 2x-supersampled rendering with system Liberation/DejaVu serif & sans fonts ($0).
- **Caption grammar & readability:** Pure Python linguistic heuristics + ASS parser in `qc.py` ($0).
- **Audio/video technical checks:** `ffmpeg` / `ffprobe` (`ebur128`, `blackdetect`, `silencedetect`) ($0).

---

## 2. Phase 1 Detailed Implementation Plan (Immediate Execution)

### 1.1 Eliminate Repetitive Visuals
1. Create `aico/video/similarity.py`:
   - `normalize_series_key(title, url)`: strips trailing sequence numbers, `part N`, `img_NNN`, `DSC_NNN`, dates, and crop suffixes so `Preparation of cold brew coffee 02` and `03` and `06` share series key `preparation of cold brew coffee`.
   - `compute_image_fingerprint(img)`: computes 64-bit dHash, 64-bit DCT pHash, 3D HSV color histogram (normalized), and optional OpenCV ORB descriptors.
   - `compare_fingerprints(fp_a, fp_b)`: flags duplicate/near-duplicate if `dhash_dist <= 10`, OR `phash_dist <= 10`, OR (`dhash_dist <= 16` and `hist_corr >= 0.88`), OR (`orb_good_matches >= 22` and `orb_match_ratio >= 0.28`, which catches crops of the same painting/photo!).
   - `are_headlines_similar(h1, h2)`: catches identical AND near-identical headlines (Jaccard token similarity >= 0.65 or normalized edit/containment match, e.g. `PEAK DAILY FOCUS` vs `DAILY PEAK FOCUS` or `SMALL-BATCH ROAST` vs `SMALL BATCH ROASTING`).
2. Remove the re-crop fallback loophole in `aico/video/visuals.py`:
   - Never reuse an already-used `source_key`, `series_key`, or visually similar image via `_create_detail_recrop`.
   - Enforce `series_key` deduplication in `_is_used` and `_mark_used`.
   - Enforce near-identical headline blocking in `brand_graphics.py` and prevent consecutive identical `illustration_type` cards.
   - When real photos are exhausted for a scene, broaden historical/contextual Wikimedia queries first (e.g. 19th-century ocean maps, ship logbooks, wooden lifeboats, maritime compasses, Gibraltar/Azores engravings), and if still unmatched, generate an honest **archival editorial/date/map card** (`aico/video/editorial_cards.py`) rather than repeating an image.

### 1.2 Improve Scene Accuracy
1. Add `check_subject_attribution(scene, topic, candidate_title, candidate_desc, candidate_categories)` in `aico/video/semantic.py`:
   - Detects when a candidate is a portrait/photo of an **author, novelist, writer, poet, biographer, historian, playwright, filmmaker, or narrator** (including explicit detection of known storytellers like Arthur Conan Doyle, or Wikipedia/Commons categories like `novelists`, `writers`, `authors`, `biographers`, `film directors`).
   - Rejects that portrait unless the scene's narration explicitly mentions that person's name or mentions writing/author/novel/storyteller.
   - Rejects loose/tangential matches (low scene-token alignment + generic unrelated portrait).
2. Strengthen `inspect_image_with_gemini_vision` prompt:
   - Explicitly instruct Vision to distinguish authors/storytellers/later commentators from the actual historical people involved, verify names/locations/dates, and reject sky-only crops or loose matches.
3. Add `aico/video/editorial_cards.py`:
   - Renders clean, honest archival date/fact/location/quote cards (distinct layout per scene, never repeating headlines or layouts) when no accurate photo is available.

### 1.3 Upgrade Quality Control & Honest 0–100 Scoring
1. Upgrade `aico/video/captions.py`:
   - Make `_group_words_into_safe_chunks` grammar-aware: avoid ending a chunk on dangling auxiliaries/articles/prepositions/conjunctions (`was`, `were`, `is`, `are`, `the`, `a`, `an`, `of`, `in`, `on`, `to`, `for`, `and`, `or`, `but`, `with`, `by`, `at`, `from`, `that`, `which`) by shifting the boundary by 1 word when within safe char limits.
   - Add `audit_ass_readability(ass_path, width, height)` checking font size, outline/contrast, max line length, and dangling-grammar chunks.
2. Upgrade `aico/video/qc.py` and `aico/video/models.py`:
   - Add explicit fields/metrics: `visual_relevance_score`, `duplicate_penalty`, `caption_readability_score`, `transition_check_passed`, `audio_sync_score`.
   - Remove the `is_recrop` exemption: ANY duplicate source key, Wikimedia series repeat, re-crop, or visual-similarity match incurs a hard `duplicate_penalty` AND triggers a mandatory gate failure if consecutive or if >0 duplicate pairs exist.
   - Add misattributed-person check in QC (re-verifies each scene's metadata & depicted description against narration).
   - Add transition check (verifies scene durations >= 1.2s, no zero-length or overlapping transitions, and hard cuts used when brand headline cards are present).
   - Add caption readability check (parses ASS file when available).
   - Enforce mandatory gates: a video is approved ONLY when ALL mandatory technical gates (resolution, codec, audio, LUFS, A/V sync, no black frames, no long silences) AND ALL mandatory editorial gates (visual relevance >= 70 avg & no scene < 55, zero duplicate visuals/sources/series, zero duplicate/near-duplicate headlines, zero misattributed people/era mismatches, valid commercial licenses, readable captions without broken chunks) pass.

---

## 3. Roadmap for Phases 2–7 (Planned After Phase 1 Verification)

- **Phase 2 — Professional Visual System:** Dedicated visual workflow presets for Historical Documentary, Crime/Mystery, Educational, Business/Finance, Product Promos (client footage priority), Podcast Clips, Shorts/Reels/TikTok, with unified attribution ledger.
- **Phase 3 — Video Editing Upgrade:** Dynamic camera paths, varied split/PiP/lower-third layouts, stronger opening hook frames and closing CTA cards, richer royalty-free music beds, and automatic 9:16 / 1:1 / 16:9 adaptation.
- **Phase 4 — Client Production System:** Per-client brand kits, content calendars, production queues, revision tracking, approval states, delivery history, and full Telegram client-management commands.
- **Phase 5 — Multi-Platform Expansion:** Platform-specific export profiles, caption/hashtag/description packages for YouTube, Instagram, TikTok, Facebook, and LinkedIn (manual/API-compliant approval flow; no brittle scraping).
- **Phase 6 — Automation & Reliability:** Idempotent job locks, automatic retry & recovery for interrupted GitHub Actions jobs, free-tier quota telemetry, 50 MB Telegram auto-compression/fallback delivery links.
- **Phase 7 — Testing & Benchmarking:** Five end-to-end benchmark videos (Mary Celeste, Crime Mystery, Business/Finance Explainer, Product Ad with real client footage, Podcast-to-Short) with full frame-by-frame before/after comparison.
