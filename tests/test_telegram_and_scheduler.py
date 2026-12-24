from aico.scheduler import ensure_default_schedule, tick
from aico.telegram_bot import TelegramBot


def test_allowlist_and_help(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    sent: list[str] = []
    monkeypatch.setattr(bot, "send", lambda chat_id, text: sent.append(text))

    denied = bot.handle_update(
        {"update_id": 1, "message": {"chat": {"id": 9}, "from": {"id": 99}, "text": "/help"}}
    )
    assert denied == "denied"
    assert "Access denied" in sent[-1]

    ok = bot.handle_update(
        {"update_id": 2, "message": {"chat": {"id": 9}, "from": {"id": 42}, "text": "/help"}}
    )
    assert ok and "/goal" in ok and "/expense" in ok and "/income" in ok


def test_goal_command_runs_team(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    monkeypatch.setattr(bot, "send", lambda chat_id, text: None)
    reply = bot.dispatch("/goal Find 3 trending faceless YouTube niches")
    assert "Goal #" in reply
    assert company.memory.counts()["tasks"] >= 2


def test_scheduler_runs_due_goal(company) -> None:
    ensure_default_schedule(company.memory)
    # Force the default schedule to be due immediately.
    rows = company.memory.list_schedules()
    assert rows
    company.memory._conn.execute(
        "UPDATE schedules SET next_run_at = ? WHERE id = ?",
        ("2000-01-01T00:00:00+00:00", rows[0]["id"]),
    )
    company.memory._conn.commit()
    ran = tick(company)
    assert ran
    assert company.memory.kv_get("latest_summary")
