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
