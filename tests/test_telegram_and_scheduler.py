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


def test_poll_once_skips_409_when_webhook_active(company, monkeypatch) -> None:
    import httpx

    bot = TelegramBot(company)

    class _FakeResponse:
        status_code = 409

        def raise_for_status(self) -> None:
            raise AssertionError("raise_for_status should not be called on 409")

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def get(self, *args, **kwargs):
            return _FakeResponse()

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    next_offset = bot.poll_once(offset=17, timeout=0)
    assert next_offset == 17


def test_commands_with_bot_mention_suffix(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    monkeypatch.setattr(bot, "send", lambda chat_id, text: None)

    assert "/goal" in bot.dispatch("/help@ZyberManagerBot")
    assert "Unknown command" in bot.dispatch("/goals something")

    captured: list[str] = []

    def _fake_run_goal(goal: str, created_by: str = "human"):
        captured.append(goal)
        return company.run_goal.__wrapped__(goal, created_by=created_by) if hasattr(company.run_goal, "__wrapped__") else real_run_goal(goal, created_by=created_by)

    real_run_goal = company.run_goal
    monkeypatch.setattr(company, "run_goal", _fake_run_goal)
    reply = bot.dispatch("/goal@ZyberManagerBot Find 3 niches")
    assert "Goal #" in reply
    assert captured == ["Find 3 niches"]


def test_handle_update_replies_on_dispatch_error(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    sent: list[str] = []
    monkeypatch.setattr(bot, "send", lambda chat_id, text: sent.append(text))

    def _boom(text: str) -> str:
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(bot, "dispatch", _boom)
    reply = bot.handle_update(
        {"update_id": 5, "message": {"chat": {"id": 9}, "from": {"id": 42}, "text": "/goal test"}}
    )
    assert reply == "Command failed: quota exceeded"
    assert sent == ["Command failed: quota exceeded"]


def test_worker_and_workflow_dispatch_contract() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    worker_js = (root / "deploy/cloudflare-worker/worker.js").read_text(encoding="utf-8")
    workflow_yml = (root / ".github/workflows/workforce.yml").read_text(encoding="utf-8")

    assert "/actions/workflows/" in worker_js
    assert "update_json" in worker_js
    assert "update_json:" in workflow_yml
    assert "inputs.update_json" in workflow_yml


def test_poll_window_handles_updates_and_confirms_offset(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    batches = [
        [{"update_id": 40, "message": {"chat": {"id": 9}, "from": {"id": 42}, "text": "/help"}}],
    ]
    calls: list[int] = []

    def fake_get_updates(offset: int, timeout: int):
        calls.append(offset)
        return batches.pop(0) if batches else []

    sent: list[str] = []
    monkeypatch.setattr(bot, "_get_updates", fake_get_updates)
    monkeypatch.setattr(bot, "send", lambda chat_id, text: sent.append(text))
    handled = bot.poll_window(0.3, poll_timeout=0)
    assert handled == 1
    assert sent and "/goal" in sent[0]
    assert company.memory.kv_get("telegram:offset") == "41"
    assert calls[-1] == 41  # confirmation call with the new offset


def test_poll_window_ignores_other_users(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    batches = [[{"update_id": 7, "message": {"chat": {"id": 5}, "from": {"id": 12345}, "text": "/status"}}]]
    monkeypatch.setattr(bot, "_get_updates", lambda offset, timeout: batches.pop(0) if batches else [])
    sent: list[str] = []
    monkeypatch.setattr(bot, "send", lambda chat_id, text: sent.append(text))
    bot.poll_window(0.2, poll_timeout=0)
    assert sent == ["Access denied. This bot only answers its owner."]


def test_poller_workflow_exists_and_workforce_does_not_double_poll() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    poller = (root / ".github/workflows/telegram-poller.yml").read_text(encoding="utf-8")
    workforce = (root / ".github/workflows/workforce.yml").read_text(encoding="utf-8")
    assert "poll-window" in poller
    assert "group: telegram-poller" in poller
    assert "python -m aico poll-telegram" not in workforce
