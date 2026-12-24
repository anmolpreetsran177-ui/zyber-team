"""Base agent: role, instructions, tools, and shared memory access."""

from __future__ import annotations

from abc import ABC, abstractmethod

from aico.bus import TaskBus
from aico.llm.base import ChatMessage, LLMClient
from aico.memory import MemoryStore
from aico.models import AgentResult, Task


class Agent(ABC):
    role: str
    instructions: str

    def __init__(self, memory: MemoryStore, bus: TaskBus, llm: LLMClient) -> None:
        self.memory = memory
        self.bus = bus
        self.llm = llm

    def remember(self, key: str, value: str) -> None:
        self.memory.kv_set(f"{self.role}:{key}", value)

    def recall(self, key: str) -> str | None:
        return self.memory.kv_get(f"{self.role}:{key}")

    def ask(self, user_prompt: str) -> str:
        return self.llm.complete(
            [
                ChatMessage(role="system", content=self.instructions),
                ChatMessage(role="user", content=user_prompt),
            ]
        )

    @abstractmethod
    def handle(self, task: Task) -> AgentResult:
        raise NotImplementedError
