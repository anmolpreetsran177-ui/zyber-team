# Zyber 13-Role Autonomous AI Agency Workforce

Implemented in `aico/agents/` and registered in `aico/agents/registry.py` (`AGENCY_13_ROLES`) and `aico/bus.py` (`KNOWN_AGENTS`). Backwards-compatible legacy roles (`business`, `content`, `sales`, `automation`) remain active so all existing workflows and Telegram commands continue working.

| # | Role Key | Class | Core Responsibility | Approval Gate? |
|---|---|---|---|---|
| 1 | `manager` | `ManagerAgent` | Receives goals, delegates tasks via `TaskBus`, tracks progress, compiles final report | No |
| 2 | `research` | `ResearchAgent` | Finds trends, investigates topics, researches competitors using live web/Wikipedia/news tools | No |
| 3 | `strategist` | `StrategistAgent` | Develops cross-platform content strategies (YouTube, Shorts, Reels, TikTok, Facebook), pillars & KPIs | No |
| 4 | `scriptwriter` | `ScriptwriterAgent` | Writes hooks, scene-by-scene storytelling scripts, visual cues, and CTAs; checks continuity | No |
| 5 | `visual_director` | `VisualDirectorAgent` | Plans era-accurate, commercially licensed visuals per scene; enforces anachronism guardrails | No |
| 6 | `video_producer` | `VideoProducerAgent` | Produces end-to-end render specifications (9:16, 16:9, 1:1, voice, captions, QC policy, deliverables) | No |
| 7 | `editor` | `EditorAgent` | Audits 3s hook, pacing, -15 LUFS audio mix, subtitle density, and visual consistency | No |
| 8 | `quality` | `QualityAgent` | Inspects pipeline outputs against rubric rules and model review; triggers bounded retries on failure | No |
| 9 | `publisher` | `PublisherAgent` | Prepares platform upload packages (title, description, tags, posting schedule) | **YES (`publishing`)** |
| 10 | `marketing` | `MarketingAgent` / `SalesAgent` | Finds prospects and prepares personalized outreach & campaign calendars | **YES (`external_communication`)** |
| 11 | `client_manager` | `ClientManagerAgent` | Structures client briefs, tracks revisions, prepares delivery checklists & client updates | **YES (`external_communication`)** |
| 12 | `analytics` | `AnalyticsAgent` | Analyzes ONLY real provided performance metrics; explicitly refuses to fabricate data | No |
| 13 | `finance` | `FinanceAgent` | Tracks income, expenses, ledger summaries, and profitability | **YES (`money`)** |

## Approval Gate Enforcement (`aico/approvals.py`)
All irreversible external actions fall under four mandatory categories: `money`, `external_communication`, `account_access`, and `publishing`.
- Agents call `request_approval(...)` to create a `pending` gate in SQLite (`approval_gates` table).
- `require_approved(memory, approval_id)` raises `ApprovalRequiredError` if the owner has not explicitly approved it via `/approve <id>` in Telegram or CLI.
