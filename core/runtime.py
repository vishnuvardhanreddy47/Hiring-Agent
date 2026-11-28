"""ToolRuntime: the single gateway through which agents call tools (plugins).

* Direct mode  : plain Python call (works offline, no dependencies).
* Semantic Kernel mode (--use-sk): the same plugins are registered in a
  `semantic_kernel.Kernel` and every call goes through `kernel.invoke(...)`.
All tool calls are logged to shared memory -> observability.
"""
from __future__ import annotations
import asyncio, json, time
from typing import Any


class ToolRuntime:
    def __init__(self, plugins: dict[str, object], memory=None, use_sk: bool = False):
        self.plugins = plugins
        self.memory = memory
        self.kernel = None
        if use_sk:
            try:
                from semantic_kernel import Kernel
                kernel = Kernel()
                for name, plugin in plugins.items():
                    kernel.add_plugin(plugin, plugin_name=name)
                self.kernel = kernel
                print("[info] Semantic Kernel enabled: tools are invoked through kernel.invoke()")
            except Exception as exc:
                print(f"[warn] Semantic Kernel unavailable ({exc}); using direct tool calls.")

    @property
    def mode(self) -> str:
        return "semantic-kernel" if self.kernel else "direct"

    def call(self, plugin: str, function: str, **kwargs: Any) -> Any:
        t = time.time()
        if self.kernel is not None:
            raw = asyncio.run(self._invoke(plugin, function, kwargs))
        else:
            raw = getattr(self.plugins[plugin], function)(**kwargs)
        if self.memory is not None:
            self.memory.tool_calls.append({"tool": f"{plugin}.{function}", "args": kwargs,
                                           "mode": self.mode, "ms": round((time.time() - t) * 1000, 2)})
        return json.loads(raw)

    async def _invoke(self, plugin: str, function: str, kwargs: dict) -> str:
        from semantic_kernel.functions import KernelArguments
        result = await self.kernel.invoke(plugin_name=plugin, function_name=function,
                                          arguments=KernelArguments(**kwargs))
        return str(result)
