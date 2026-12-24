from aico.llm.base import ChatMessage
from aico.llm.factory import build_llm
from aico.llm.mock import MockLLM
from aico.logutil import redact
from aico.security import ValidationError, assert_public_http_url, validate_goal


def test_mock_provider_plans_and_summarizes(settings) -> None:
    llm = build_llm(settings)
    assert isinstance(llm, MockLLM)
    plan = llm.complete([ChatMessage(role="user", content="TASK: MANAGER_PLAN\nGOAL: test goal")])
    assert "research" in plan
    summary = llm.complete(
        [
            ChatMessage(
                role="user",
                content=(
                    "TASK: RESEARCH_SUMMARY\nGOAL: niches\nSOURCES:\n"
                    "[1] Example | https://example.com | A useful snippet about niches"
                ),
            )
        ]
    )
    assert "Citations:" in summary
    assert "https://example.com" in summary


def test_goal_length_limit() -> None:
    try:
        validate_goal("x" * 50, max_chars=10)
        assert False
    except ValidationError:
        pass


def test_blocks_localhost_fetch() -> None:
    try:
        assert_public_http_url("http://127.0.0.1/secret")
        assert False
    except ValidationError:
        pass


def test_blocks_rfc1918_literal() -> None:
    try:
        assert_public_http_url("http://192.168.1.10/admin")
        assert False
    except ValidationError:
        pass


def test_redact_hides_env_secret(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "super-secret-token-value")
    assert "super-secret-token-value" not in redact("token super-secret-token-value used")
