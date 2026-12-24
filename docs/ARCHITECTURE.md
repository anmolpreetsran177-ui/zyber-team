# Architecture

This is the phase-2 design for Zyber Team. All nine bots run: Manager, Research, Business, Content, Marketing, Sales, Automation, Finance, and Quality. The Python package remains `aico`.

## Goals

- The owner controls the team from Telegram.
- Agents share one SQLite memory and assign tasks to each other.
- The Manager picks which bots a goal needs and runs them as a pipeline.
- Quality reviews the pipeline before the owner sees the final summary.
- The LLM layer can switch providers with environment variables.
- The system can run with no paid APIs.

## Diagram

```mermaid
flowchart TB
    Owner[Owner on iPhone / Telegram]
    TG[Telegram Bot API]
    Relay[Cloudflare Worker webhook relay]
    GHA[GitHub Actions Workforce workflow]
    CLI[CLI: python -m aico]

    subgraph runtime [Python runtime]
        Manager[Manager Bot]
        Research[Research Bot]
        Business[Business Bot]
        Content[Content Bot]
        Marketing[Marketing Bot]
        Sales[Sales Bot]
        Automation[Automation Bot]
        Finance[Finance Bot]
        Quality[Quality Bot]
        Bus[Task bus]
        Mem[(SQLite shared memory and ledger)]
        LLM[LLM layer: mock / Gemini / OpenAI-compatible]
        Tools[Free research tools]
    end

    Owner --> TG
    TG --> Relay
    Relay -->|repository_dispatch| GHA
    TG -->|long poll on a PC| CLI
    GHA --> CLI
    CLI --> Manager
    Manager --> Bus
    Bus --> Mem
    Bus --> Research
    Bus --> Business
    Bus --> Content
    Bus --> Marketing
    Bus --> Sales
    Bus --> Automation
    Bus --> Finance
    Research --> Tools
    Sales --> Tools
    Research --> LLM
    Business --> LLM
    Content --> LLM
    Marketing --> LLM
    Sales --> LLM
    Manager --> LLM
    Quality --> Bus
    Quality -->|retry| Bus
    Manager -->|summary after Quality| Mem
```

## Runtime pieces

| Piece | Module | Role |
| --- | --- | --- |
| Settings | `aico/config.py` | Reads env vars. Loads a local `.env` only if a key is not already set. |
| Shared memory | `aico/memory.py` | Tasks, messages, key-value memory, FTS5 search, schedules, ledger. |
| Task bus | `aico/bus.py` | Submit goals, assign tasks, record start/result/error/retry messages. |
| Routing | `aico/routing.py` | Keyword routing plus a fixed pipeline order. |
| Base agent | `aico/agents/base.py` | Role, instructions, `ask()`, memory helpers, `handle(task)`. |
| Manager | `aico/agents/manager.py` | Plans the pipeline, assigns tasks, reviews after Quality. |
| Specialists | `aico/agents/*.py` | Research, Business, Content, Marketing, Sales, Automation, Finance, Quality. |
| Registry | `aico/agents/registry.py` | Maps role names to classes. |
| LLM | `aico/llm/` | `mock`, `gemini`, and OpenAI-compatible (`openai`). |
| Tools | `aico/tools/` | DuckDuckGo, Wikipedia, Google News, page extraction, optional TTS. |
| Orchestrator | `aico/orchestrator.py` | Runs specialists in order, then Quality, then Manager review. |
| Telegram | `aico/telegram_bot.py` | Allowlisted commands, including ledger commands. |
| Scheduler | `aico/scheduler.py` | Recurring goals stored in SQLite. |

## Shared memory

SQLite file, default `data/aico.db`.

- `tasks`: id, title, description, status, assignee, parent_id, result, error, retries, created_by, timestamps.
- `messages`: from_agent, to_agent, task_id, kind (`goal`, `assign`, `start`, `result`, `error`, `retry`), body.
- `kv`: long-term key-value memory.
- `schedules`: recurring goals.
- `ledger`: income and expense rows.
- `memory_fts`: FTS5 index over tasks, results, messages, kv values, and ledger rows.

Statuses: `pending`, `assigned`, `running`, `done`, `failed`, `cancelled`.

## Task flow for one goal

1. Human, Telegram, or the scheduler submits a goal. The bus creates a parent task assigned to `manager`.
2. Manager asks the LLM for a plan and also applies keyword routing. The union is sorted into pipeline order. Quality is always last.
3. The orchestrator runs each specialist in order. Later bots read earlier sibling results from shared memory.
4. Quality reviews the combined output for accuracy signals, citations, banned claims, and completeness.
5. If Quality fails, the orchestrator sends the named bot one retry, then runs Quality again.
6. Manager writes the final summary only after that review.

Example: `Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script` becomes Research → Business → Content → Quality.

## Bot jobs

| Bot | Job | Tools | Output |
| --- | --- | --- | --- |
| Manager | Choose bots, assign, summarize | LLM | Plan and final review |
| Research | Markets, trends, opportunities | DuckDuckGo, Wikipedia, Google News | Cited brief |
| Business | Ideas and strategy | Earlier research text | Ideas, offer, 7-day steps, risks |
| Content | Scripts and post drafts | Optional edge-tts | Draft pack and files under `data/content/` |
| Marketing | Campaigns and calendars | Earlier pipeline text | 7-day calendar |
| Sales | Public prospects and outreach drafts | Free web search | Drafts marked not sent |
| Automation | Recurring workflows | Scheduler | Named schedule in SQLite |
| Finance | Ledger summary | SQLite ledger | Monthly income, expense, net |
| Quality | Rubric review | Deterministic checks plus LLM notes | Pass/fail, retry target |

Sales never sends email, Telegram messages, or DMs. Content never publishes. Finance never invents transactions.

## Quality rubric

Quality fails work when:

- the pipeline output is missing or too short
- a banned claim appears, such as guaranteed income or risk-free profit
- research output has no citations or URLs
- sales output does not say the drafts were not sent
- content output is not marked as a draft

A failed review can name the bot that should retry.

## LLM providers

`AICO_LLM_PROVIDER`:

- `mock`: deterministic, no network, used by tests.
- `gemini`: Google AI Studio key in `GEMINI_API_KEY`.
- `openai`: any OpenAI-compatible `/chat/completions` server. Set `AICO_LLM_BASE_URL`, `AICO_LLM_API_KEY`, and `AICO_LLM_MODEL`. This covers Groq, OpenRouter, and local Ollama (`http://127.0.0.1:11434/v1`).

If the provider is unset, the factory picks Gemini when `GEMINI_API_KEY` is present, otherwise an OpenAI-compatible key, otherwise mock.

## Control plane and 24/7 limits

The Python team is a normal process. It is not a free always-on server by itself.

Chosen free control path:

1. **Cloudflare Worker** receives the Telegram webhook. The free plan is always on for incoming requests, needs no credit card, and is limited to about 10 ms CPU per request. The Worker only authenticates and relays.
2. The Worker calls GitHub `repository_dispatch`. A **public** GitHub repo can run the Workforce workflow on standard runners at no charge.
3. The workflow restores `data/` from Actions cache, runs `python -m aico handle-update`, and replies in Telegram.
4. A cron schedule also polls Telegram and runs due goals, as a backup if a webhook is missed.

Honest limits:

- This is not instant. GitHub must start a runner. Expect tens of seconds to a few minutes.
- Scheduled workflows can be delayed, and GitHub can drop queued scheduled jobs under load. The shortest schedule interval is 5 minutes.
- In a public repo, scheduled workflows disable themselves after 60 days with no repository activity.
- Actions cache can be evicted. Artifacts are a backup, not a database.
- A private GitHub repo uses the Free plan's included Actions minutes. Public repos keep standard-runner minutes free.
- True always-on polling needs a machine you control, such as a later PC running `python -m aico telegram`.

## Security

- Secrets are read from the environment. `.env` is gitignored. `.env.example` has empty placeholders.
- Logs redact known secret environment values.
- Telegram commands require `TELEGRAM_ALLOWED_USER_IDS`. The bot refuses to start with an empty allowlist.
- Goals and memory queries have length limits.
- Page fetches allow only public `http`/`https` hosts, which blocks localhost and private addresses.
- Sales output is draft-only.
