"""ToolExec：执行 tool_call。支持普通 callable 与 Flow 子流（Flow IS Node）。"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit


class ToolExec(Node):
    def __init__(self, registry, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        self.registry = registry

    def prep(self, shared):
        tc = shared.get("tool_call", {})
        return {"tool": tc.get("tool"), "args": tc.get("args", {}), "meta": self.registry.get(tc.get("tool"))}

    def exec(self, prep):
        meta = prep["meta"]
        if meta is None:
            avail = ", ".join(self.registry.names())
            return f"工具 {prep['tool']} 未注册，请从可用工具中选择：{avail}"
        # Phase 7: feature flag 关闭的工具不执行（紧急下线）
        from app.feature_flag import is_tool_enabled
        if not is_tool_enabled(prep["tool"]):
            return f"工具 {prep['tool']} 已被禁用（feature flag）"
        if meta.is_subflow:
            local = {"tool_args": prep["args"]}      # 子流独立 shared
            meta.impl.run(local)
            return local.get("tool_result", "(子流无输出)")
        return meta.impl(prep["args"])

    def post(self, shared, prep, result):
        audit(shared, "tool_executed", tool=prep["tool"], result=str(result)[:200])
        hist = shared.setdefault("history", [])
        hist.append({"role": "assistant", "content": f"调用工具 {prep['tool']}({prep['args']})"})
        # 工具结果用 user 角色回传（Anthropic 仅认 user/assistant；OpenAI 的 "tool" 角色会被丢弃，导致 LLM 看不到结果）
        hist.append({"role": "user", "content": f"工具 {prep['tool']} 返回：{result}"})
        shared["tool_result"] = result
        shared["last_tool_args"] = str(prep["args"])   # 供 DecideAction 防重复
        return "default"
