"""权限分级：角色 → 可触发的工具集。

权限矩阵（对齐 JD"权限分级"）：
- customer_service（客服）: 只读 + 退款流程（含 create_refund 发起，audit 强制 HITL）
- operator（运营）: 客服权限 + 改价/上下架/补货/报活动/报表
- supervisor（主管）: 全部权限

create_refund 所有角色均可发起（发起权），risk_level=audit 强制人工确认（HITL）。
演示简化：审批角色未严格限制；生产应限制仅 supervisor 可批准退款。

越权调用被拦截：RiskGate 调用 check_permission，无权 → 拒绝执行。
"""
from __future__ import annotations

# 角色 → 允许的工具集
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "customer_service": {
        "query_order", "calc_refund", "create_refund", "search_knowledge", "query_data", "generate_report",
    },
    "operator": {
        # 含客服权限
        "query_order", "calc_refund", "create_refund", "search_knowledge", "query_data", "generate_report",
        "change_price", "publish_product", "restock", "apply_promotion",
    },
    "supervisor": {
        # 全部权限
        "query_order", "calc_refund", "create_refund", "search_knowledge", "query_data",
        "generate_report", "change_price", "publish_product", "restock", "apply_promotion",
    },
}

DEFAULT_ROLE = "operator"


def allowed_tools(role: str) -> set[str]:
    """该角色允许的工具集。"""
    return ROLE_PERMISSIONS.get(role, set())


def check_permission(role: str, tool: str) -> bool:
    """校验角色是否有权调用该工具。"""
    return tool in allowed_tools(role)
