# Deploy Zyber Team from an iPhone

These steps use Safari only. Budget: $0. Do not add a card to any service. The Python package folder is still named `aico`.

You will create:

1. A GitHub account and a **public** repository
2. A Telegram bot
3. A free Gemini API key
4. GitHub Actions secrets
5. Optional: a Cloudflare Worker so Telegram can wake the team without waiting for the next cron poll

The Python bots run on GitHub's machines when a workflow starts. Your iPhone is the remote control.

## 0. Get this code onto GitHub

This project may first appear in a private draft repository. GitHub Actions for free standard runners needs a GitHub repository.

1. On the iPhone, open https://github.com/signup and create a free account. Verify the email.
2. Create a new repository. Name it `zyber-team`. Set it to **Public**. Do not add a README if you will upload files yourself.
3. Put this project's files in that repository. Practical iPhone options:
   - If you have the files as a zip, use a GitHub web upload: open the repo → **Add file** → **Upload files**. Upload the project files, keeping folders such as `aico/` and `.github/workflows/`.
   - If a computer is available later, `git clone` and `git push` is easier.
4. Confirm `aico/__main__.py` and `.github/workflows/ci.yml` are visible on GitHub.

A public repo means anyone can read the code. That is required for free unlimited standard-runner minutes. Secrets stay in GitHub Actions secrets, not in the code.

## 1. Create the Telegram bot

1. Install Telegram from the App Store if needed.
2. Open Telegram and search for **BotFather**.
3. Send `/newbot`.
4. Choose a display name, then a username that ends in `bot`.
5. Copy the token BotFather sends. It looks like `123456789:AA...`. Treat it as a password.
6. Get your numeric user ID: search for **userinfobot**, start it, and copy the Id number.

## 2. Get a free Gemini key

Official docs checked on 24 December 2026: new accounts start on the Free Tier, and India is a supported region.

1. Open https://aistudio.google.com/apikey in Safari.
2. Sign in with a Google account.
3. Accept the terms if asked.
4. Create an API key. New users usually get a default project and key.
5. Do **not** tap Set up billing. Billing is how you leave the Free Tier.
6. Copy the key. Store it only in GitHub secrets.

If AI Studio asks for payment details just to create a free key, stop and use mock mode, or try Groq only if the Groq console shows a $0 Free plan and does not ask for a card.

## 3. Add GitHub Actions secrets

1. Open the GitHub repo in Safari.
2. Go to **Settings** → **Secrets and variables** → **Actions**.
3. Add these repository secrets:

| Name | Value |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token from BotFather |
| `TELEGRAM_ALLOWED_USER_IDS` | Your numeric Telegram user ID |
| `GEMINI_API_KEY` | Key from AI Studio |

4. Optional repository variables:

| Name | Value |
| --- | --- |
| `AICO_LLM_PROVIDER` | `gemini` |
| `AICO_LLM_MODEL` | `gemini-3.5-flash-lite` |

If the Gemini model name is rejected, open https://ai.google.dev/gemini-api/docs/models and pick a model whose pricing table says Free Tier is free of charge. Put that model code in `AICO_LLM_MODEL`.

## 4. Enable workflows

1. Open the **Actions** tab.
2. If GitHub asks you to enable workflows, enable them.
3. Open **CI** and run it, or push a commit. The test job should pass.
4. Open **Workforce** → **Run workflow**. This checks that the schedule job can start.
5. In **Settings** → **Actions** → **General**, allow workflows to run. For a public repo, keep the default read permissions unless a step fails for lack of permission. The Workforce workflow only needs to read the repo and use secrets.

Scheduled workflows on a public repo turn off after 60 days with no repository activity. A occasional commit, or opening the Actions tab and enabling the workflow again, turns them back on.

## 5. Free 24/7 control path

**Current setup (26 Dec 2026): the "Telegram poller" workflow.** It needs only GitHub and Telegram.
Each run long-polls Telegram for about 5.5 hours and replies within seconds. A schedule starts a new
run every 3 hours, and the next run waits for the current one to finish. To start or restart it from
the iPhone: GitHub app or Safari → repository → **Actions** → **Telegram poller** → **Run workflow**.
The Cloudflare Worker below is optional and is not used by the current setup.


There is no free always-on Python server in this design. The closest $0 option is:

**Cloudflare Worker webhook → GitHub Actions run → Telegram reply.**

Cloudflare's pricing page says you can start for free with no credit card. The Worker free plan includes 100,000 requests per day and about 10 ms CPU per request, so the Worker only relays. GitHub runs the Python code.

### 5a. Create a GitHub token for the Worker

1. GitHub → your avatar → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens**.
2. Generate a token limited to the `zyber-team` repository.
3. Permissions: **Actions: Read and write**, and **Contents: Read**.
4. Copy the token. It is shown once.

### 5b. Create the Worker from the iPhone

The Cloudflare dashboard works in Safari. Wrangler on a computer is optional.

1. Open https://dash.cloudflare.com/sign-up and create a free account. Do not add a payment method.
2. Open **Workers & Pages** → **Create** → **Create Worker**.
3. Name it `aico-telegram-relay`. Deploy the hello-world worker first.
4. Edit the worker code. Replace it with the contents of `deploy/cloudflare-worker/worker.js` from this repo.
5. Save and deploy.
6. Open the Worker's **Settings** → **Variables and Secrets** and add:

| Name | Type | Value |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | Secret | BotFather token |
| `TELEGRAM_ALLOWED_USER_IDS` | Secret or text | Your Telegram user ID |
| `TELEGRAM_WEBHOOK_SECRET` | Secret | A long random string you invent |
| `GITHUB_TOKEN` | Secret | The fine-grained token |
| `GITHUB_REPO` | Text | `your-github-username/zyber-team` |

7. Copy the worker URL, for example `https://aico-telegram-relay.<your-subdomain>.workers.dev`.

### 5c. Point Telegram at the Worker

In Safari, open this URL, replacing the placeholders:

```
https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=<WORKER_URL>&secret_token=<TELEGRAM_WEBHOOK_SECRET>
```

You should see JSON with `"ok":true`.

Then open your bot in Telegram and send `/help`. You should get an immediate "Received..." message from the Worker, then a second message when the GitHub Actions run finishes.

If the second message never arrives, open the GitHub **Actions** tab and read the Workforce run log.

### 5d. Backup if you skip Cloudflare

The Workforce workflow runs on a cron about every 15 minutes and runs `schedule-tick` for scheduled goals. It no longer polls Telegram, because the Telegram poller does that. Replies can take up to that interval, and GitHub may delay scheduled jobs. This backup works with only GitHub and Telegram.

Once a Cloudflare webhook is active, the scheduled `Workforce` job automatically skips `getUpdates` (HTTP 409) and still runs `schedule-tick` for your daily goals. If you later run long polling on a PC, delete the webhook first:

```
https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/deleteWebhook
```

## 6. Use the bot

Send:

- `/help`
- `/goal Find 3 trending faceless YouTube niches`
- `/tasks`
- `/status`
- `/memory youtube`

The daily trend schedule is created the first time `schedule-tick` runs.

## 7. Later on a PC or mini PC with Ollama

1. Install Ollama from https://ollama.com and pull a small model, for example `ollama pull llama3.2`.
2. Install Python 3.11+ and clone this repo.
3. Copy `.env.example` to `.env`.
4. Set:

```
AICO_LLM_PROVIDER=openai
AICO_LLM_BASE_URL=http://127.0.0.1:11434/v1
AICO_LLM_API_KEY=ollama
AICO_LLM_MODEL=llama3.2
AICO_LIVE_SEARCH=1
TELEGRAM_BOT_TOKEN=...
TELEGRAM_ALLOWED_USER_IDS=...
```

5. Delete the Telegram webhook if you set one.
6. Run `python -m aico telegram`.

That process stays up only while the computer stays on. It is the real always-on option, and it still costs $0 if the computer and electricity are already yours.

## What this setup will not do

- It will not keep a Python process alive 24/7 on GitHub or Cloudflare's free Worker CPU limit.
- It will not spend money, post to social networks, or contact customers unless you later add that and approve it.
- Free Gemini quotas can run out for the day. The bots then fail the LLM call and record the error.
