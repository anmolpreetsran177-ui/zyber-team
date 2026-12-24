# Free services check for Zyber Team

Checked on **24 December 2026**. A service is listed as usable only when an official page supported free use without payment details. Third-party blogs were not treated as proof.

## Used or recommended

| Service | What we need | What the official page said | Card / payment details | Source |
| --- | --- | --- | --- | --- |
| Google AI Studio / Gemini API free tier | LLM | New accounts begin on the Free Tier. Free tier input and output tokens are free of charge for models that list Free Tier as free, including `gemini-3.5-flash-lite` (verified working; `gemini-2.5-flash` returns 404 for new users). Billing setup is described as the path to the Paid Tier. India is on the available-regions list. | Payment method is requested when setting up billing to leave the Free Tier. The free-tier docs do not ask for a card to create a key. | https://ai.google.dev/gemini-api/docs/pricing · https://ai.google.dev/gemini-api/docs/billing · https://ai.google.dev/gemini-api/docs/api-key · https://ai.google.dev/gemini-api/docs/available-regions · https://ai.google.dev/gemini-api/docs/rate-limits |
| Groq free tier | Optional OpenAI-compatible LLM | Billing plans include a **Free** plan at $0. A payment method is required to upgrade from Free to Developer. Rate-limit page lists free-looking caps such as 10 RPM and 100 RPD for `openai/gpt-oss-20b`. | Official pages fetched here say payment is required to **upgrade**. They do not contain the sentence "no credit card required to sign up." Treat signup as likely free, and confirm on the Groq console before relying on it. | https://console.groq.com/settings/billing/plans · https://console.groq.com/docs/billing-faqs · https://console.groq.com/docs/rate-limits · https://console.groq.com/docs/quickstart |
| OpenRouter `:free` models | Optional OpenAI-compatible LLM | Free model variants are rate-limited to 20 requests/minute and 50 requests/day until at least 10 credits have been purchased. FAQ: new users receive a small free allowance; free models have low rate limits. | Creating an account and using free models does not require buying credits. Buying credits does. 50 requests/day is too small for a busy team, so this is a fallback, not the default. | https://openrouter.ai/docs/faq · https://openrouter.ai/docs/api/reference/limits |
| Cloudflare Workers free plan | Telegram webhook relay | Workers Free: 100,000 requests/day, 10 ms CPU per request. Cloudflare pricing page: "Start building for free — no credit card required." | No credit card required, per the official pricing page. | https://developers.cloudflare.com/workers/platform/pricing/ · https://www.cloudflare.com/plans/ · https://workers.cloudflare.com/ |
| Cloudflare Workers AI free allocation | Optional later LLM, not used in phase 1 | Free allocation of 10,000 Neurons/day. Some models require a paid billing method. | Free allocation exists. A Cloudflare account is still required. Phase 1 does not call Workers AI, because the Python bots run on GitHub Actions or a PC. | https://developers.cloudflare.com/workers-ai/platform/pricing/ |
| GitHub Free + public repo Actions | CI, cron, headless runs | Free plan is $0. Standard GitHub-hosted runners are free in public repositories. Actions minutes are free for public repositories. | GitHub account signup docs ask for email verification, not a card. A card is relevant when usage would be billed. | https://github.com/pricing · https://docs.github.com/en/billing/concepts/product-billing/github-actions · https://docs.github.com/en/get-started/start-your-journey/creating-an-account-on-github |
| GitHub scheduled workflows | Backup polling and daily research | Shortest interval is 5 minutes. Runs can be delayed or dropped under load. Public-repo schedules disable after 60 days of no activity. | Same as GitHub Actions. | https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule |
| Telegram Bot API | Control bot | Bot API is the official interface for bots created with BotFather. | Telegram account, no payment required for ordinary bot use. | https://core.telegram.org/bots/api |
| DuckDuckGo HTML, Wikipedia API, Google News RSS | Research tools | Public endpoints. This environment received HTTP 200 from all three on 24 December 2026. | No key. | https://html.duckduckgo.com/html/ · https://en.wikipedia.org/w/api.php · https://news.google.com/rss |
| Ollama | Later local LLM on a PC | Ollama is MIT-licensed open source. | No cloud bill. Needs a computer that can run the model. | https://github.com/ollama/ollama/blob/main/LICENSE |
| edge-tts | Optional Content voiceover | PyPI and the project README describe a free client for Microsoft Edge's online TTS. No API key is required. A test mp3 was generated in this environment on 24 December 2026. | No payment details. License is LGPL-3.0, so it stays optional and is not a required dependency. | https://pypi.org/project/edge-tts/ · https://github.com/rany2/edge-tts |

## Checked and rejected for a $0 budget

| Service | Why it is out | Source |
| --- | --- | --- |
| GitHub Models | Retired on 30 July 2026. Playground, catalog, inference API, and BYOK are gone. | https://blog.github.com/changelog/2026-07-30-github-models-is-now-retired/ · https://docs.github.com/en/github-models |
| Hugging Face Inference Providers | Free users get **no** monthly credits. Extra usage needs a credits purchase. | https://huggingface.co/docs/inference-providers/pricing |
| Hugging Face Spaces compute | Gradio and Docker Spaces need a paid plan to create. CPU Basic has no hourly cost, but creating that compute Space requires PRO for personal accounts. Static Spaces are free and cannot run this Python team. | https://huggingface.co/docs/hub/spaces-overview |
| Cerebras Inference | Free Trial is $5 of credit, expires in 30 days, and requires a verified payment method. No permanently free tier. | https://inference-docs.cerebras.ai/support/rate-limits · https://www.cerebras.ai/pricing |
| Oracle Cloud Always Free | Signup FAQ: credit or debit card information is required for identity verification. | https://www.oracle.com/cloud/free/ |

## Default choice for this project

1. **No key:** `AICO_LLM_PROVIDER=mock`. Tests and the offline demo use this.
2. **Free cloud LLM:** Gemini API free tier from Google AI Studio, because the official pricing and billing pages document a Free Tier and India is a supported region.
3. **Later, on a PC:** Ollama through the OpenAI-compatible client.

Groq remains supported through `GROQ_API_KEY` if the owner's console shows a Free plan with no payment method.

## What was not verified by signing up

This build environment had no Gemini, Groq, OpenRouter, Telegram, or Cloudflare credentials. Live LLM calls and a live Telegram bot were **not** run. Official pages were read, and the free search endpoints were called successfully.
