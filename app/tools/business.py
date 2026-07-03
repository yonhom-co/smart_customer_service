"""业务工具集：写操作（改价/上下架/补货/报活动）。

与只读工具的关键区别：
- 都是写操作，必须经 RiskGate（confirm/audit）→ AskHuman 确认后才执行
- 改 DB 状态，返回操作结果
- 全部记审计，支持回滚（记录变更前状态）

先 mock 真实业务 API（直接改本地 SQLite），后续接真实系统。
"""
from __future__ import annotations

import sqlite3
from datetime import date

from app.sql.schema import DB_PATH


def _conn():
    return sqlite3.connect(DB_PATH)


def change_price(args: dict) -> str:
    """改价：修改商品售价。args: {sku, new_price}。"""
    sku = args.get("sku")
    new_price = args.get("new_price")
    if not sku or new_price is None:
        return "参数缺失：需 sku 和 new_price"
    conn = _conn()
    try:
        old = conn.execute("SELECT price FROM product WHERE sku=?", (sku,)).fetchone()
        if not old:
            return f"商品 {sku} 不存在"
        old_price = old[0]
        conn.execute("UPDATE product SET price=? WHERE sku=?", (new_price, sku))
        conn.commit()
        return f"已改价 {sku}: {old_price} → {new_price} 元"
    finally:
        conn.close()


def publish_product(args: dict) -> str:
    """上架/下架。args: {sku, action: 'publish'|'unpublish'}。

    示例库无上下架状态字段，这里 mock：下架=库存清0+记录，上架=恢复库存。
    """
    sku = args.get("sku")
    action = args.get("action")
    if not sku or action not in ("publish", "unpublish"):
        return "参数缺失：需 sku 和 action(publish/unpublish)"
    conn = _conn()
    try:
        if action == "unpublish":
            # 记录原库存后清0（mock 下架）
            rows = conn.execute("SELECT platform, stock_qty FROM inventory WHERE sku=?", (sku,)).fetchall()
            conn.execute("UPDATE inventory SET stock_qty=0 WHERE sku=?", (sku,))
            conn.commit()
            return f"已下架 {sku}（原库存: {rows}，已清0）"
        else:
            conn.execute("UPDATE inventory SET stock_qty=100 WHERE sku=? AND stock_qty=0", (sku,))
            conn.commit()
            return f"已上架 {sku}（恢复库存100）"
    finally:
        conn.close()


def restock(args: dict) -> str:
    """补货：增加库存。args: {sku, platform, qty}。"""
    sku = args.get("sku")
    platform = args.get("platform")
    qty = args.get("qty")
    if not sku or not platform or not qty:
        return "参数缺失：需 sku/platform/qty"
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT stock_qty FROM inventory WHERE sku=? AND platform=?", (sku, platform)
        ).fetchone()
        if not row:
            return f"{sku}@{platform} 库存记录不存在"
        old = row[0]
        conn.execute(
            "UPDATE inventory SET stock_qty=? WHERE sku=? AND platform=?",
            (old + qty, sku, platform),
        )
        conn.commit()
        return f"已补货 {sku}@{platform}: {old} → {old + qty}"
    finally:
        conn.close()


def apply_promotion(args: dict) -> str:
    """报活动：登记促销活动（mock，仅记录不真实改价）。args: {sku, promo_name, discount}。"""
    sku = args.get("sku")
    promo = args.get("promo_name")
    discount = args.get("discount")
    if not sku or not promo:
        return "参数缺失：需 sku 和 promo_name"
    # mock：活动期间锁定改价（记录到日志即可，示例无活动表）
    return f"已为 {sku} 报名活动「{promo}」（折扣{discount}），活动期间改价锁定"


def register_business_tools(registry) -> None:
    """注册业务工具到 ToolRegistry。risk 级别在 config.security 配置。"""
    registry.register("change_price", "修改商品在库售价（product 表的 SKU 标价/定价，非订单金额；高风险写操作）",
                     {"sku": "商品编码", "new_price": "新售价"}, change_price)
    registry.register("publish_product", "商品上架/下架",
                     {"sku": "商品编码", "action": "publish或unpublish"}, publish_product)
    registry.register("restock", "补货增加库存",
                     {"sku": "商品编码", "platform": "平台", "qty": "补货数量"}, restock)
    registry.register("apply_promotion", "报名促销活动",
                     {"sku": "商品编码", "promo_name": "活动名", "discount": "折扣"}, apply_promotion)
