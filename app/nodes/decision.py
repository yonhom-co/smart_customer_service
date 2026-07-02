"""决策节点（类 Claude Code 的 hub）。

- SkillRouter  : 粗路由——选 skill 加载 / 直接回复 / 结束（扫描 skills/ 索引拼 Prompt）
- DecideAction  : 细路由——依据已加载 skill 步骤与历史，决定下一步工具调用或结束
                  （无 skill 命中时即"兜底路由"，按工具名直连代码节点）
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.llm.client import LLMClient
from app.skills import load_skill_index
from app.tools.registry import ToolRegistry


class SkillRouter(Node):
    """扫描 skills/ 生成索引，拼进 Prompt，让 LLM 选 skill 或直接回复。"""

    def __init__(self, llm: LLMClient, max_retries: int = 2, wait: int = 1):
        super().__init__(max_retries, wait)
        self.llm = llm

    def prep(self, shared):
        idx = load_skill_index()          # 每次调用都扫描 → 支持热加载
        shared["skill_index"] = idx
        return {"user_input": shared.get("user_input", ""), "skills": idx}

    def exec(self, prep):
        skill_list = "\n".join(f"- {s.name}: {s.description}" for s in prep["skills"]) or "(无)"
        system = (
            "你是能良电商AI中台的路由器。根据用户请求选择一个 skill 加载，或直接回复。\n"
            f"可用 skills:\n{skill_list}\n\n"
            '返回 JSON: {"action":"skill","skill":"<name>"} 或 {"action":"done","reply":"..."}'
        )
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": prep["user_input"]}]
        return self.llm.chat_json(msgs)

    def post(self, shared, prep, decision):
        action = decision.get("action", "done")
        if action == "skill":
            shared["chosen_skill"] = decision.get("skill")
            audit(shared, "skill_selected", skill=decision.get("skill"))
            return "skill"
        shared["reply"] = decision.get("reply", "(无回复)")
        audit(shared, "router_done")
        return "done"


class DecideAction(Node):
    """细路由：依据已加载 skill 步骤 + 历史 + 工具表，决定下一步工具或结束。"""

    def __init__(self, llm: LLMClient, registry: ToolRegistry, max_retries: int = 2, wait: int = 1):
        super().__init__(max_retries, wait)
        self.llm = llm
        self.registry = registry

    def prep(self, shared):
        return shared

    def exec(self, shared):
        bodies = shared.get("skill_bodies", {})
        skill_ctx = "".join(f"\n## 已加载 skill: {n}\n{b}\n" for n, b in bodies.items()) or "(无 skill)"
        tools = self.registry.tool_list_text()
        history = shared.get("history", [])
        last_tool = shared.get("tool_call", {}).get("tool")
        system = (
            "你是能良电商AI中台的执行决策器。依据已加载 skill 的步骤与历史，"
            "决定下一步工具调用或结束。"
            f"{skill_ctx}\n可用工具:\n{tools}\n\n"
            "重要规则：\n"
            "1. 当上一步工具已返回完整结果，直接 action=done 并基于结果给出最终回复，不要重复调用同一工具。\n"
            "2. 只有需要新信息或新操作时才继续调用工具，且不重复相同调用。\n"
            '返回 JSON: {"action":"tool","tool":"<name>","args":{...}} '
            '或 {"action":"done","reply":"..."}'
        )
        msgs = [{"role": "system", "content": system}] + list(history)
        decision = self.llm.chat_json(msgs)
        # 代码级防重复：连续两次同一工具同一参数 → 强制结束，避免空转浪费 API
        if decision.get("action") == "tool":
            cur_tool = decision.get("tool")
            cur_args = str(decision.get("args", {}))
            if cur_tool == last_tool and cur_args == str(shared.get("last_tool_args", "")):
                decision = {"action": "done", "reply": shared.get("tool_result", "(已完成)")}
        return decision

    def post(self, shared, _prep, decision):
        shared["step_count"] = shared.get("step_count", 0) + 1
        action = decision.get("action", "done")
        # 防失控：超过最大步数强制结束
        if shared["step_count"] > shared.get("max_steps", 8):
            shared["reply"] = decision.get("reply", "(达到最大步数，结束)")
            audit(shared, "max_steps_reached")
            return "done"
        if action == "tool":
            shared["tool_call"] = {"tool": decision.get("tool"), "args": decision.get("args", {})}
            audit(shared, "tool_decided", tool=decision.get("tool"))
            return "tool"
        if action == "skill":
            shared["chosen_skill"] = decision.get("skill")
            audit(shared, "skill_selected", skill=decision.get("skill"))
            return "skill"
        shared["reply"] = decision.get("reply", "(无回复)")
        audit(shared, "decide_done")
        return "done"
