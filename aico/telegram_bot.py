"""Telegram control bot using the Bot API directly (no paid service)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from aico.logutil import get_logger
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.scheduler import tick
from aico.security import ValidationError, validate_goal, validate_memory_query

log = get_logger("aico.telegram")

HELP_TEXT = """Zyber Team control bot

/goal <text> — give the Manager a goal
(or just type your goal as a normal message)
/tasks — list recent tasks
/status — company status
/memory [query] — show or search shared memory
/schedule — run due scheduled goals now
/expense <amount> <category> [note] — record an expense
/income <amount> <category> [note] — record income
/finance [YYYY-MM] — monthly ledger summary
/help — this message

Working bots: manager, research, business, content, marketing, sales, automation, finance, quality.
Sales drafts are never sent automatically.
Only allowlisted Telegram user IDs can use this bot.
"""


TELEGRAM_LIMIT = 4000


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Split a long reply into Telegram-sized parts, preferably at line breaks."""
    text = text or ""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    total = len(parts)
    return [f"({i}/{total})\n{part}" for i, part in enumerate(parts, start=1)]


class TelegramBot:
    def __init__(self, company: Company) -> None:
        self.company = company
        self.token = company.settings.telegram_token
        self.allowed = set(company.settings.telegram_allowed_user_ids)
        if not self.token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not set.")
        if not self.allowed:
            raise RuntimeError("TELEGRAM_ALLOWED_USER_IDS is empty. Refusing to start an open bot.")
        self.api = f"https://api.telegram.org/bot{self.token}"

    def poll_forever(self) -> None:
        offset = int(self.company.memory.kv_get("telegram:offset") or "0")
        log.info("telegram polling started")
        while True:
            offset = self.poll_once(offset, timeout=25)
            try:
                tick(self.company)
            except Exception as exc:  # noqa: BLE001
                log.warning("scheduler tick failed: %s", exc)

    def poll_once(self, offset: int = 0, timeout: int = 0) -> int:
        updates = self._get_updates(offset, timeout=timeout)
        for update in updates:
            self.handle_update(update)
            offset = max(offset, int(update.get("update_id", 0)) + 1)
        self.company.memory.kv_set("telegram:offset", str(offset))
        if updates:
            # Confirm processed updates on Telegram's side so a later run that lost
            # its saved offset does not receive and answer them a second time.
            try:
                self._get_updates(offset, timeout=0)
            except Exception as exc:  # noqa: BLE001
                log.warning("telegram offset confirm failed: %s", type(exc).__name__)
        return offset

    def handle_update(self, update: dict[str, Any]) -> str | None:
        message = update.get("message") or update.get("edited_message") or {}
        chat = message.get("chat") or {}
        user = message.get("from") or {}
        text = (message.get("text") or "").strip()
        chat_id = chat.get("id")
        user_id = user.get("id")
        if not chat_id or not text:
            return None
        if user_id not in self.allowed:
            self.send(chat_id, "Access denied. This bot only answers its owner.")
            log.warning("rejected telegram user %s", user_id)
            return "denied"
        try:
            reply = self.dispatch(text)
        except Exception as exc:  # noqa: BLE001
            log.exception("telegram command failed: %s", exc)
            reply = f"Command failed: {exc}"
        for part in split_message(reply or ""):
            self.send(chat_id, part)
        return reply

    def dispatch(self, text: str) -> str:
        raw = text.strip()
        head, _, rest = raw.partition(" ")
        cmd = head.split("@", 1)[0].lower()
        arg = rest.strip()
        if cmd in {"/start", "/help"}:
            return HELP_TEXT
        if cmd == "/status":
            return self._status()
        if cmd == "/tasks":
            return self._tasks()
        if cmd == "/memory":
            return self._memory(arg)
        if cmd == "/schedule":
            ran = tick(self.company)
            if not ran:
                return "No scheduled goals were due."
            return "Ran schedules: " + ", ".join(ran)
        if cmd == "/expense":
            return self._ledger("expense", arg)
        if cmd == "/income":
            return self._ledger("income", arg)
        if cmd == "/finance":
            return self._finance(arg)
        if cmd == "/goal":
            try:
                cleaned = validate_goal(arg, self.company.settings.max_goal_chars)
            except ValidationError as exc:
                return f"Invalid goal: {exc}"
            report = self.company.run_goal(cleaned, created_by="telegram")
            summary = report.summary.strip()
            if summary.startswith(f"Final report — Goal #{report.goal_task.id}"):
                return summary
            return f"Goal #{report.goal_task.id} finished.\n\n{summary}"
        if not raw.startswith("/"):
            # Plain message: treat it as a goal so the owner can just write normally.
            return self.dispatch("/goal " + raw)
        return "Unknown command. Send /help."

    def delete_webhook(self) -> bool:
        """Remove any webhook so getUpdates polling works (a webhook makes getUpdates return 409)."""
        try:
            with httpx.Client(timeout=20) as client:
                response = client.post(f"{self.api}/deleteWebhook", json={"drop_pending_updates": False})
            ok = response.status_code == 200 and bool(response.json().get("ok"))
        except httpx.HTTPError as exc:
            log.warning("deleteWebhook failed: %s", type(exc).__name__)
            return False
        log.info("deleteWebhook ok=%s", ok)
        return ok

    def poll_window(self, seconds: float, *, poll_timeout: int = 25) -> int:
        """Long-poll for up to `seconds`, answering commands as they arrive.

        Scheduled goals are left to the Workforce workflow so a long scheduled
        run never delays replies to Telegram commands.
        """
        offset = int(self.company.memory.kv_get("telegram:offset") or "0")
        deadline = time.monotonic() + max(0.0, seconds)
        handled = 0
        log.info("telegram poll window started for %s seconds (offset %s)", int(seconds), offset)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            timeout = int(max(0, min(poll_timeout, remaining)))
            try:
                before = offset
                updates = self._get_updates(offset, timeout=timeout)
                for update in updates:
                    self.handle_update(update)
                    handled += 1
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                if updates:
                    self.company.memory.kv_set("telegram:offset", str(offset))
                    try:
                        self._get_updates(offset, timeout=0)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("telegram offset confirm failed: %s", type(exc).__name__)
                    log.info("handled %s telegram update(s); offset %s -> %s", len(updates), before, offset)
            except httpx.HTTPError as exc:
                log.warning("telegram poll error: %s", type(exc).__name__)
                time.sleep(5)
            except RuntimeError as exc:
                log.warning("telegram poll error: %s", str(exc).replace(self.token, "***"))
                time.sleep(5)
        log.info("telegram poll window finished; handled %s update(s)", handled)
        return handled

    def send(self, chat_id: int, text: str) -> None:
        payload = {"chat_id": chat_id, "text": text[:4096]}
        with httpx.Client(timeout=30) as client:
            response = client.post(f"{self.api}/sendMessage", json=payload)
            response.raise_for_status()

    def _get_updates(self, offset: int, timeout: int) -> list[dict[str, Any]]:
        params = {"offset": offset, "timeout": timeout}
        with httpx.Client(timeout=timeout + 10) as client:
            response = client.get(f"{self.api}/getUpdates", params=params)
            if response.status_code == 409:
                log.info("Telegram getUpdates skipped (HTTP 409: webhook or another poller is active)")
                return []
            response.raise_for_status()
            data = response.json()
        if not data.get("ok"):
            if data.get("error_code") == 409:
                log.info("Telegram getUpdates skipped (409: webhook or another poller is active)")
                return []
            raise RuntimeError(f"Telegram getUpdates failed: {data}")
        return list(data.get("result") or [])

    def _status(self) -> str:
        counts = self.company.memory.counts()
        settings = self.company.settings
        return (
            "Status\n"
            f"LLM provider: {settings.llm_provider} / {settings.llm_model}\n"
            f"Live search: {settings.live_search}\n"
            f"Tasks: {counts['tasks']} (open {counts['open_tasks']})\n"
            f"Messages: {counts['messages']}\n"
            f"Memory keys: {counts['memory_keys']}\n"
            "Working bots: manager, research, business, content, marketing, sales, automation, finance, quality"
        )

    def _tasks(self) -> str:
        tasks = self.company.memory.list_tasks(limit=12)
        if not tasks:
            return "No tasks yet."
        lines = []
        for task in tasks:
            lines.append(f"#{task.id} [{task.status}] {task.assignee or '-'} — {task.title}")
        return "\n".join(lines)

    def _memory(self, query: str) -> str:
        if not query:
            items = self.company.memory.kv_list(limit=12)
            if not items:
                return "Shared memory is empty."
            return "\n".join(f"{key}: {value[:180]}" for key, value, _ts in items)
        try:
            cleaned = validate_memory_query(query)
        except ValidationError as exc:
            return str(exc)
        hits = self.company.memory.search(cleaned, limit=8)
        if not hits:
            return "No memory matches."
        return "\n\n".join(f"{hit['kind']} {hit['ref_id']}: {hit['body'][:240]}" for hit in hits)

    def _ledger(self, kind: str, payload: str) -> str:
        parts = payload.split()
        if len(parts) < 2:
            return f"Usage: /{kind} <amount> <category> [note]"
        try:
            amount = float(parts[0])
        except ValueError:
            return "Amount must be a number."
        category = parts[1]
        note = " ".join(parts[2:])
        try:
            entry = self.company.memory.add_ledger_entry(
                kind=kind,
                amount=amount,
                category=category,
                note=note,
            )
        except ValidationError as exc:
            return str(exc)
        return (
            f"Recorded {entry['kind']} #{entry['id']}: "
            f"{entry['amount']} {entry['currency']} {entry['category']} {entry['note']}"
        ).strip()

    def _finance(self, month: str) -> str:
        from datetime import datetime, timezone

        if not month:
            now = datetime.now(timezone.utc)
            month = f"{now.year:04d}-{now.month:02d}"
        try:
            summary = self.company.memory.monthly_summary(month)
        except ValidationError as exc:
            return str(exc)
        return (
            f"{summary['month']} income {summary['income']} · "
            f"expense {summary['expense']} · net {summary['net']} {summary['currency']}"
        )


def run_polling(company: Company | None = None) -> None:
    company = company or Company()
    bot = TelegramBot(company)
    bot.poll_forever()


def poll_window(seconds: float, company: Company | None = None) -> int:
    company = company or Company()
    bot = TelegramBot(company)
    bot.delete_webhook()
    return bot.poll_window(seconds)


def poll_once(company: Company | None = None) -> int:
    company = company or Company()
    bot = TelegramBot(company)
    offset = int(company.memory.kv_get("telegram:offset") or "0")
    return bot.poll_once(offset, timeout=0)
