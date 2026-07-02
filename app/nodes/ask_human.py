"""AskHuman：HITL 中断与恢复。

三种模式（按 shared 状态自动选择）：
1. 有预填决策队列（human_decisions）→ 直接用（测试/CLI/恢复重跑）
2. 无预填决策且 shared['interactive']=False（Web 默认）→ 抛 PendingConfirmationError 暂停
3. 无预填决策且 interactive=True → stdin 交互（CLI live 模式）
返回 action: "approved" / "rejected"
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.security.risk import risk_level_of
from app.session.pending import PendingConfirmationError
from app.session.store import PendingConfirmation


class AskHuman(Node):
    def prep(self, shared):
        return {
            "tool_call": shared.get("tool_call", {}),
            "decisions": shared.get("human_decisions"),
            "interactive": shared.get("interactive", False),
            "skill": (shared.get("loaded_skills") or [""])[-1],
            "domain": shared.get("chosen_domain", ""),
        }

    def exec(self, prep):
        decisions = prep["decisions"]
        if decisions:
            return decisions.pop(0) if decisions else "rejected"
        if prep["interactive"]:
            tc = prep["tool_call"]
            ans = input(f"⚠️ 高风险操作待确认：{tc.get('tool')}({tc.get('args')})\n批准? (y/n): ").strip().lower()
            return "approved" if ans in ("y", "yes", "是") else "rejected"
        # Web 模式：无预填决策 → 抛异常暂停
        tc = prep["tool_call"]
        pending = PendingConfirmation(
            tool=tc.get("tool", ""), args=tc.get("args", {}),
            risk_level=risk_level_of(tc.get("tool", "")),
            skill=prep["skill"], domain=prep["domain"],
        )
        raise PendingConfirmationError(pending)

    def post(self, shared, prep, decision):
        audit(shared, "human_confirm", tool=prep["tool_call"].get("tool"), decision=decision)
        shared["last_human_decision"] = decision
        return decision
