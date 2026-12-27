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
