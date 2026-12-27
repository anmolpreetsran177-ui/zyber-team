# Zyber Phase 7 — Five-Video Production Benchmark Suite

**Updated:** 2026-12-27 (IST)  
**Budget:** $0.00 (100% FOSS + free-tier APIs; nothing published, nothing spent)  
**Verification Method:** Automated Dual Technical + Creative QC **plus** manual frame-by-frame inspection of per-scene contact sheets.

---

## 1. Five-Video Benchmark Table (Current Verified Renders)

| # | Benchmark Video | Format & Render | Overall QC (Tech / Creative) | Visual Relevance | Repeated Shots | Caption Accuracy & Readability | Voiceover Quality Notes | Audio LUFS | Transitions | Licensing Completeness | Render Quality & Size |
|---|---|---|---|---:|---:|---|---|---:|---|---|---|
| **1** | **Mary Celeste** (1872 Historical Mystery) — `demo1_mary_celeste.mp4` | 9:16 (1080×1920), 55.1s, 30 fps | **98/100** (100 / 98) | 82/100 (9 archival images + 3 capped text cards; 19th-c. sailing vessels; Conan Doyle removed) | **0** (dup penalty 0) | 100% script-reconciled; 0 dangling chunks; CapRead 100/100 | Piper `en_US-ryan-medium`: clear, intelligible, slightly synthetic cadence | **-15.4** | Smooth FFmpeg `xfade` (0.22s), 0 black frames | **100%** (PD / CC0 / CC-BY saved in `credits.json`) | Crisp 1080×1920 H.264, 17.6 MB |
| **2** | **1962 Alcatraz Escape** (Crime-Mystery Documentary) — `demo5_crime_mystery.mp4` | 9:16 (1080×1920), 53.6s, 30 fps | **100/100** (100 / 100) | **96/100** (9/9 authentic FBI & Wikimedia archival photos: March 1962 island, dining hall, John Anglin mugshot, widened cell vent, FBI dummy head, utility corridor, Angel Island, uncropped FBI Wanted poster, cellblock) | **0** (dup penalty 0) | 100% script-reconciled; phone-readable **108px (5.6% eff / 126px base 6.6%)** lower-third dark-box karaoke, max 2 lines; CapRead 100/100 | Piper `en_US-ryan-medium`: clear pacing, accurate dates & names, subtle mystery bed | **-15.3** | Smooth FFmpeg `xfade` (0.22s, padded for exact A/V sync), 0 black frames | **100%** (PD / FBI / CC0 / CC-BY / CC-BY-SA in `demo5_crime_mystery_credits.json`) | Crisp 1080×1920 H.264, 17.86 MB |
| **3** | **Compound Interest Explainer** (Business & Finance) — `demo6_finance_explainer.mp4` | 9:16 (1080×1920), 50.6s, 30 fps | **98/100** (100 / 98) | 83/100 (8/8 bespoke code-generated Pillow charts: hero stat, exponential vs linear curve, age 25 vs 35 bars, 86% growth breakdown, Rule of 72, decade snowball, inflation erosion, 3 rules; **0 AI images**) | **0** (dup penalty 0; 8 unique chart layouts) | 100% script-reconciled; phone-readable **112px (5.8% eff / 126px base 6.6%)** lower-third dark-box karaoke, zero chart overlap; CapRead 100/100 | Piper `en_US-ryan-medium`: clean numeric pronunciation ($200 -> $698,202 verified math) | **-15.1** | Crisp hard cuts (`xfade=0.0s`) so chart axes never ghost | **100%** (Original CC0 code-generated charts in `demo6_finance_explainer_credits.json`) | Razor-sharp 1080×1920 H.264, 6.33 MB |
| **4** | **RoastCraft Specialty Coffee** (Client-Footage Product Promo, Stand-In Demo) — `demo4_product_footage_promo.mp4` (+ 1:1 & 16:9) | 9:16, 1:1, 16:9 (37.8s, 30 fps) | **100/100** across all 3 aspects (100 / 100) | **91/100** (88.1% real footage across 8 unique source assets + 11.9% branded CTA card; blurry moka pot rejected by 110.0 sharpness gate & replaced with crisp CC0 burr grinder) | **0** (dup penalty 0; 8 distinct source files) | 100% script-reconciled; phone-readable **108px–126px (5.6–6.6%)** in 9:16, **78px (7.2%)** in 1:1, **76px (7.0%)** in 16:9; lower-third safe zone, zero CTA overlap | Piper `en_US-ryan-medium`: upbeat, exact scene-to-line A/V sync after xfade padding fix | **-15.5** | Smooth FFmpeg `xfade` (0.25s, padded for zero drift), 0 black frames | **100%** (CC0 / PD / CC-BY / CC-BY-SA stand-in notice in `demo4_product_footage_promo_credits.json`) | Crisp H.264: 26.43 MB (9:16), 16.97 MB (1:1), 27.58 MB (16:9) |
| **5** | **NASA Public-Domain Interview Clip** (Podcast-to-Short) — `demo3_podcast_clip.mp4` | 9:16 (1080×1920), 28.1s, 30 fps | **100/100** (100 / 100) | Clean single talking-head public-domain NASA interview (no burned-in source captions) | **0** (single continuous speaker clip) | Clean single-layer karaoke captions, no double-caption stacking, no ellipsis truncation | Original human NASA speaker audio (natural human voice) | **-15.1** | Continuous single-clip cut with clean fade | **100%** (NASA Public Domain) | Crisp 1080×1920 H.264, 12.82 MB |

---

## 2. Before-vs-After Comparisons (Earlier Versions vs Current)

| Benchmark | Earlier Version | Earlier Score & Visual Issues | Current Version | Key Improvements Verified by Frame Inspection |
|---|---|---|---|---|
| **Demo 1: Mary Celeste** | `_v3` (97) -> `_p1` (97, rescored 38 by P2 QC) | `_v3`: repeated portraits, Arthur Conan Doyle lore portrait, dangling caption `"ALCOHOL BARRELS WAS"`. `_p1`: 5/12 scenes were text cards (slideshow feel), fragment titles. | **Current: 98/100** | 9 real archival images + only 3 text cards (<=25% cap), Conan Doyle blocked, natural phrase caption breaks, grammar check enforced. |
| **Demo 4: RoastCraft Product Promo** | `_p3` (100 — before caption/sharpness gates) | Tiny ~3.3% captions (64px on 1920p), blurry moka-pot shot on Scene 4 (`sharp=46–82`), `xfade` drift caused `"freshly ground beans"` / `"pull a velvety"` to play over wrong shots, 1:1 CTA caption overlap. | **Current: 100/100** (under strict new gates) | Phone-readable 6–7% lower-third dark-box captions across 9:16/1:1/16:9, sharpness gate (`>=110.0`) rejected all 4 blurry moka-pot clips & replaced S4 with crisp 4K CC0 burr grinder, exact xfade A/V sync, zero CTA overlap. |
| **Demo 3: Podcast Clip** | `_v3` (pre-NASA source) | Earlier source video had captions already burned in (double-caption stacking). | **Current: 100/100** | Clean uncaptioned NASA public-domain interview with single crisp karaoke caption layer. |
| **Demo 5 & Demo 6** | *Not previously built* | Missing from benchmark suite. | **100/100** (Crime) & **98/100** (Finance) | Added verified 1962 Alcatraz Escape crime documentary (9 FBI/Wikimedia archival photos) and Compound Interest explainer (8 code-generated Pillow charts, 0 AI images). |

## 3. Phase 5 re-inspection (after owner review found QC misses)

| Video | Previous (`*_p4`) flaw found by manual review | Current result (manual frame inspection) | QC now |
|---|---|---|---|
| Demo 4 RoastCraft, all 3 aspects | S7 caption "ADD A TOUCH" drawn twice, stacked; S4 "PRECISION STOVETOP" over burr grinder; S8 "FROM FARM HARVEST" over latte cup; CTA button covered by captions | S7 single caption across sampled frames; S4 says "FRESHLY GROUND BEANS" over the grinder; S8 says "SETTLE IN WITH YOUR MORNING MUG" over the latte; CTA button clear of captions in 9:16, 1:1, 16:9 | 100/100, duplicate-caption gate pass, 0 narration/shot conflicts |
| Demo 5 Alcatraz | Archival stills small inside blurred frame | Stills fill full width; 7 of 9 fill ~66% of frame height, corridor 97%, cellblock 85%; lower third left for captions | 100/100 |
| Demo 6 Finance | Chart titles/labels too small for phones | Titles 80px (4.17% of height), smallest label 48px (2.5%) | 98/100, graphic-text gate pass (min title 4.17%, min label 2.5%) |

Remaining visual notes: Demo 5 landscape stills (island, Angel Island) still leave a dark band under the photo because the photo is anchored above the captions; Demo 6 chart 8 step descriptions are grey and at the 2.5% minimum, so they are the least prominent text; Demo 4 uses openly licensed stand-in footage, not real client footage.
