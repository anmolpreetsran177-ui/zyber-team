/**
 * Free Telegram webhook relay.
 *
 * Telegram POSTs updates here. The Worker checks the allowlist and the
 * optional secret token, acknowledges the user, then asks GitHub to start
 * the Workforce workflow. The Python bots do not run inside the Worker:
 * the free plan allows about 10 ms of CPU per request.
 *
 * Bind these Worker secrets/vars:
 *   TELEGRAM_BOT_TOKEN
 *   TELEGRAM_ALLOWED_USER_IDS   comma-separated numeric IDs
 *   TELEGRAM_WEBHOOK_SECRET     same value passed to setWebhook secret_token
 *   GITHUB_TOKEN                fine-grained PAT with Actions: Read and write on the repo
 *   GITHUB_REPO                 owner/name
 *   GITHUB_REF                  optional branch name (default: main)
 *   GITHUB_WORKFLOW             optional workflow filename (default: workforce.yml)
 */

export default {
  async fetch(request, env) {
    if (request.method !== "POST") {
      return new Response("aico telegram relay", { status: 200 });
    }

    const expected = env.TELEGRAM_WEBHOOK_SECRET || "";
    if (expected) {
      const got = request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "";
      if (got !== expected) {
        return new Response("forbidden", { status: 403 });
      }
    }

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("bad json", { status: 400 });
    }

    const message = update.message || update.edited_message || {};
    const userId = message.from && message.from.id;
    const chatId = message.chat && message.chat.id;
    const allowed = String(env.TELEGRAM_ALLOWED_USER_IDS || "")
      .split(",")
      .map((part) => part.trim())
      .filter(Boolean);

    if (!userId || !allowed.includes(String(userId))) {
      if (chatId && env.TELEGRAM_BOT_TOKEN) {
        await telegram(env, "sendMessage", {
          chat_id: chatId,
          text: "Access denied. This bot only answers its owner.",
        });
      }
      return new Response("ok", { status: 200 });
    }

    if (chatId && env.TELEGRAM_BOT_TOKEN) {
      await telegram(env, "sendMessage", {
        chat_id: chatId,
        text: "Received. The team is starting on GitHub Actions. This can take a minute or two.",
      });
    }

    const repo = env.GITHUB_REPO;
    const token = env.GITHUB_TOKEN;
    if (!repo || !token) {
      return new Response("missing github config", { status: 500 });
    }

    const workflow = env.GITHUB_WORKFLOW || "workforce.yml";
    const ref = env.GITHUB_REF || "main";
    const dispatch = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "aico-telegram-relay",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({
          ref,
          inputs: {
            update_json: JSON.stringify(update),
          },
        }),
      }
    );

    if (!dispatch.ok) {
      const detail = await dispatch.text();
      if (chatId && env.TELEGRAM_BOT_TOKEN) {
        await telegram(env, "sendMessage", {
          chat_id: chatId,
          text: "Could not start the GitHub Actions run. Check the Worker logs and GitHub token.",
        });
      }
      return new Response(detail, { status: 502 });
    }

    return new Response("ok", { status: 200 });
  },
};

async function telegram(env, method, payload) {
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
}
