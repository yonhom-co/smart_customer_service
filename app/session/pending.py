"""异步 HITL 暂停异常。

AskHuman 无预填决策时抛 PendingConfirmationError，携带待确认项信息。
外层 Runner 捕获 → 持久化 pending → 返回 awaiting_confirmation 状态。
用户 /decide 后注入决策重跑恢复。
"""
from __future__ import annotations

from app.session.store import PendingConfirmation


class PendingConfirmationError(Exception):
    """flow 因待人工确认而暂停。"""

    def __init__(self, pending: PendingConfirmation):
        self.pending = pending
        super().__init__(f"待确认: {pending.tool}({pending.args})")
