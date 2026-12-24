"""Google Gemini generateContent client."""

from __future__ import annotations

import httpx

from aico.llm.base import ChatMessage, LLMClient
from aico.retry import retry_call


class GeminiLLM(LLMClient):
    name = "gemini"

    def __init__(self, *, api_key: str, model: str, timeout: float = 40.0) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is required for the gemini provider.")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def complete(self, messages: list[ChatMessage], *, temperature: float = 0.2) -> str:
        system = "\n".join(m.content for m in messages if m.role == "system")
        contents = []
        for message in messages:
            if message.role == "system":
                continue
            role = "user" if message.role != "assistant" else "model"
            contents.append({"role": role, "parts": [{"text": message.content}]})
        payload: dict = {
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        def _call() -> str:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent"
            )
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, params={"key": self.api_key}, json=payload)
                response.raise_for_status()
                data = response.json()
            try:
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(part.get("text", "") for part in parts).strip()
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError(f"Unexpected Gemini response: {data!r}") from exc
            if not text:
                raise RuntimeError("Gemini returned an empty response.")
            return text

        return retry_call(_call, attempts=3, what="gemini completion")
