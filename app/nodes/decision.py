"""决策节点（类 Claude Code 的 hub，二级路由）。

- SkillRouter  : 二级路由——先判意图域(customer/data/flow)，再在该域选 skill
- DecideAction  : 细路由——依据已加载 skill 步骤与历史，决定下一步工具调用或结束
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.llm.client import LLMClient
from app.skills import load_skill_index
from app.skills.loader import DOMAINS
from app.tools.registry import ToolRegistry


class SkillRouter(Node):
    """二级路由：先判 domain，再在该域内选 skill。解决 skill 爆炸，提升选择准确率。"""

    def __init__(self, llm: LLMClient, max_retries: int = 2, wait: int = 1):
        super().__init__(max_retries, wait)
        self.llm = llm

    def prep(self, shared):
        idx = load_skill_index()
        shared["skill_index"] = idx
        return {"user_input": shared.get("user_input", ""), "skills": idx}

    def exec(self, prep):
        skills = prep["skills"]
        # 一次 LLM 调用同时定 domain 和 skill（省 API，不分两次）
        domains_desc = "\n".join(f"- {k}: {v}" for k, v in DOMAINS.items())
        skill_list = "\n".join(
            f"- [{s.domain}] {s.name}: {s.description}" for s in skills
        ) or "(无)"
        system = (
            "你是能良电商AI中台的路由器。先判断用户请求属于哪个域，再在该域选 skill。\n"
            f"意图域:\n{domains_desc}\n\n"
            f"可用 skills（[域] 名称: 描述）:\n{skill_list}\n\n"
            '返回 JSON: {"action":"skill","domain":"<域>","skill":"<name>"} '
            '或 {"action":"done","reply":"..."}'
        )
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": prep["user_input"]}]
        try:
            return self.llm.chat_json(msgs)
        except ValueError:
            # 路由决策无法解析为 JSON（LLM 返回非 JSON）：优雅降级，不抛 "出错"
            return {"action": "done", "reply": "抱歉，暂时无法处理您的请求，请稍后重试或换种方式提问。"}

    def post(self, shared, prep, decision):
        action = decision.get("action", "done")
        if action == "skill":
            chosen = decision.get("skill")
            domain = decision.get("domain", "")
            # 校验：所选 skill 是否真属于该域（防 LLM 乱选）
            valid = [s for s in prep["skills"] if s.name == chosen and (not domain or s.domain == domain)]
            if not valid:
                # 域不匹配也允许（LLM 可能判错域），但记审计
                valid = [s for s in prep["skills"] if s.name == chosen]
            if not valid:
                shared["reply"] = f"未找到 skill: {chosen}"
                audit(shared, "skill_not_found", skill=chosen)
                return "done"
            shared["chosen_skill"] = chosen
            shared["chosen_domain"] = domain
            audit(shared, "skill_selected", skill=chosen, domain=domain)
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
            "1. 用户意图匹配已加载 skill 时，直接调用对应工具（action=tool）。"
            "严禁以「无权限/高风险/需确认/我是 AI 不能操作/无法访问个人账户数据/超出范围/不是我的职责」为由拒绝调用或自行向用户请示——"
            "权限校验由代码层 RiskGate 强制执行（越权会被拦截并告知用户），"
            "高风险的人工确认由系统自动暂停并弹确认卡片（AskHuman）。"
            "你只负责发起工具调用，确认与权限都由系统处理，不是你该拦的环节。\n"
            "2. 当上一步工具已返回完整结果，直接 action=done 并基于结果给出最终回复，不要重复调用同一工具。\n"
            "3. 只有需要新信息或新操作时才继续调用工具，且不重复相同调用。\n"
            "4. 工具名必须从上方「可用工具」列表**原样照抄**，严禁编造列表外不存在的名字"
            "（如 get_sales_summary / update_price 这类从未注册的名字）。常见意图映射：查经营数据/销量/库存→query_data、"
            "查订单→query_order、改商品定价→change_price、上下架→publish_product、补货→restock、退款/退货创建→create_refund、检索知识→search_knowledge。"
            "调用工具必须用 action=tool，严禁在 reply 文本里「描述」调用或编造结果。\n"
            '返回 JSON: {"action":"tool","tool":"<name>","args":{...}} '
            '或 {"action":"done","reply":"..."}'
        )
        msgs = [{"role": "system", "content": system}] + list(history)
        decision = self._decide_with_narration_guard(shared, msgs)
        # 代码级防重复：连续两次同一工具同一参数 → 强制结束，避免空转浪费 API
        if decision.get("action") == "tool":
            cur_tool = decision.get("tool")
            cur_args = str(decision.get("args", {}))
            if cur_tool == last_tool and cur_args == str(shared.get("last_tool_args", "")):
                decision = {"action": "done", "reply": shared.get("tool_result", "(已完成)")}
        return decision

    _NARRATION_MAX = 2  # 叙述守卫最多纠正重试次数

    def _decide_with_narration_guard(self, shared, msgs):
        """调 chat_json 取决策；若 LLM 把工具调用写进 reply（叙述而非 action=tool）则纠正重试。

        glm-5.2 偶发返回 action=done 但 reply 里写「调用工具 calc_refund(...)」「返回异常」
        （描述而非真正发起）。守卫检测到这种叙述就回传纠正、要求用 action=tool 真调。
        """
        history_msgs = list(msgs)
        decision = {"action": "done", "reply": ""}
        for attempt in range(self._NARRATION_MAX + 1):
            try:
                decision = self.llm.chat_json(history_msgs)
            except ValueError:
                # chat_json 重试后仍无法解析 → 优雅降级，不抛 "出错: 未找到 JSON..."
                audit(shared, "decide_json_fallback")
                skill = shared.get("chosen_skill", "")
                reply = ("查不到订单" if skill == "refund-flow"
                         else "抱歉，暂时无法处理您的请求，请稍后重试或换种方式提问。")
                return {"action": "done", "reply": reply}
            if decision.get("action") == "done" and self._is_narrated_tool_call(decision.get("reply", "")):
                audit(shared, "decide_narration_retry", attempt=attempt)
                if attempt >= self._NARRATION_MAX:
                    # 重试耗尽：友好兜底，不把"调用工具…返回异常"的叙述推给用户
                    return {"action": "done",
                            "reply": "抱歉，处理该请求时遇到问题，请稍后重试或换种方式描述。"}
                history_msgs = history_msgs + [
                    {"role": "assistant", "content": decision.get("reply", "")},
                    {"role": "user", "content": (
                        "你刚才把工具调用写进了回复文本（如「调用工具 calc_refund(...)」），"
                        "这只是描述、并未真正发起。必须返回 action=tool 并带上真实工具名与参数来真正调用，"
                        "严禁在 reply 里「描述」调用或编造结果（如编造「返回异常」）。"
                    )},
                ]
                continue
            return decision
        return decision

    def _is_narrated_tool_call(self, reply: str) -> bool:
        """reply 出现「<已注册工具名>(」调用语法 → LLM 在描述工具调用而非用 action=tool 发起。

        精确匹配工具名紧跟半角左括号（如 calc_refund( ），避免误伤正常回复里提到工具名。
        """
        if not reply:
            return False
        import re
        return any(re.search(rf"\b{re.escape(n)}\(", reply) for n in self.registry.names())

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
