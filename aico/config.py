"""Runtime configuration. Secrets come from the environment only."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str | Path = ".env") -> None:
    """Load KEY=VALUE lines into os.environ if the key is not already set."""
    file_path = Path(path)
    if not file_path.is_file():
        return
    for raw in file_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _csv_ints(name: str) -> tuple[int, ...]:
    raw = os.environ.get(name, "")
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        values.append(int(part))
    return tuple(values)


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    llm_model: str
    llm_base_url: str
    llm_api_key: str
    live_search: bool
    db_path: Path
    log_level: str
    telegram_token: str
    telegram_allowed_user_ids: tuple[int, ...]
    telegram_webhook_secret: str
    http_timeout: float
    max_goal_chars: int
    max_retries: int
    tts_enabled: bool
    content_dir: Path

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_token) and bool(self.telegram_allowed_user_ids)


def load_settings() -> Settings:
    load_dotenv()
    provider = os.environ.get("AICO_LLM_PROVIDER", "").strip().lower()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    explicit_key = os.environ.get("AICO_LLM_API_KEY", "").strip()
    base_url = os.environ.get("AICO_LLM_BASE_URL", "").strip()
    model = os.environ.get("AICO_LLM_MODEL", "").strip()

    if not provider:
        if gemini_key:
            provider = "gemini"
        elif groq_key or openrouter_key or explicit_key or base_url:
            provider = "openai"
        else:
            provider = "mock"

    api_key = explicit_key
    if provider == "gemini":
        api_key = api_key or gemini_key
        model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    elif provider == "openai":
        if not api_key:
            api_key = groq_key or openrouter_key
        if not base_url:
            if groq_key and not openrouter_key:
                base_url = "https://api.groq.com/openai/v1"
                model = model or "openai/gpt-oss-20b"
            elif openrouter_key:
                base_url = "https://openrouter.ai/api/v1"
                model = model or "openrouter/free"
            else:
                base_url = "http://127.0.0.1:11434/v1"
                model = model or "llama3.2"
        model = model or "openai/gpt-oss-20b"
    else:
        provider = "mock"
        model = model or "mock"

    db_path = Path(os.environ.get("AICO_DB_PATH", "data/aico.db"))
    return Settings(
        llm_provider=provider,
        llm_model=model,
        llm_base_url=base_url,
        llm_api_key=api_key,
        live_search=_flag("AICO_LIVE_SEARCH", True),
        db_path=db_path,
        log_level=os.environ.get("AICO_LOG_LEVEL", "INFO").upper(),
        telegram_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_allowed_user_ids=_csv_ints("TELEGRAM_ALLOWED_USER_IDS"),
        telegram_webhook_secret=os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip(),
        http_timeout=float(os.environ.get("AICO_HTTP_TIMEOUT", "20")),
        max_goal_chars=int(os.environ.get("AICO_MAX_GOAL_CHARS", "2000")),
        max_retries=int(os.environ.get("AICO_MAX_RETRIES", "3")),
        tts_enabled=_flag("AICO_TTS", False),
        content_dir=Path(os.environ.get("AICO_CONTENT_DIR", str(db_path.parent / "content"))),
    )
