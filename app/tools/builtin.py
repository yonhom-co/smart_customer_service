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
    """查询订单：按 order_id 精确查单条，或按 product_name 模糊查多条。

    product_name 会对 product 表的 name/brand/category 做 LIKE 模糊匹配
    （如「耳机」匹配品类、「星耀」匹配品牌、「X9」匹配名称），JOIN orders 返回订单列表。

    数据库未命中 order_id 时回退到内置 legacy mock（仅 order_id='123'，
    兼容 Phase 1 退款 demo；不计入经营统计，保持 orders 表为纯真实数据）。
    """
    import sqlite3
    from app.sql.schema import DB_PATH, init_db

    order_id = str(args.get("order_id", "")).strip()
    product_name = str(args.get("product_name", "")).strip()
    if not order_id and not product_name:
        return "请提供订单号或产品名"
    # 库未初始化则建（兼容 demo 脚本未显式 init_db 的情况）
    if not DB_PATH.exists():
        init_db()

    def _row_to_dict(r):
        return {
            "order_id": r[0], "platform": r[1], "sku": r[2], "qty": r[3],
            "amount": r[4], "status": r[5], "paid_at": r[6], "customer": r[7],
        }

    conn = sqlite3.connect(DB_PATH)
    try:
        if order_id:
            # 精确查询（优先于模糊）
            row = conn.execute(
                "SELECT order_id, platform, sku, qty, amount, status, paid_at, customer "
                "FROM orders WHERE order_id = ?",
                (order_id,),
            ).fetchone()
            if row:
                return json.dumps(_row_to_dict(row), ensure_ascii=False)
        # 产品名模糊查询：LIKE 字面匹配优先，空则 embedding 语义兜底
        if product_name:
            like = f"%{product_name}%"
            rows = conn.execute(
                "SELECT o.order_id, o.platform, o.sku, o.qty, o.amount, o.status, o.paid_at, o.customer "
                "FROM orders o JOIN product p ON o.sku = p.sku "
                "WHERE p.sku LIKE ? COLLATE NOCASE OR p.name LIKE ? COLLATE NOCASE "
                "OR p.brand LIKE ? COLLATE NOCASE OR p.category LIKE ? COLLATE NOCASE "
                "ORDER BY o.paid_at DESC",
                (like, like, like, like),
            ).fetchall()
            # LIKE 未命中 → embedding 语义兜底（口语/同义词/错别字，如「充电头」→「充电器」）
            if not rows:
                from app.rag.product_index import semantic_match_skus
                skus = semantic_match_skus(product_name)
                if skus:
                    placeholders = ",".join("?" for _ in skus)
                    rows = conn.execute(
                        "SELECT order_id, platform, sku, qty, amount, status, paid_at, customer "
                        f"FROM orders WHERE sku IN ({placeholders}) ORDER BY paid_at DESC",
                        skus,
                    ).fetchall()
            if rows:
                return json.dumps([_row_to_dict(r) for r in rows], ensure_ascii=False)
            return f"未找到产品「{product_name}」相关的订单"
        # order_id 精确查询未命中：回退 legacy mock（仅 '123'，兼容 Phase 1 退款 demo）
    finally:
        conn.close()
    legacy = {
        "123": {"order_id": "123", "sku": "手机-XYZ", "amount": 2999,
                "status": "已签收", "paid_at": "2026-06-20"},
    }
    o = legacy.get(order_id)
    return json.dumps(o, ensure_ascii=False) if o else f"订单 {order_id} 不存在"


def calc_refund(args: dict) -> str:
    """计算订单可退款金额，校验退款条件（订单存在/已签收/未退款/售后期内）。"""
    import sqlite3
    from datetime import date, timedelta
    from app.config import load_config
    from app.sql.schema import DB_PATH

    order_id = str(args.get("order_id", "")).strip()
    if not order_id:
        return "请提供订单号"
    conn = sqlite3.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT amount, status, paid_at FROM orders WHERE order_id = ?", (order_id,)
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return f"订单 {order_id} 不存在，无法计算退款"
    amount, status, paid_at = row
    if status == "已退款":
        return f"订单 {order_id} 已退款，不可重复退款"
    if status != "已签收":
        return f"订单 {order_id} 状态为「{status}」，仅「已签收」订单可退"
    # 售后期校验
    period = int(load_config().get("security", {}).get("refund_period_days", 90))
    try:
        paid = date.fromisoformat(paid_at)
        if date.today() > paid + timedelta(days=period):
            return f"订单 {order_id} 已过 {period} 天售后期，不可退"
    except (ValueError, TypeError):
        pass  # paid_at 格式异常则跳过售后期校验
    return f"订单 {order_id} 可退款金额 {amount} 元（全额）"


class _RecordRefundNode(Node):
    """子流第 1 步：记录退款单（写 refund 表 + 更新订单状态为已退款）。"""

    def prep(self, shared):
        return shared.get("tool_args", {})

    def exec(self, args):
        import sqlite3
        from datetime import date
        from app.sql.schema import DB_PATH

        order_id = str(args.get("order_id", "")).strip()
        reason = args.get("reason") or "用户申请"
        conn = sqlite3.connect(DB_PATH)
        try:
            row = conn.execute(
                "SELECT amount, status FROM orders WHERE order_id = ?", (order_id,)
            ).fetchone()
            if not row:
                return f"订单 {order_id} 不存在，无法创建退款"
            amount, status = row
            if status == "已退款":
                return f"订单 {order_id} 已退款，不可重复退款"
            # 生成 refund_id：R + YYYYMMDD + 当日序号（对齐示例 R20260615）
            today = date.today()
            prefix = f"R{today.strftime('%Y%m%d')}"
            count = conn.execute(
                "SELECT COUNT(*) FROM refund WHERE refund_id LIKE ?", (f"{prefix}%",)
            ).fetchone()[0]
            refund_id = f"{prefix}{count + 1:03d}"
            conn.execute(
                "INSERT INTO refund (refund_id, order_id, amount, reason, refunded_at) "
                "VALUES (?,?,?,?,?)",
                (refund_id, order_id, amount, reason, today.isoformat()),
            )
            conn.execute("UPDATE orders SET status = '已退款' WHERE order_id = ?", (order_id,))
            conn.commit()
            return refund_id
        finally:
            conn.close()

    def post(self, shared, _prep, result):
        shared["refund_id"] = result  # refund_id 或错误信息
        return "default"


class _NotifyNode(Node):
    """子流第 2 步：通知用户。"""

    def prep(self, shared):
        return shared.get("refund_id", "?")

    def exec(self, refund_id):
        # refund_id 形如 R20260703001 才算成功，否则是错误信息不通知
        if isinstance(refund_id, str) and refund_id.startswith("R"):
            return f"已通知用户退款单 {refund_id}，48h 内到账"
        return ""

    def post(self, shared, _prep, msg):
        refund_id = shared.get("refund_id", "")
        if refund_id.startswith("R") and msg:
            shared["tool_result"] = f"退款已创建：{refund_id}；{msg}"
        else:
            shared["tool_result"] = refund_id  # 错误信息（订单不存在/已退款等）
        return "default"


def build_create_refund_subflow() -> Flow:
    """退款创建子流：记录退款单 → 通知用户（演示 Flow IS Node）。"""
    rec, notify = _RecordRefundNode(), _NotifyNode()
    rec >> notify
    return Flow(start=rec)


def default_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register("query_order", "查询订单详情（金额/状态/SKU）：按订单号精确查，或按产品名/品牌/品类模糊查",
                 {"order_id": "订单号（可选，精确查询）",
                  "product_name": "产品名/品牌/品类（可选，模糊查询）"}, query_order)
    reg.register("calc_refund", "计算订单可退款金额",
                 {"order_id": "订单号"}, calc_refund)
    reg.register("create_refund", "创建退款单并通知用户（高风险，子流，必须经人工确认）",
                 {"order_id": "订单号", "reason": "退款原因（可选，默认用户申请）"}, build_create_refund_subflow())
    # Phase 2: RAG 检索工具（知识库问答）
    reg.register("search_knowledge", "检索知识库（商品参数/退换货FAQ/平台规则）",
                 {"query": "查询词"}, search_knowledge)
    # Phase 3: Text2SQL 数据查询工具（只读，自然语言查经营数据）
    reg.register("query_data", "查询经营数据（销量/销售额/库存/退款率/毛利/品类统计等，自然语言转SQL）。所有经营数据查询一律用本工具",
                 {"query": "自然语言查询"}, query_data)
    # 报表生成工具（只读，多查询聚合+LLM解读）
    reg.register("generate_report", "生成经营报表（日报：销量/销售额/退款率/毛利/库存预警；品类分析：各品类占比/TOP商品）",
                 {"type": "daily 或 category"}, generate_report)
    # Phase 4: 业务工具集（写操作，必须经 RiskGate 确认）
    from app.tools.business import register_business_tools
    register_business_tools(reg)
    return reg
