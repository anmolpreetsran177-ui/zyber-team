# Zyber Client Onboarding, Project Lifecycle & Reporting

Implemented in `aico/agency/clients.py` and exposed via Telegram in `aico/telegram_bot.py`.

## 1. Client Onboarding (`ClientBrief`)
Every new client is validated and stored in SQLite (`clients` table):
- `name`, `industry`, `target_audience`, `platforms`, `brand_tone`, `package`, `contact_handle`, `notes`, `is_demo`.
- Telegram command: `/client_new <name> | <industry> | [package] | [platforms]`

## 2. Nine-Stage Project Lifecycle (`PROJECT_STATUSES`)
1. `brief` — Intake validated, scope confirmed
2. `research` — Industry, competitor, and topic research
3. `strategy` — Multi-platform hooks, pillars, and cadence
4. `scripts` — Scene-by-scene scripts and story continuity check
5. `production` — Voiceover, semantic visuals, captions, FFmpeg render
6. `qa` — Dual Technical + Creative QC (`qc_technical_score`, `qc_creative_score`)
7. `awaiting_approval` — Delivery bundle ready for owner/client sign-off
8. `revisions` — Client feedback logged in `revisions` table with incremented round counter
9. `delivered` — Final approved bundle delivered

Telegram commands:
- `/projects` — List active projects, stages, revision counts, and QC scores
- `/project_status <id> <stage> [note]` — Advance stage with timestamped audit note
- `/approvals`, `/approve <id>`, `/reject <id>` — Manage pending approval gates

## 3. Delivery Packaging (`package_delivery`)
Creates a self-contained client folder containing:
- Rendered MP4
- Captions (`.ass`)
- `credits.json` (verified commercial licenses, authors, URLs, relevance scores)
- `qc_report.json` (both technical and creative scores)
- `publishing_schedule.json` (marked `approval_required: true`)
- `DELIVERY_MANIFEST.json` (marked `published: false`)

## 4. Real-Data Performance Reporting
`generate_client_performance_report(memory, project_id)` aggregates ONLY real rows stored in `performance_metrics` (views, impressions, clicks, computed CTR %, avg watch time, retention %, conversions). If no real metrics exist, it returns `status: "no_data"` and never fabricates numbers.

## 5. Static Client Dashboard
`export_dashboard_json()` strips private `contact_handle` fields and writes `docs/dashboard.json`, rendered live by `docs/index.html` on GitHub Pages (`https://anmolpreetsran177-ui.github.io/zyber-team/`).

## 6. Client-Footage Product Workflow & Telegram Production Commands (Phase 3)
Implemented in `aico/video/footage.py`, `aico/agency/clients.py`, and `aico/telegram_bot.py`:
- **Per-client Brand Profile** (`client_brand_profiles`): stores `primary_color`, `accent_color`, `bg_color`, `text_color`, `font_family`, `logo_path`, `tagline`, and `cta_text`.
- **Per-project Media & Versioned Scripts** (`project_media`, `project_scripts`): stores attached client video clips/photos with `ffprobe` metadata, `license_label` (`client-supplied` or verified stand-in open license), author, source URL, and source notes.
- **Footage Ingest & Smart Reframing** (`aico/video/footage.py`):
  - Detects shots via FFmpeg scene detection (auto-skipping intro slates on long clips) and filters out blurry, black/underexposed, shaky, and perceptually duplicate shots.
  - Matches unique shots to script scenes using Gemini Vision (with automatic 429 fallback to filename/metadata/order).
  - Applies Sobel saliency-centered smart reframing across `9:16`, `1:1`, and `16:9`, limiting graphics accents (CTA end card) to **<=30% of screen time** (>=70% real footage).
- **Telegram Client Commands**:
  - `/project_script <project_id> <script>` (or attach a `.txt` document with caption `/project_script <project_id>`)
  - `/upload_footage <project_id> [notes]` — attach videos/photos sent to the bot to a project (enforces Telegram's **20 MB `getFile` limit** with a clear message)
  - `/project_media <project_id>` — list attached project media
  - `/request_video <project_id> [9:16|1:1|16:9] [duration]` — enqueue render & move project to `production`
  - `/send_preview <project_id> [mp4_path]` — render a low-res watermarked `PREVIEW` MP4, send **only to the allowlisted owner chat**, move to `awaiting_approval`, and create a pending approval gate
  - `/request_revision <project_id> <notes>` — log revision notes in `revisions` and move to `revisions`
  - `/approve_final <project_id> <approval_id> [mp4_path]` — enforces approval via `aico/approvals.py` (`ApprovalRequiredError` if unapproved), delivers final MP4 (compresses >50 MB to fit Telegram or sends a free GitHub Actions/Release link fallback), and records in `delivery_history`
  - `/delivery_history [project_id]` — list approved deliveries

## Branding profiles and content calendar (Phase 5)
- `/brand <client_id>` shows the stored profile; `/brand <client_id> accent=#D9822B cta=Order_Fresh_Today` updates fields (primary, accent, bg, text, font, tagline, cta, logo). Use underscores for spaces.
- `/calendar [project_id]` lists schedule entries. `/calendar add <project_id> <YYYY-MM-DD> <title> [| platform]` adds a planned entry. `/calendar status <entry_id> <planned|in_production|in_review|approved|scheduled|delivered|cancelled>` updates status.
- `delivered` is refused unless the project already has a delivery recorded through the approval gate (`/approve_final`). The calendar never delivers or publishes anything.
- `/genres` lists the six genre presets; `/makevideo genre:<preset> <topic>` renders with that preset.
