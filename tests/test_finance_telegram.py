from aico.telegram_bot import TelegramBot


def test_expense_income_and_finance_commands(company, monkeypatch) -> None:
    bot = TelegramBot(company)
    monkeypatch.setattr(bot, "send", lambda chat_id, text: None)
    assert "Recorded expense" in bot.dispatch("/expense 250 food lunch")
    assert "Recorded income" in bot.dispatch("/income 1000 freelance logo")
    reply = bot.dispatch("/finance")
    assert "income" in reply and "expense" in reply
