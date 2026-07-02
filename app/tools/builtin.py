"""内置 mock 工具（Phase 1 演示）。

- query_order / calc_refund : 普通 callable
- create_refund             : Flow IS Node 子流（演示多步子任务嵌入：记录退款 → 通知用户）
"""
from __future__ import annotations

import json

from pocketflow import Flow, Node

from app.tools.registry import ToolRegistry, ToolMeta


def search_knowledge(args: dict) -> str:
    """检索知识库（商品/FAQ/规则）。委托给 agentic_rag 的实现，避免循环导入。"""
    from app.nodes.agentic_rag import search_knowledge as _sk
    return _sk(args)


def query_data(args: dict) -> str:
    """自然语言查经营数据（Text2SQL）。委托给 text2sql，用 AgentLoop 共享的 LLM。"""
    from app.nodes.text2sql import text2sql
    # 工具调用是单次的，这里需要一个 LLM 实例；复用全局（mock 时为 mock，live 时真实）
    from app.llm.client import get_llm
    question = args.get("query", "")
    result = text2sql(get_llm(), question, max_rounds=2)
    if not result.ok:
        return f"查询失败：{result.error}"
    return result.to_text()


def generate_report(args: dict) -> str:
    """生成经营报表（日报/品类分析）。委托给 report，含 LLM 解读。"""
    from app.nodes.report import generate_report as _gr
    from app.llm.client import get_llm
    return _gr(args, get_llm())


def query_order(args: dict) -> str:
    """查询订单详情（金额/状态/SKU 等），优先查经营数据库 orders 表。

    数据库未命中时回退到内置 legacy mock（仅 order_id='123'，兼容 Phase 1 退款 demo；
    不计入经营统计，保持 orders 表为纯真实数据）。
    """
    import sqlite3
    from app.sql.schema import DB_PATH, init_db

    order_id = str(args.get("order_id", "")).strip()
    if not order_id:
        return "请提供订单号"
    # 库未初始化则建（兼容 demo 脚本未显式 init_db 的情况）
    if not DB_PATH.exists():
        init_db()
    conn = sqlite3.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT order_id, platform, sku, qty, amount, status, paid_at, customer "
            "FROM orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
    finally:
        conn.close()
    if row:
        return json.dumps({
            "order_id": row[0], "platform": row[1], "sku": row[2], "qty": row[3],
            "amount": row[4], "status": row[5], "paid_at": row[6], "customer": row[7],
        }, ensure_ascii=False)
    # DB 未命中：回退 legacy mock（仅 '123'，兼容 Phase 1 退款 demo）
    legacy = {
        "123": {"order_id": "123", "sku": "手机-XYZ", "amount": 2999,
                "status": "已签收", "paid_at": "2026-06-20"},
    }
    o = legacy.get(order_id)
    return json.dumps(o, ensure_ascii=False) if o else f"订单 {order_id} 不存在"


def calc_refund(args: dict) -> str:
    """计算订单可退款金额（mock：全额退款）。"""
    return f"订单 {args.get('order_id')} 可退款金额 2999 元（全额）"


class _RecordRefundNode(Node):
    """子流第 1 步：记录退款单。"""

    def prep(self, shared):
        return shared.get("tool_args", {})

    def exec(self, args):
        return f"REFUND-{args.get('order_id', '?')}-001"

    def post(self, shared, _prep, refund_id):
        shared["refund_id"] = refund_id
        return "default"


class _NotifyNode(Node):
    """子流第 2 步：通知用户。"""

    def prep(self, shared):
        return shared.get("refund_id", "?")

    def exec(self, refund_id):
        return f"已通知用户退款单 {refund_id}，48h 内到账"

    def post(self, shared, _prep, msg):
        shared["tool_result"] = f"退款已创建：{shared.get('refund_id')}；{msg}"
        return "default"


def build_create_refund_subflow() -> Flow:
    """退款创建子流：记录退款单 → 通知用户（演示 Flow IS Node）。"""
    rec, notify = _RecordRefundNode(), _NotifyNode()
    rec >> notify
    return Flow(start=rec)


def default_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register("query_order", "查询订单详情（金额/状态/SKU）",
                 {"order_id": "订单号"}, query_order)
    reg.register("calc_refund", "计算订单可退款金额",
                 {"order_id": "订单号"}, calc_refund)
    reg.register("create_refund", "创建退款单并通知用户（高风险，子流）",
                 {"order_id": "订单号"}, build_create_refund_subflow())
    # Phase 2: RAG 检索工具（知识库问答）
    reg.register("search_knowledge", "检索知识库（商品参数/退换货FAQ/平台规则）",
                 {"query": "查询词"}, search_knowledge)
    # Phase 3: Text2SQL 数据查询工具（只读，自然语言查经营数据）
    reg.register("query_data", "查询经营数据（销量/库存/销售额/退款率等，自然语言转SQL）",
                 {"query": "自然语言查询"}, query_data)
    # 报表生成工具（只读，多查询聚合+LLM解读）
    reg.register("generate_report", "生成经营报表（日报：销量/销售额/退款率/毛利/库存预警；品类分析：各品类占比/TOP商品）",
                 {"type": "daily 或 category"}, generate_report)
    # Phase 4: 业务工具集（写操作，必须经 RiskGate 确认）
    from app.tools.business import register_business_tools
    register_business_tools(reg)
    return reg
