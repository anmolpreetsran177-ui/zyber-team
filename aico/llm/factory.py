"""Choose an LLM provider from settings."""

from __future__ import annotations

from aico.config import Settings
from aico.llm.base import LLMClient
from aico.llm.gemini import GeminiLLM
from aico.llm.mock import MockLLM
from aico.llm.openai_compat import OpenAICompatLLM


def build_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider == "gemini":
        return GeminiLLM(api_key=settings.llm_api_key, model=settings.llm_model)
    if settings.llm_provider == "openai":
        return OpenAICompatLLM(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
        )
    return MockLLM()
