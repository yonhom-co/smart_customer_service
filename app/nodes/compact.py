"""CompactHistory：上下文超阈值时压缩历史（保留首条 + 摘要 + 最近 N 轮）。"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.config import load_config


def estimate_tokens(messages: list[dict]) -> int:
    """粗略 token 估算（中文约 1 字 ≈ 1-2 token，这里 len/3 偏保守）。"""
    return sum(len(m.get("content", "")) for m in messages) // 3 + 1


class CompactHistory(Node):
    def __init__(self, max_tokens=None, keep_recent=None, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        cfg = load_config()["agent"]
        self.max_tokens = max_tokens or cfg["history_max_tokens"]
        self.keep_recent = keep_recent or cfg["history_keep_recent"]

    def prep(self, shared):
        return shared.get("history", [])

    def exec(self, history):
        return estimate_tokens(history) > self.max_tokens

    def post(self, shared, history, should_compact):
        if not should_compact or len(history) <= self.keep_recent:
            return "default"
        keep = self.keep_recent
        head = history[:1]
        tail = history[-keep:]
        middle = history[1:-keep] if len(history) > keep + 1 else []
        tools = [m["content"] for m in middle if m.get("role") == "assistant"]
        summary = {
            "role": "system",
            "content": f"[上下文已压缩] 此前 {len(middle)} 条消息，含工具调用: {'; '.join(tools)[:300]}",
        }
        shared["history"] = head + [summary] + tail
        audit(shared, "history_compacted", dropped=len(middle), tokens_now=estimate_tokens(shared["history"]))
        return "default"
