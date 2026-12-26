from aico.telegram_bot import TelegramBot


def test_plain_text_becomes_goal(monkeypatch):
    bot = TelegramBot.__new__(TelegramBot)
    seen = {}
    orig = TelegramBot.dispatch

    def fake_dispatch(self, text):
        if text.startswith("/goal "):
            seen["goal"] = text
            return "ok"
        return orig(self, text)

    monkeypatch.setattr(TelegramBot, "dispatch", fake_dispatch)
    assert orig(bot, "Find 10 podcasts that need clips") == "ok"
    assert seen["goal"] == "/goal Find 10 podcasts that need clips"
