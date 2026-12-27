# Zyber Commercial AI Agency — Verified Status & Evidence Ledger

**Updated:** 2026-12-27 (IST)  
**Backup Tags:** `backup-before-agency-v1` (`d358798`), `backup-before-portfolio-polish` (`6d6e452`), `backup-before-qc-polish-v2` (`c961593`)  
**Live Dashboard & Portfolio:** https://anmolpreetsran177-ui.github.io/zyber-team/ (HTTP 200 verified)  
**Budget Spent:** $0.00  
**Unit Tests:** 92/92 passing locally (`pytest -q`); CI green on `main`.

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
| **Demo 1:** Mary Celeste (1872 Historical Mystery) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52078246999 | **100/100 (PASS)** | **98/100 (PASS)** | **98/100 (PASS)** | 43.21s, 18.84 MB, 1080x1920, -15.4 LUFS, 100% script-reconciled subtitle accuracy (WER 0.0, no split numbers), 10/11 Vision-verified scenes, 0 near-black frames, 0 fallbacks, 0 duplicates. Contact sheet verified: wooden barrels &amp; ship cabin dining table replace the earlier dark night shot. |
| **Demo 2:** Apex Coffee Roasters (Fictional Demo Brand Promo) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52079022449 | **100/100 (PASS)** | **86/100 (PASS)** | **86/100 (PASS)** | 38.03s, 7.89 MB, 1080x1920, -15.6 LUFS, 100% script-reconciled captions (WER 0.0, no "POOR"/"POUR" typo), crisp hard cuts (no ghosted transition overlap), 0 repeated or clipped headlines, 0 dHash duplicates. Honestly capped at &lt;=88 for all-graphics promo; Scene 5 honestly flagged for an early CTA card triggered by "grab your glass". |
| **Demo 3:** Public-Domain NASA Interview Vertical Clip | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52079024916 | **100/100 (PASS)** | **100/100 (PASS)** | **100/100 (PASS)** | 28.1s, 12.8 MB, 1080x1920, -15.2 LUFS. Cut from a clean, uncaptioned public-domain NASA HD interview source: crisp single karaoke captions (no double-caption stacking) and no ellipsis truncation. |

*(Earlier rejected runs retained for transparency: Mary Celeste `52064908264` creative 59 FAIL & `52066175152` creative 29 FAIL; Apex Coffee `52065412525` creative 25 FAIL, `52068683128` creative 65 FAIL, `52069796609` creative 72 FAIL — all honestly blocked by Dual QC until fixed.)*

---

## 3. Verified Limitations & Honest Weaknesses Remaining

1. **Promo Live B-Roll Photo Mixing (Demo 2):** In the latest passing run (`52079022449`), Creative QC honestly capped the all-graphics promo at 86/100 (max 88 without live photos) because free Openverse/Wikimedia coffee B-roll was rate-limited on that run (run `52078249641` did mix in a Vision-verified Wikimedia espresso-pour photo). Adding a free **Pexels API** or **Pixabay API** key ($0 free tier) will reliably mix real lifestyle B-roll into every ad. Also, Scene 5's narration ("grab your glass") triggered a mid-video CTA graphic instead of an iced-glass graphic.
2. **Clipper Fallback Titles When LLM Is Rate-Limited (Demo 3):** When free Gemini rate-limits during `clipvideo` moment ranking, the clipper falls back to a content-derived keyword title (e.g., *"Those Chips Soon"*), which is readable and avoids *"..."* truncation but less polished than an LLM-written hook title.
3. **Archival Painting Re-Crops (Demo 1):** Public-domain *Mary Celeste* artwork is finite, so a few non-consecutive scenes still reuse detail crops of approved archival pieces.
4. **16:9 Long-Form Live Render Timing:** `16:9` (`1920x1080`) and durations up to 300s are implemented and unit-tested, but a full 3–5 minute 16:9 live Actions render has not yet been benchmarked end-to-end.
5. **External Actions Strictly Controlled:** Zero outreach messages sent to third parties, zero YouTube/social uploads performed, zero money spent. Final portfolio MP4s delivered only to the owner's own Telegram chat.
