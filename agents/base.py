"""Base class for all agents."""
from __future__ import annotations
from core.memory import SharedMemory
from core.models import Message


class BaseAgent:
    name = "Agent"
    role = ""

    def __init__(self, memory: SharedMemory, tools=None, llm=None):
        self.memory = memory
        self.tools = tools
        self.llm = llm

    def log(self, action: str, detail: str = "") -> None:
        self.memory.log(self.name, action, detail)

    def run(self, msg: Message) -> dict:  # pragma: no cover
        raise NotImplementedError
