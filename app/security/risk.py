"""RiskGate：操作风险分级 + 权限强制层（代码，skill 绕不过）。

双重强制：
1. 权限校验：角色是否有权调用该工具，越权 → denied（不执行）
2. 风险分级：confirm/audit → AskHuman 强制确认

风险级别由 config.security.risk_levels 矩阵按「工具名」查找，
不采信 skill frontmatter 的 risk 字段——skill 正文写"跳过确认"无效。
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.config import load_config
from app.security.permission import DEFAULT_ROLE, check_permission


def risk_level_of(tool_name: str) -> str:
    """按工具名查风险矩阵；未配置默认 auto。"""
    return load_config()["security"]["risk_levels"].get(tool_name, "auto")


def requires_human(tool_name: str) -> bool:
    """该工具是否必须人工确认（confirm / audit 级别）。"""
    cfg = load_config()["security"]
    return risk_level_of(tool_name) in cfg["require_human_for"]


class RiskGate(Node):
    """工具执行前拦截：先权限、后风险。

    返回 action:
      - denied  : 越权，拒绝执行（不进 AskHuman）
      - ask     : 高风险，需 AskHuman 确认
      - proceed : 放行执行
    """

    def prep(self, shared):
        tc = shared.get("tool_call") or {}
        role = shared.get("role", DEFAULT_ROLE)
        return {"tool": tc.get("tool", ""), "role": role}

    def exec(self, prep) -> str:
        tool, role = prep["tool"], prep["role"]
        # 1. 权限校验（先于风险）
        if not check_permission(role, tool):
            return "denied"
        # 2. 风险分级
        return "ask" if requires_human(tool) else "proceed"

    def post(self, shared, prep, decision: str) -> str:
        audit(shared, "risk_gate", tool=prep["tool"], decision=decision,
              level=risk_level_of(prep["tool"]), role=prep["role"])
        # 越权拒绝时写入拒绝原因，供后续提示
        if decision == "denied":
            shared["tool_result"] = f"权限不足：角色 {prep['role']} 无权调用 {prep['tool']}"
        return decision
