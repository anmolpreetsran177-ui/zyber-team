# Zyber Dual-Score Video Quality Control Specification

Implemented in `aico/video/semantic.py`, `aico/video/visuals.py`, and `aico/video/qc.py`.

## Why Dual Scoring Exists
Earlier renders (e.g., Mary Celeste run `52060299851`) scored `100/100` technically while containing off-topic visuals (an island satellite photo, a decorative box, a modern naval ship). Zyber now enforces **two independent scores**:
- `technical_score` (0–100)
- `creative_score` (0–100)
- **Overall score:** `min(technical_score, creative_score)` — a technically perfect video can **never** hide weak or off-topic visuals.
- **Pass rule:** `passed = technical_passed AND creative_passed` (both `>= 75` with zero hard-fail blockers).

---

## 1. Pre-Render Visual Selection Hard Gate (`aico/video/visuals.py` + `semantic.py`)
Before any candidate image is accepted for a scene, it must pass **four** gates:
1. **Commercial License Verification (`verify_commercial_license`):**
   - Explicitly **rejects** `CC-BY-NC`, `CC-BY-ND`, `All Rights Reserved`, `Fair Use`, `Editorial Only`, and unknown licenses.
   - Only accepts commercial-safe licenses: `CC0`, `Public Domain`, `PDM`, `CC-BY`, `CC-BY-SA`, `MIT`, `Apache-2.0`, `BSD`.
2. **Historical Era & Artifact Filter (`detect_story_era`, `check_era_and_artifacts`):**
   - Detects historical years (e.g. `1872`) or cues (`19th century`, `Victorian`, `ghost ship`).
   - Blocks modern anachronisms (`satellite`, `destroyer`, `US Navy`, `warship`, `helicopter`, `skyscraper`, `DDG-51`, etc.) and stock-search artifacts (`decorative box`, `souvenir`, `cookie`, `terracotta`, `plaque`, `grave`, `diagram`, `stamp`).
3. **Perceptual Hash Deduplication (`compute_dhash`, `is_perceptual_duplicate`):**
   - Computes a 64-bit dHash for every accepted image and rejects any candidate within Hamming distance `<= 8` of an earlier scene.
4. **Gemini Free Vision Inspection (`inspect_image_with_gemini_vision`):**
   - Sends a 512px JPEG thumbnail to free-tier `gemini-3.5-flash-lite` with the scene narration, desired visual, topic, and historical era.
   - **Hard reject** if `relevance_score < 65`, `era_match == False`, or `visual_cleanliness < 60`.
   - If all candidates fail across Wikipedia, Wikimedia Commons, and Openverse, Zyber generates a distinct, tasteful mood-matched atmospheric fallback (never a random unrelated photo) and marks `is_fallback=True` so creative QC penalizes it honestly.

---

## 2. Post-Render Technical QC (`aico/video/qc.py`)
- File existence & size bounds (`>= 50 KB`, `<= 50 MB` for Shorts or `<= 200 MB` for long-form)
- Exact resolution match (`1080x1920` for `9:16`, `1920x1080` for `16:9`, `1080x1080` for `1:1`) & square SAR (`1:1`)
- Video + audio stream codecs & sample rate
- Duration within target bounds & A/V sync drift `<= 0.6s`
- EBU R128 loudness in `[-22.0, -10.0] LUFS`
- Zero black-frame segments `>= 0.45s` (`blackdetect`)
- Zero long silences `>= 2.0s` (`silencedetect`)
- Burned-in ASS captions verified non-empty

## 3. Post-Render Creative / Semantic QC (`aico/video/qc.py`)
- Scene-by-scene visual relevance average & minimum (penalizes any scene `< 60` or fallback scenes)
- Historical era mismatch check (hard-fail blocker)
- Commercial license audit across all scenes (hard-fail blocker)
- Perceptual dHash duplicate check across final scene images
- Story continuity check (opening hook, non-empty/non-duplicate narration, pacing, lexical cohesion)
- Subtitle accuracy check (word-level similarity & WER comparing script narration vs aligned/Whisper transcript)
- Exports `credits.json`, `credits.txt`, and `<video>_qc.json` alongside every rendered MP4.

---

## 5. Phase 1 Strict Editorial & Visual Quality Upgrade (2026-12-27)

Implemented in `aico/video/similarity.py`, `aico/video/editorial_cards.py`, `aico/video/semantic.py`, `aico/video/captions.py`, `aico/video/visuals.py`, and `aico/video/qc.py`.

### New Mandatory Gates (Technical Checks Alone Can Never Pass a Video)
- **Multi-Signal Visual Similarity & Zero-Reuse Gate (`aico/video/similarity.py`):**
  - Combines 64-bit dHash, 64-bit DCT pHash, normalized 3D HSV color histogram correlation, and OpenCV ORB feature matching (catches crops/re-crops of the same artwork/photo).
  - Normalizes Wikimedia numbered photo series via `normalize_series_key` (e.g., `Preparation of cold brew coffee 02/03/06` collide on series key `preparation of cold brew coffee`) while preserving 4-digit historical years.
  - **Re-crop loophole eliminated:** `is_recrop=True` is no longer exempted in QC; any source repeat, series repeat, or visual-similarity match incurs `duplicate_penalty` (up to -50 pts) and triggers a mandatory hard fail.
- **Identical & Near-Identical Headline Blocking (`are_headlines_similar`):**
  - Checks all `brand_graphics` and `archival_editorial` card headlines pairwise (normalized token Jaccard >= 0.65 or substring containment) and blocks consecutive identical brand illustration templates.
- **Historical Subject Attribution Guard (`check_subject_attribution`):**
  - Distinguishes authors/novelists/storytellers/historians who later wrote about an event from the actual historical participants (e.g., blocks Arthur Conan Doyle portraits when narrating about the Mary Celeste crew/captain unless the narration explicitly mentions Doyle/authorship).
  - When no accurate, unused photo exists, `aico/video/editorial_cards.py` renders an honest, narration-grounded archival editorial card across 5 distinct themes/layouts rather than repeating or misattributing imagery.
- **Grammar-Aware Caption Chunking & ASS Readability Audit (`audit_ass_readability`):**
  - Prevents caption chunks from ending on dangling auxiliaries/prepositions/articles (fixing v3 regressions such as `"ALCOHOL BARRELS WAS"`).
  - Audits font size, outline contrast, max line length, and dangling-grammar chunks in QC.
- **Honest Breakdown Fields on `QCReport`:**
  - `visual_relevance_score`, `duplicate_penalty`, `caption_readability_score`, `transition_check_passed`, `audio_sync_score`, alongside `technical_score`, `creative_score`, and `score = min(technical_score, creative_score)`.

---

## 4. Phase 2 Mandatory Editorial-Language, Slideshow-Cap & Vessel-Type Gates
Added in `aico/video/grammar.py`, `aico/video/semantic.py`, `aico/video/editorial_cards.py`, `aico/video/brand_graphics.py`, and `aico/video/qc.py`:
1. **Offline Grammar & Article Agreement Gate (`aico/video/grammar.py`):**
   - Zero-cost, offline deterministic rule engine checking `a`/`an` phonetic agreement across narrations, headlines, and joined ASS captions (catches `"A ULTRA POTENT COLD"`).
   - Flags ungrounded commercial hype clichés (`"ultra potent"`, `"magic liquid"`).
2. **Headline Completeness & Telegraph-Mashup Gate:**
   - Rejects clipped narration fragments (`"YET THE VESSEL"`, `"INSIDE THE CARGO"`, `"WHAT ACTUALLY HAPPENED"`) and stopword-stripped imperative mashups (`"ADD SPLASH OAT"`).
3. **Checklist / Benefit-Pill Deduplication Gate:**
   - Hard-fails promo renders if checklist items repeat across cards (`"ZERO HARSH CRASH"` twice) or duplicate their own scene headline.
4. **Documentary Editorial-Card Cap (<=25% target, >35% hard-fail):**
   - Prevents documentaries from becoming text-card slideshows; expands archival sourcing with contextual Wikimedia Commons categories (brigantines, period Atlantic/Azores/Gibraltar maps, barrels, logbooks) and Library of Congress Public Domain prints.
5. **Era & Vessel-Type Specificity Guard:**
   - Blocks late 3/4-masted full-rigged clippers, modern tall-ship festival replicas, 20th-century ocean-liner interiors, museum display cases with printed wall plaques, and modern Flickr boat photos in pre-1920 historical documentaries.

---

## 5. Client-Footage Product Promo QC Gates (Phase 3)
When a project uses `client_footage_video` or `client_footage_photo` scenes (`aico/video/footage.py` + `aico/video/qc.py`):
1. **Real-Footage Share Gate (Mandatory):**
   - Computes `footage_share_time`, `footage_share_scenes`, and `graphics_share_time`.
   - Graphics (CTA cards / brand accents) are capped at **<=30% of screen time**; if `footage_share_time < 0.70`, creative QC hard-fails.
2. **Shot Repeat Gate (Mandatory):**
   - Rejects duplicate `shot_id` values, overlapping `(source_file, start_sec, end_sec)` time windows, and perceptually similar keyframes via `aico/video/similarity.py`.
3. **Ownership & License Gate (Mandatory):**
   - Every footage clip must record `ownership` (`client-supplied` or `client-supplied (stand-in openly licensed)`), `license`, `author`, and `source_notes` in `credits.json` / `credits.txt`.

### Verified Phase 3 Stand-In Client-Footage Demo Results (2026-12-27)
- **Demo 4 (`RoastCraft Specialty Coffee`, stand-in openly licensed Wikimedia Commons coffee clips):**
  - `9:16` (`demo4_product_footage_promo.mp4`, 35.6s, 23.84 MB): **100/100 PASS** (tech 100, creative 100, **87.8% real footage screen time** / 8 of 9 scenes, 12.2% branded CTA card, 0 duplicates).
  - `1:1` (`test_1x1_product_footage_promo.mp4`, 35.6s, 15.63 MB): **100/100 PASS** (87.8% real footage).
  - `16:9` (`test_16x9_product_footage_promo.mp4`, 35.6s, 24.67 MB): **100/100 PASS** (87.8% real footage).
