"""报表生成：多查询取数 → 聚合 → LLM 解读 → 结构化输出。

形态：generate_report 工具（接入 Agent Loop，只读 auto 免确认）。
取数用确定 SQL（不走 Text2SQL，省 API 且确定，符合"代码 Workflow 取数确定"）；
仅解读环节调 1 次 LLM 生成文字洞察。

报表类型：
- daily：经营日报（销量/销售额/退款率/库存预警/毛利）
- category：品类分析（各品类销量/销售额/毛利占比、TOP商品）
"""
from __future__ import annotations

import sqlite3
from datetime import date

from app.llm.client import LLMClient
from app.sql.catalog import metric_note
from app.sql.schema import DB_PATH


def _fetch(sql: str, params: tuple = ()) -> list[tuple]:
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _daily_metrics() -> dict:
    """经营日报取数（全量，示例数据为单月）。"""
    sales_qty = _fetch("SELECT COALESCE(SUM(qty),0) FROM orders WHERE status='已签收'")[0][0]
    sales_amount = _fetch("SELECT COALESCE(SUM(amount),0) FROM orders WHERE status IN ('已签收','已发货')")[0][0]
    total_orders = _fetch("SELECT COUNT(*) FROM orders")[0][0]
    refund_orders = _fetch("SELECT COUNT(*) FROM orders WHERE status='已退款'")[0][0]
    refund_rate = round(refund_orders / total_orders, 4) if total_orders else 0
    refund_amount = _fetch("SELECT COALESCE(SUM(amount),0) FROM refund")[0][0]
    gross_profit = _fetch(
        "SELECT COALESCE(SUM((p.price-p.cost)*o.qty),0) FROM orders o "
        "JOIN product p ON o.sku=p.sku WHERE o.status='已签收'"
    )[0][0]
    # 库存预警：库存 < 100 的 SKU
    low_stock = _fetch(
        "SELECT sku, platform, stock_qty FROM inventory WHERE stock_qty < 100 ORDER BY stock_qty"
    )
    return {
        "日期范围": "2026-06",
        "销量": sales_qty, "销售额": sales_amount,
        "退款率": f"{refund_rate:.1%}", "退款金额": refund_amount,
        "毛利": gross_profit, "低库存预警": low_stock,
    }


def _category_metrics() -> dict:
    """品类分析取数。"""
    by_cat = _fetch(
        "SELECT p.category, SUM(o.qty), SUM(o.amount), SUM((p.price-p.cost)*o.qty) "
        "FROM orders o JOIN product p ON o.sku=p.sku WHERE o.status='已签收' GROUP BY p.category"
    )
    top_products = _fetch(
        "SELECT p.name, SUM(o.qty) AS q, SUM(o.amount) AS amt FROM orders o "
        "JOIN product p ON o.sku=p.sku WHERE o.status='已签收' "
        "GROUP BY p.name ORDER BY q DESC LIMIT 5"
    )
    return {"品类汇总": by_cat, "TOP商品": top_products}


def _build_data_text(report_type: str, metrics: dict) -> str:
    """把取数结果拼成给 LLM 的数据文本。"""
    if report_type == "daily":
        lines = [
            f"日期范围: {metrics['日期范围']}",
            f"销量(已签收): {metrics['销量']} 件",
            f"销售额: {metrics['销售额']} 元",
            f"退款率: {metrics['退款率']}  退款金额: {metrics['退款金额']} 元",
            f"毛利: {metrics['毛利']} 元",
        ]
        if metrics["低库存预警"]:
            lines.append("低库存预警(<100):")
            for sku, plat, qty in metrics["低库存预警"]:
                lines.append(f"  - {sku} @ {plat}: {qty}")
        else:
            lines.append("低库存预警: 无")
        return "\n".join(lines)
    # category
    lines = ["各品类（已签收）销量/销售额/毛利："]
    for cat, qty, amt, profit in metrics["品类汇总"]:
        lines.append(f"  - {cat}: 销量{qty} 销售额{amt} 毛利{profit}")
    lines.append("\nTOP商品（按销量）：")
    for name, q, amt in metrics["TOP商品"]:
        lines.append(f"  - {name}: 销量{q} 销售额{amt}")
    return "\n".join(lines)


def _llm_insight(llm: LLMClient, report_type: str, data_text: str) -> str:
    """让 LLM 基于数据生成经营洞察（仅 1 次调用）。"""
    title = "经营日报" if report_type == "daily" else "品类分析"
    system = (
        f"你是能良电商的数据分析师。基于以下{title}数据，生成简洁的经营分析报告。\n"
        "要求：1)经营概览 2)2-3条关键发现 3)1-2条建议。直接输出报告文本，不要JSON。"
    )
    msgs = [{"role": "system", "content": system},
            {"role": "user", "content": data_text}]
    try:
        return llm.chat(msgs)
    except Exception as e:
        return f"(LLM 解读失败: {e})\n\n{data_text}"


def generate_report(args: dict, llm: LLMClient | None = None) -> str:
    """报表工具：args={"type":"daily"|"category"}。返回 Markdown 报表。"""
    from app.llm.client import get_llm
    llm = llm or get_llm()
    report_type = args.get("type", "daily")
    if report_type not in ("daily", "category"):
        return f"未知报表类型: {report_type}（支持 daily/category）"

    metrics = _daily_metrics() if report_type == "daily" else _category_metrics()
    data_text = _build_data_text(report_type, metrics)
    # report_generated 事件由 ToolExec 统一记录 tool_executed，这里不再单独 audit

    title = "经营日报" if report_type == "daily" else "品类分析报告"
    note = metric_note("销售额") if report_type == "daily" else metric_note("毛利")
    insight = _llm_insight(llm, report_type, data_text)

    return (
        f"# {title}\n\n"
        f"## 数据概览\n{data_text}\n\n"
        f"## 分析解读\n{insight}\n"
        + (f"\n## 口径说明\n{note}\n" if note else "")
    )
