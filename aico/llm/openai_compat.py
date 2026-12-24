"""OpenAI-compatible chat client (Groq, OpenRouter, Ollama, and similar)."""

from __future__ import annotations

import httpx

from aico.llm.base import ChatMessage, LLMClient
from aico.retry import retry_call


class OpenAICompatLLM(LLMClient):
    name = "openai"

    def __init__(self, *, base_url: str, api_key: str, model: str, timeout: float = 40.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def complete(self, messages: list[ChatMessage], *, temperature: float = 0.2) -> str:
        def _call() -> str:
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            payload = {
                "model": self.model,
                "temperature": temperature,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
            }
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
            try:
                return str(data["choices"][0]["message"]["content"]).strip()
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError(f"Unexpected OpenAI-compatible response: {data!r}") from exc

        return retry_call(_call, attempts=3, what="openai-compatible completion")
