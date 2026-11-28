"""Optional LLM client built on Semantic Kernel chat-completion connectors.

Disabled by default so the project runs offline. Enable with --llm and set either
  OPENAI_API_KEY  (+ optional OPENAI_MODEL, default gpt-4o-mini)
or
  AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT_NAME
If anything fails, callers fall back to the deterministic path (graceful degradation).
"""
from __future__ import annotations
import asyncio, os


class LLMClient:
    def __init__(self, enabled: bool = False):
        self.enabled = False
        self.service = None
        self.settings = None
        self.name = "none"
        if enabled:
            self._init()

    def _init(self) -> None:  # pragma: no cover - needs network + keys
        try:
            if os.getenv("AZURE_OPENAI_API_KEY") and os.getenv("AZURE_OPENAI_ENDPOINT"):
                from semantic_kernel.connectors.ai.open_ai import AzureChatCompletion
                self.service = AzureChatCompletion(
                    deployment_name=os.environ["AZURE_OPENAI_DEPLOYMENT_NAME"],
                    endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
                    api_key=os.environ["AZURE_OPENAI_API_KEY"])
                self.name = "azure-openai"
            elif os.getenv("OPENAI_API_KEY"):
                from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion
                self.service = OpenAIChatCompletion(
                    ai_model_id=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    api_key=os.environ["OPENAI_API_KEY"])
                self.name = "openai"
            else:
                print("[warn] --llm given but no API key found; running without an LLM.")
                return
            from semantic_kernel.connectors.ai.open_ai import OpenAIChatPromptExecutionSettings
            self.settings = OpenAIChatPromptExecutionSettings(max_tokens=120, temperature=0.2)
            self.enabled = True
            print(f"[info] LLM enabled via Semantic Kernel ({self.name})")
        except Exception as exc:
            print(f"[warn] Could not start LLM ({exc}); running without an LLM.")

    def complete(self, system: str, prompt: str) -> str | None:  # pragma: no cover
        if not self.enabled:
            return None
        try:
            from semantic_kernel.contents import ChatHistory
            history = ChatHistory()
            history.add_system_message(system)
            history.add_user_message(prompt)
            reply = asyncio.run(self.service.get_chat_message_content(
                chat_history=history, settings=self.settings))
            return str(reply).strip()
        except Exception as exc:
            print(f"[warn] LLM call failed ({exc}); using deterministic fallback.")
            return None
