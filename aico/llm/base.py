"""Provider-agnostic chat interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ChatMessage:
    role: str
    content: str


class LLMClient(ABC):
    name: str
    model: str

    @abstractmethod
    def complete(self, messages: list[ChatMessage], *, temperature: float = 0.2) -> str:
        raise NotImplementedError
