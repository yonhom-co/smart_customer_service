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
    """工具执行前拦截：先注册校验、再权限、后风险。

    返回 action:
      - not_found : 工具未注册（LLM 编造的工具名，如 update_price），不执行
      - denied    : 越权，拒绝执行（不进 AskHuman）
      - ask       : 高风险，需 AskHuman 确认
      - proceed   : 放行执行
    """

    def __init__(self, registry, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        self.registry = registry

    def prep(self, shared):
        tc = shared.get("tool_call") or {}
        role = shared.get("role", DEFAULT_ROLE)
        return {"tool": tc.get("tool", ""), "role": role}

    def exec(self, prep) -> str:
        tool, role = prep["tool"], prep["role"]
        # 0. 注册校验：防 LLM 编造工具名（不在注册表里的一律拦截，不执行）
        if tool not in self.registry.names():
            return "not_found"
        # 1. 权限校验（先于风险）
        if not check_permission(role, tool):
            return "denied"
        # 2. 风险分级
        return "ask" if requires_human(tool) else "proceed"

    def post(self, shared, prep, decision: str) -> str:
        audit(shared, "risk_gate", tool=prep["tool"], decision=decision,
              level=risk_level_of(prep["tool"]), role=prep["role"])
        # proceed/ask 进 ToolExec，由它写历史；not_found/denied 不执行工具，
        # 需自行把拒绝/纠正原因写入 history，让 DecideAction 下一轮看到并改用真工具重试
        if decision == "not_found":
            msg = (f"工具「{prep['tool']}」不存在——严禁编造工具名。"
                   f"只能从已注册工具中选择一个重新调用：{', '.join(self.registry.names())}")
        elif decision == "denied":
            msg = f"权限不足：角色 {prep['role']} 无权调用 {prep['tool']}"
        else:
            return decision
        shared["tool_result"] = msg
        args = (shared.get("tool_call") or {}).get("args", {})
        hist = shared.setdefault("history", [])
        hist.append({"role": "assistant", "content": f"调用工具 {prep['tool']}({args})"})
        hist.append({"role": "user", "content": f"工具 {prep['tool']} 返回：{msg}"})
        return decision
