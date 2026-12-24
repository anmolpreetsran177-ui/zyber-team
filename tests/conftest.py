from __future__ import annotations

from pathlib import Path

import pytest

from aico.config import Settings
from aico.memory import MemoryStore
from aico.orchestrator import Company


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="mock",
        llm_model="mock",
        llm_base_url="",
        llm_api_key="",
        live_search=False,
        db_path=tmp_path / "test.db",
        log_level="WARNING",
        telegram_token="123456:TESTTOKEN",
        telegram_allowed_user_ids=(42,),
        telegram_webhook_secret="",
        http_timeout=5,
        max_goal_chars=2000,
        max_retries=2,
        tts_enabled=False,
        content_dir=tmp_path / "content",
    )


@pytest.fixture
def memory(settings: Settings) -> MemoryStore:
    store = MemoryStore(settings.db_path)
    yield store
    store.close()


@pytest.fixture
def company(settings: Settings, memory: MemoryStore) -> Company:
    return Company(settings=settings, memory=memory)
