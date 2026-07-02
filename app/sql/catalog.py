"""指标口径层：表/字段/指标定义元数据，描述给 LLM 生成 SQL。

这是"口径层"——对齐 JD 要求的"指标口径"：明确每个指标的表来源、计算口径、
业务含义，让 Text2SQL 生成的 SQL 有明确语义，结果含口径说明。
"""
from __future__ import annotations

# 表结构描述（给 LLM 的 schema）
TABLES_DESC = """\
表 product（商品主数据）:
  - sku TEXT        商品编码（主键），如 X9-256
  - name TEXT       商品名称，如"星耀X9 12+256GB"
  - brand TEXT      品牌，如"星耀"
  - category TEXT  品类：手机/耳机/充电器/净化器
  - price REAL      售价（元）
  - cost REAL       成本（元）

表 inventory（库存）:
  - sku TEXT        商品编码
  - platform TEXT   平台：天猫/京东/拼多多/抖音
  - stock_qty INTEGER 库存数量

表 orders（订单）:
  - order_id TEXT   订单号（主键）
  - platform TEXT   下单平台
  - sku TEXT        商品编码
  - qty INTEGER     购买数量
  - amount REAL     订单金额（元，已含数量）
  - status TEXT     状态：已签收/已发货/已取消/已退款
  - paid_at TEXT    支付日期（YYYY-MM-DD）
  - customer TEXT   客户标识

表 refund（退款）:
  - refund_id TEXT  退款单号（主键）
  - order_id TEXT   关联订单号
  - amount REAL     退款金额（元）
  - reason TEXT     退款原因：七天无理由/商品故障
  - refunded_at TEXT 退款日期（YYYY-MM-DD）
"""

# 指标口径定义（业务含义 + 计算口径）
METRICS = {
    "销量": {
        "meaning": "商品售出数量",
        "formula": "SUM(orders.qty) WHERE status='已签收'",
        "caveat": "仅统计已签收订单，已取消/未发货不计入",
    },
    "销售额": {
        "meaning": "成交金额",
        "formula": "SUM(orders.amount) WHERE status IN ('已签收','已发货')",
        "caveat": "含已发货未签收，不含已取消；已退款需单独从退款表查",
    },
    "库存": {
        "meaning": "当前可用库存数量",
        "formula": "SUM(inventory.stock_qty) GROUP BY sku",
        "caveat": "按平台分别统计，总库存需跨平台求和",
    },
    "退款率": {
        "meaning": "退款订单占比",
        "formula": "COUNT(退款订单)/COUNT(总订单)",
        "caveat": "退款订单 = orders.status='已退款'",
    },
    "毛利": {
        "meaning": "销售毛利",
        "formula": "SUM((product.price - product.cost) * orders.qty) WHERE status='已签收'",
        "caveat": "需 join product 取成本；仅已签收订单",
    },
}


def schema_prompt() -> str:
    """拼成给 Text2SQL 的 system prompt 片段。"""
    metrics_text = "\n".join(
        f"- {name}: {m['meaning']}（口径: {m['formula']}；注意: {m['caveat']}）"
        for name, m in METRICS.items()
    )
    return (
        "你是能良电商的数据查询助手，将自然语言转成 SQLite 查询语句。\n\n"
        "数据库表结构：\n" + TABLES_DESC
        + "\n\n指标口径（务必按此口径计算）：\n" + metrics_text
        + "\n\n约束：只能生成 SELECT 语句；日期用字符串比较（paid_at 格式 YYYY-MM-DD）。"
    )


def metric_note(metric: str | None) -> str:
    """查询结果附带的口径说明。"""
    if not metric or metric not in METRICS:
        return ""
    m = METRICS[metric]
    return f"口径说明：{m['meaning']}，计算方式={m['formula']}，注意={m['caveat']}"
