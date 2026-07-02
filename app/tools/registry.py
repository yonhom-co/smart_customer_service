"""ToolRegistry：可插拔工具注册。供 skill 调用的代码工具（稳定引擎层）。

工具形态：
- callable: fn(args: dict) -> str            （普通工具）
- pocketflow.Flow: Flow IS Node，run(shared) 执行子流（多步子任务）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pocketflow import Flow


@dataclass
class ToolMeta:
    name: str
    description: str
    args_schema: dict[str, str]   # 参数名 -> 说明，喂给 LLM
    impl: Any                     # callable 或 Flow
    is_subflow: bool = False


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolMeta] = {}

    def register(self, name: str, description: str, args_schema: dict, impl: Any) -> "ToolRegistry":
        self._tools[name] = ToolMeta(name, description, args_schema, impl, isinstance(impl, Flow))
        return self

    def get(self, name: str) -> ToolMeta | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def tool_list_text(self) -> str:
        lines = []
        for t in self._tools.values():
            args = ", ".join(f"{k}: {v}" for k, v in t.args_schema.items())
            tag = " (subflow)" if t.is_subflow else ""
            lines.append(f"- {t.name}{tag}: {t.description} | args: {{{args}}}")
        return "\n".join(lines)
