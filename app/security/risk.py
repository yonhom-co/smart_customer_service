"""RiskGate：操作风险分级强制层（代码，skill 绕不过）。

风险级别由 config.security.risk_levels 矩阵按「工具名」查找，
不采信 skill frontmatter 的 risk 字段——skill 正文写"跳过确认"无效。
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.config import load_config


def risk_level_of(tool_name: str) -> str:
    """按工具名查风险矩阵；未配置默认 auto。"""
    return load_config()["security"]["risk_levels"].get(tool_name, "auto")


def requires_human(tool_name: str) -> bool:
    """该工具是否必须人工确认（confirm / audit 级别）。"""
    cfg = load_config()["security"]
    return risk_level_of(tool_name) in cfg["require_human_for"]


class RiskGate(Node):
    """工具执行前拦截：高风险 → AskHuman，否则放行。"""

    def prep(self, shared):
        tc = shared.get("tool_call") or {}
        return tc.get("tool", "")

    def exec(self, tool_name: str) -> str:
        return "ask" if requires_human(tool_name) else "proceed"

    def post(self, shared, tool_name: str, decision: str) -> str:
        audit(shared, "risk_gate", tool=tool_name, decision=decision, level=risk_level_of(tool_name))
        return decision
