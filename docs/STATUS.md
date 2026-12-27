# Zyber Commercial AI Agency — Verified Status & Evidence Ledger

**Updated:** 2026-12-27 (IST)  
**Backup Tag:** `backup-before-agency-v1` (pointing to pre-agency commit `d358798`)  
**Live Dashboard & Portfolio:** https://anmolpreetsran177-ui.github.io/zyber-team/ (HTTP 200 verified)  
**Budget Spent:** $0.00

---

## 1. Completed & Verified Features

| Phase | Feature | Code / Docs | Verification Evidence |
|---|---|---|---|
| **Phase 1** | Full system audit with file-referenced weaknesses | `docs/AUDIT.md` | Commit `c35f610` |
| **Phase 2** | Semantic visual QC engine: commercial license verification (blocks NC/ND), 64-bit perceptual dHash duplicate rejection, historical-era & artifact filter, Gemini free-tier Vision (`gemini-3.5-flash-lite`) hard gate with 429 backoff | `aico/video/semantic.py`, `aico/video/visuals.py` | Commit `c1b8f48`, `16fa669`; `tests/test_semantic_qc.py` (7/7 passed); CI run `52064907223` (green) |
| **Phase 2** | Dual-score Technical + Creative QC (`overall = min(tech, creative)`), subtitle accuracy (WER/similarity), story continuity, `credits.json`/`credits.txt`/`*_qc.json` exports | `aico/video/qc.py`, `aico/video/models.py`, `aico/video/render.py` | `test_dual_qc_fails_technically_perfect_video_with_bad_creative` proves 100/100 technical video fails when creative QC fails |
| **Phase 2** | Multi-aspect output formats (`9:16` 1080x1920, `16:9` 1920x1080, `1:1` 1080x1080) + responsive ASS captions + durations up to 300s | `aico/video/models.py`, `aico/video/captions.py`, `.github/workflows/render-video.yml` | `test_multi_aspect_settings_and_ass_subtitles` |
| **Phase 3** | Complete 13-role commercial agency workforce + backwards-compatible legacy roles | `aico/agents/agency_roles.py`, `aico/agents/registry.py`, `aico/bus.py`, `aico/routing.py` | Commit `bb9346b`; `tests/test_agency_workforce.py` (4/4 passed); CI run `52065165986` (green) |
| **Phase 3** | SQLite Approval Gates (`money`, `external_communication`, `account_access`, `publishing`) | `aico/approvals.py` | `test_approval_gates_block_until_explicit_owner_approval` |
| **Phase 4** | Client onboarding (`ClientBrief`), 9-stage project lifecycle, revision loop, delivery packager (`DELIVERY_MANIFEST.json`), real-data-only performance report, secret-free dashboard JSON export, Telegram agency commands (`/client_new`, `/projects`, `/project_status`, `/approvals`, `/approve`, `/reject`) | `aico/agency/clients.py`, `aico/telegram_bot.py` | Commit `b00bd16`; `tests/test_client_agency.py` (2/2 passed); CI run `52065411752` (green) |
| **Phase 4–5** | Static Client Dashboard & Commercial Portfolio live on GitHub Pages | `docs/index.html`, `docs/dashboard.json` | Live HTTP 200 at https://anmolpreetsran177-ui.github.io/zyber-team/ |
| **Phase 5–6** | Complete agency documentation | `docs/ARCHITECTURE.md`, `docs/AGENTS.md`, `docs/QC.md`, `docs/CLIENTS.md`, `docs/SERVICES.md`, `docs/GO_TO_MARKET.md`, `docs/ROADMAP.md`, `docs/STATUS.md` | Committed on `main` |

---

## 2. Live GitHub Actions Demo Renders & Honest Visual Audit

| Demo | Run URL | Technical QC | Creative QC | Honest Visual Inspection Notes |
|---|---|---|---|---|
| **Demo 1a:** Mary Celeste (1872 Historical Mystery) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52064908264 | **100/100 (PASS)** | **59/100 (FAIL — honestly caught!)** | Gemini Vision caught & rejected museum display boxes, ship models, and harbor clutter. After ~20 Vision calls across retries, Gemini free-tier hit 429 RPM limit, allowing 2 off-topic Wikimedia photos (ruined cabin, beach lifeguard) on attempt 3 — and Dual QC correctly FAILED the video instead of rubber-stamping 100/100. Fixed in `16fa669` with 429 backoff + stricter unverified threshold. |
| **Demo 1b:** Mary Celeste v2 (with 429 backoff fix) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52066175152 | — | — | In progress at commit time (`https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52066175152`). |
| **Demo 2:** Apex Coffee Roasters (Fictional Demo Brand Ad Promo) | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52065412525 | **100/100 (PASS)** | **25/100 (FAIL — honestly caught!)** | Roasted coffee beans (75/100) and remote worker with laptop (85/100) passed Vision, while 7/10 scenes fell back to procedural backdrops because Wikipedia/Wikimedia Commons lack modern commercial lifestyle photography for fictional brands under strict CC0/CC-BY. Dual QC honestly failed it. |
| **Demo 3:** Public-Domain Podcast Vertical Clip | https://github.com/anmolpreetsran177-ui/zyber-team/actions/runs/52065415942 | **100/100 (PASS)** | **100/100 (PASS)** | 28.1s, 1080x1920, -15.3 LUFS. Wrapped 2-line title card fits cleanly (no cutoff!), face centered cleanly. Note: source sample already had burned-in captions, causing double captions; real client episodes use raw uncaptioned footage. |

---

## 3. Verified Limitations & Remaining Work

1. **Free-Tier Commercial Lifestyle Photography Gap (Demo 2):** Wikimedia Commons and Wikipedia excel at historical/educational topics (like Mary Celeste) but have sparse modern commercial product/lifestyle photography (coffee pouring, SaaS workspaces). Adding a free **Pexels API** or **Pixabay API** key (both $0 free tier, commercial-safe license) to `aico/video/visuals.py` is the highest-impact next step so business ad promos pass Creative QC >= 75/100 with real product photography.
2. **Gemini Free-Tier Vision RPM Throttling:** Free `gemini-3.5-flash-lite` enforces strict requests-per-minute limits. Commit `16fa669` adds 429 backoff, top-k=3 capping, and a strict unverified local fallback threshold, but renders with 10+ scenes and multiple QC retries can still take 6–10 minutes on Actions CPU.
3. **16:9 Long-Form Live Render:** Multi-aspect `16:9` (`1920x1080`) and durations up to 300s are implemented and unit-tested (`test_multi_aspect_settings_and_ass_subtitles`), but a full 3–5 minute 16:9 live Actions render has not been timed yet.
4. **External Actions Strictly Unexecuted:** Zero outreach messages sent, zero YouTube/social uploads performed, zero money spent, zero real client accounts touched.
