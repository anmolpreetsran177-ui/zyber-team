# Zyber Commercial AI Agency — Verified Status & Evidence Ledger

**Updated:** 2026-12-27 (IST)  
**Backup Tags:** `backup-before-agency-v1` (`d358798`), `backup-before-portfolio-polish` (`6d6e452`)  
**Live Dashboard & Portfolio:** https://anmolpreetsran177-ui.github.io/zyber-team/ (HTTP 200 verified)  
**Budget Spent:** $0.00  
**Unit Tests:** 89/89 passing locally (`pytest -q`); CI green on `main`.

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
| **Demo 1:** Mary Celeste (1872 Historical Mystery) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52068678361 | **100/100 (PASS)** | **97/100 (PASS)** | **97/100 (PASS)** | 42.82s, 15.32 MB, 1080x1920, -15.4 LUFS, 93% subtitle accuracy (WER 0.088), 9/11 Vision-verified scenes, 0 fallbacks, 0 duplicates. Contact sheet verified: authentic 19th-century sailing ship paintings, the 1861 *Mary Celeste* painting, Captain Benjamin Briggs's Peabody Essex Museum lap desk, wooden tall ship, and non-consecutive Ken Burns detail re-crops. Captions wrap cleanly with zero edge clipping. |
| **Demo 2:** Apex Coffee Roasters (Fictional Demo Brand Promo) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52070503690 | **100/100 (PASS)** | **100/100 (PASS)** | **100/100 (PASS)** | 44.98s, 10.05 MB, 1080x1920, -15.4 LUFS, 97% subtitle accuracy (WER 0.037), 0 fallbacks, 0 duplicates. Contact sheet verified: cohesive luxury espresso/cream/caramel brand identity, custom cold brew bottle, 30s stopwatch, iced coffee glass, stacked benefit cards, roasted coffee beans emblem, and CTA end card; zero TitleCard overlap and zero clipped captions. |
| **Demo 3:** Public-Domain Podcast Vertical Clip | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52065415942 | **100/100 (PASS)** | **100/100 (PASS)** | **100/100 (PASS)** | 28.1s, 1080x1920, -15.3 LUFS. Wrapped 2-line title card fits cleanly (no cutoff), face centered cleanly. |

*(Earlier rejected runs retained for transparency: Mary Celeste `52064908264` creative 59 FAIL & `52066175152` creative 29 FAIL; Apex Coffee `52065412525` creative 25 FAIL, `52068683128` creative 65 FAIL, `52069796609` creative 72 FAIL — all honestly blocked by Dual QC until fixed.)*

---

## 3. Verified Limitations & Honest Weaknesses Remaining

1. **Promo Live B-Roll Photo Mixing (Demo 2):** In the final passing run (`52070503690`), all 10 scenes rendered as crisp Brand Motion-Graphics because free Openverse/Wikimedia commercial coffee photos were either rate-limited or rejected by strict relevance checks (an earlier run `52069796609` did mix in 3 real coffee/workspace photos). Adding a free **Pexels API** or **Pixabay API** key ($0 free tier, commercial-safe license) will reliably mix real lifestyle B-roll photography into every commercial ad.
2. **Minor Whisper ASR & Auto-Headline Artifacts:** On Demo 2, faster-whisper `tiny.en` transcribed *"pour"* as *"POOR"* in one caption, and auto-extracted 2–3 word brand headlines occasionally produce slightly clipped phrases (e.g., *"BREWING EQUIPMENT"*, *"LOCK ABSOLUTE PEAK"*). On Demo 1, several later scenes rely on Ken Burns detail re-crops of approved archival paintings (visually cohesive, though fewer unique archival artworks than a paid stock library).
3. **Demo 3 Source Sample Double Captions:** The public-domain podcast test clip already contained burned-in captions in the raw source video, causing stacked captions; real client episodes use raw uncaptioned footage.
4. **16:9 Long-Form Live Render Timing:** `16:9` (`1920x1080`) and durations up to 300s are implemented and unit-tested, but a full 3–5 minute 16:9 live Actions render has not yet been benchmarked end-to-end.
5. **External Actions Strictly Controlled:** Zero outreach messages sent to third parties, zero YouTube/social uploads performed, zero money spent. Final portfolio MP4s delivered only to the owner's own Telegram chat.
