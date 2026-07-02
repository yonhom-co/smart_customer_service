"""客服 Guardrail：拦截非业务问题与敏感话题，转人工。

在 SkillRouter 之前执行：
- 非业务问题（闲聊/与能良无关）→ 转人工，不走 skill
- 敏感话题（政治/违规/投诉举报）→ 转人工
- 正常业务问题 → 放行进 SkillRouter
"""
from __future__ import annotations

import re

from pocketflow import Node

from app.audit import audit

# 敏感/违规关键词（示例，真实环境扩充）
SENSITIVE_PATTERNS = [
    r"政治", r"政府", r"领导人", r"反动",
    r"诈骗", r"洗钱", r"违规", r"举报.*违法",
    r"色情", r"赌博", r"毒品",
]
SENSITIVE_RE = re.compile("|".join(SENSITIVE_PATTERNS))

# 明显非业务（纯闲聊/问候以外的不相关）
NON_BUSINESS_HINTS = [
    "讲个笑话", "写首诗", "陪我聊天", "你是谁造的", "今天天气",
]


class GuardrailNode(Node):
    """客服护栏：拦截敏感/非业务，转人工；否则放行。"""

    def prep(self, shared):
        return shared.get("user_input", "")

    def exec(self, text: str) -> str:
        if SENSITIVE_RE.search(text):
            return "human"
        for hint in NON_BUSINESS_HINTS:
            if hint in text:
                return "human"
        return "pass"

    def post(self, shared, text, decision: str) -> str:
        audit(shared, "guardrail", decision=decision, text=text[:40])
        if decision == "human":
            shared["reply"] = (
                "抱歉，您的问题超出客服服务范围或涉及敏感内容，已为您转接人工客服。"
            )
        return decision
