"""组装 Agent Loop（类 Claude Code 架构，混合方案）。

  SkillRouter ──"skill"──► SkillExec ──► DecideAction ◄──────────────┐
     │"done"                       │ "tool"        │ "tool"            │
     ▼                             ▼               │                    │
    (end)                       RiskGate ─"proceed"─► ToolExec ─► Compact ┘
                                  │"ask"
                                  ▼
                               AskHuman ─"approved"─► ToolExec ─► Compact ─► DecideAction
                                  │"rejected"────────► Compact ─► DecideAction

  DecideAction ──"done"──► (end)        （"skill" → SkillExec 中途加载新 skill）
"""
from __future__ import annotations

from pocketflow import Flow, Node

from app.llm.client import LLMClient
from app.nodes.ask_human import AskHuman
from app.nodes.compact import CompactHistory
from app.nodes.decision import DecideAction, SkillRouter
from app.nodes.guardrail import GuardrailNode
from app.nodes.skill_exec import SkillExec
from app.nodes.tool_exec import ToolExec
from app.security.risk import RiskGate
from app.tools.builtin import default_registry
from app.tools.registry import ToolRegistry


class _EndNode(Node):
    """无后继的终节点：返回后 Flow 自然结束（不触发"action 未找到"告警）。"""

    def post(self, shared, prep, exec_res):
        return "default"


def build_agent_flow(llm: LLMClient, registry: ToolRegistry | None = None) -> tuple[Flow, ToolRegistry]:
    """构建 Agent Loop。返回 (flow, registry)。"""
    registry = registry or default_registry()

    router = SkillRouter(llm)
    skill_exec = SkillExec()
    decide = DecideAction(llm, registry)
    risk = RiskGate(registry)
    ask = AskHuman()
    tool = ToolExec(registry)
    compact = CompactHistory()
    guardrail = GuardrailNode()
    end = _EndNode()

    # Guardrail 在最前：拦截敏感/非业务 → 转人工；否则进路由
    guardrail - "pass" >> router
    guardrail - "human" >> end    # 敏感/非业务 → 直接转人工回复

    # 二级路由
    router - "skill" >> skill_exec
    router - "done" >> end

    # skill 加载后进入细路由
    skill_exec >> decide

    # 细路由：工具 / skill / 结束
    decide - "tool" >> risk
    decide - "skill" >> skill_exec
    decide - "done" >> end

    # 风险门 → 放行 / 人工确认 / 越权拒绝 / 编造工具名拦截
    risk - "proceed" >> tool
    risk - "ask" >> ask
    risk - "denied" >> compact     # 越权：拒绝执行，回主循环
    risk - "not_found" >> compact # 工具名是 LLM 编造的：不执行，回主循环让其用真工具重试
    ask - "approved" >> tool
    ask - "rejected" >> compact    # 拒绝确认：不执行，回主循环

    # 工具执行后压缩历史，回到细路由
    tool >> compact
    compact >> decide

    return Flow(start=guardrail), registry


def new_shared(user_input: str, human_decisions: list | None = None,
               max_steps: int = 8, role: str = "operator", session_id: str | None = None) -> dict:
    """初始化运行时 shared store。role 控制权限；session_id 串联 trace。"""
    import time as _t
    return {
        "user_input": user_input,
        "history": [{"role": "user", "content": user_input}],
        "skill_bodies": {},
        "loaded_skills": [],
        "skill_index": [],
        "tool_call": {},
        "tool_result": "",
        "reply": "",
        "audit": [],
        "step_count": 0,
        "max_steps": max_steps,
        "human_decisions": human_decisions if human_decisions is not None else [],
        "role": role,
        "session_id": session_id or f"s{_t.strftime('%y%m%d%H%M%S')}",
    }
