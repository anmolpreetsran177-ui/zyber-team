# Zyber Team

A multi-agent workforce you own. Nine bots share SQLite memory, assign tasks to each other, and can be controlled from Telegram.

The Python package and CLI stay named `aico`. Environment variables keep the `AICO_` prefix.

This repository is the source code. It is not a hosted web app.

## Quick start

Needs Python 3.11+ and no API key.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

# Offline demo: mock LLM and fixture sources
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=0 python -m aico demo "Find 3 trending faceless YouTube niches"

# Multi-bot pipeline: Research -> Business -> Content -> Quality
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=0 python -m aico demo "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"

# Real web search, mock summary if you have no LLM key
AICO_LLM_PROVIDER=mock AICO_LIVE_SEARCH=1 python -m aico demo "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"

pytest -q
```

With a free Gemini key:

```bash
export AICO_LLM_PROVIDER=gemini
export GEMINI_API_KEY=your_key_here
export AICO_LIVE_SEARCH=1
python -m aico goal "Find 3 trending faceless YouTube niches, propose a business strategy, and draft a Shorts script"
```

Copy `.env.example` to `.env` for local secrets. Do not commit `.env`.

Optional voiceover: install `edge-tts` yourself and set `AICO_TTS=1`. That package is free and needs no key, but it is LGPL-3.0, so it is not a required dependency.

## Project map

```
aico/                  Python package
  agents/              Manager plus the eight specialist bots
  llm/                 mock, Gemini, OpenAI-compatible client
  tools/               DuckDuckGo, Wikipedia, Google News, page extract, optional TTS
  memory.py            SQLite tasks, messages, kv, FTS5, schedules, ledger
  bus.py               Task assignment between agents
  routing.py           Chooses which bots a goal needs
  orchestrator.py      Manager -> pipeline -> Quality -> Manager
  telegram_bot.py      Allowlisted Telegram commands
  scheduler.py         Recurring goals
docs/                  Architecture, free-service checks, iPhone deploy, demo output
deploy/cloudflare-worker/  Free webhook relay
.github/workflows/     CI and Workforce cron/dispatch
tests/                 pytest
```

## Bots

| Bot | Status | Job |
| --- | --- | --- |
| Manager | Working | Picks the pipeline, assigns tasks, delivers after Quality |
| Research | Working | Cited briefs from free search tools |
| Business | Working | Ideas and strategy from research output |
| Content | Working | Scripts, hooks, titles, thumbnail concepts, captions; optional voiceover |
| Marketing | Working | Campaign plans and posting calendars |
| Sales | Working | Public prospect notes and outreach drafts only |
| Automation | Working | Creates recurring scheduled goals |
| Finance | Working | Income/expense ledger and monthly summary |
| Quality | Working | Rubric review; can send work back for a retry |

## Telegram commands

`/goal`, `/tasks`, `/status`, `/memory`, `/schedule`, `/expense`, `/income`, `/finance`, `/help`.

The bot answers only user IDs listed in `TELEGRAM_ALLOWED_USER_IDS`.
Sales drafts are never sent automatically.

## Limits

- No paid APIs are required. Free LLM tiers have rate limits and can change.
- Mock mode does not produce real model reasoning. Live search with mock summarization quotes retrieved titles and snippets.
- DuckDuckGo can return a bot-check page from some networks. Wikipedia and Google News are fallbacks.
- Research briefs, scripts, and strategies are starting points. They are not financial, legal, or business advice, and they do not guarantee income.
- GitHub Actions plus a Cloudflare Worker can wake the team without a PC, with delay. That path is not a true always-on process. See `docs/ARCHITECTURE.md`.
- Content is drafted, not published. Sales messages are drafted, not sent. Finance records only numbers the owner enters.

## Docs

- [Architecture](docs/ARCHITECTURE.md)
- [Free services checked on 24 Dec 2026](docs/FREE_SERVICES.md)
- [Deploy from an iPhone](docs/DEPLOY_FROM_IPHONE.md)
- [Demo output](docs/DEMO_OUTPUT.md)
