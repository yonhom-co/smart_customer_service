"""AskHuman：HITL 中断与恢复。

- 默认 stdin 交互（CLI / live 模式）
- 测试通过 shared['human_decisions'] 队列注入（脚本化）
返回 action: "approved" / "rejected"
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit


class AskHuman(Node):
    def prep(self, shared):
        return {"tool_call": shared.get("tool_call", {}), "decisions": shared.get("human_decisions")}

    def exec(self, prep):
        decisions = prep["decisions"]
        if decisions:
            return decisions.pop(0) if decisions else "rejected"
        tc = prep["tool_call"]
        ans = input(f"⚠️ 高风险操作待确认：{tc.get('tool')}({tc.get('args')})\n批准? (y/n): ").strip().lower()
        return "approved" if ans in ("y", "yes", "是") else "rejected"

    def post(self, shared, prep, decision):
        audit(shared, "human_confirm", tool=prep["tool_call"].get("tool"), decision=decision)
        shared["last_human_decision"] = decision
        return decision
