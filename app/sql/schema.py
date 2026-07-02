"""示例经营数据库（SQLite，本地文件，无服务依赖）。

能良电商经营数据示例：商品、订单、订单明细、库存、退款。
建表 + 灌入示例数据，供 Text2SQL 验证。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.config import ROOT

DB_PATH = ROOT / "data" / "local" / "business.db"

SCHEMA = """
-- 商品主数据
CREATE TABLE IF NOT EXISTS product (
    sku         TEXT PRIMARY KEY,    -- 商品编码
    name        TEXT NOT NULL,       -- 商品名称
    brand       TEXT,                -- 品牌
    category    TEXT,                -- 品类（手机/耳机/充电器/净化器）
    price       REAL,                -- 售价（元）
    cost        REAL                 -- 成本（元）
);

-- 库存
CREATE TABLE IF NOT EXISTS inventory (
    sku         TEXT NOT NULL,
    platform    TEXT NOT NULL,       -- 平台（天猫/京东/拼多多/抖音）
    stock_qty   INTEGER,             -- 库存数量
    PRIMARY KEY (sku, platform)
);

-- 订单
CREATE TABLE IF NOT EXISTS orders (
    order_id    TEXT PRIMARY KEY,
    platform    TEXT,                 -- 下单平台
    sku         TEXT,
    qty         INTEGER,             -- 数量
    amount      REAL,                -- 订单金额（元）
    status      TEXT,                -- 已签收/已发货/已取消/已退款
    paid_at     TEXT,                 -- 支付时间（YYYY-MM-DD）
    customer    TEXT                  -- 客户标识
);

-- 退款
CREATE TABLE IF NOT EXISTS refund (
    refund_id   TEXT PRIMARY KEY,
    order_id    TEXT,
    amount      REAL,                 -- 退款金额
    reason      TEXT,                 -- 退款原因
    refunded_at TEXT                  -- 退款时间
);
"""

SAMPLE_DATA = {
    "product": [
        ("X9-256", "星耀X9 12+256GB", "星耀", "手机", 3999, 2800),
        ("X9-512", "星耀X9 16+512GB", "星耀", "手机", 4499, 3100),
        ("EAR-PRO", "悦听Pro降噪耳机", "悦听", "耳机", 899, 450),
        ("GAU-65W", "速充65W氮化镓", "速充", "充电器", 159, 70),
        ("AIR-300", "清雅净离子净化器", "清雅", "净化器", 1299, 700),
    ],
    "inventory": [
        ("X9-256", "天猫", 320), ("X9-256", "京东", 180), ("X9-256", "拼多多", 90),
        ("X9-512", "天猫", 150), ("X9-512", "京东", 100),
        ("EAR-PRO", "天猫", 500), ("EAR-PRO", "抖音", 300),
        ("GAU-65W", "天猫", 800), ("GAU-65W", "京东", 600),
        ("AIR-300", "天猫", 120), ("AIR-300", "京东", 80),
    ],
    "orders": [
        ("O20260601001", "天猫", "X9-256", 1, 3999, "已签收", "2026-06-01", "C1001"),
        ("O20260605002", "京东", "X9-512", 1, 4499, "已签收", "2026-06-05", "C1002"),
        ("O20260608003", "天猫", "EAR-PRO", 2, 1798, "已签收", "2026-06-08", "C1003"),
        ("O20260610004", "拼多多", "X9-256", 1, 3999, "已退款", "2026-06-10", "C1004"),
        ("O20260612005", "抖音", "EAR-PRO", 1, 899, "已发货", "2026-06-12", "C1005"),
        ("O20260615006", "天猫", "GAU-65W", 3, 477, "已签收", "2026-06-15", "C1006"),
        ("O20260618007", "京东", "AIR-300", 1, 1299, "已签收", "2026-06-18", "C1007"),
        ("O20260620008", "天猫", "X9-512", 2, 8998, "已签收", "2026-06-20", "C1008"),
        ("O20260622009", "京东", "GAU-65W", 1, 159, "已取消", "2026-06-22", "C1009"),
        ("O20260625010", "天猫", "X9-256", 1, 3999, "已签收", "2026-06-25", "C1010"),
        ("O20260628011", "拼多多", "EAR-PRO", 1, 899, "已签收", "2026-06-28", "C1011"),
        ("O20260630012", "天猫", "AIR-300", 1, 1299, "已退款", "2026-06-30", "C1012"),
    ],
    "refund": [
        ("R20260615", "O20260610004", 3999, "七天无理由", "2026-06-15"),
        ("R20260702", "O20260630012", 1299, "商品故障", "2026-07-02"),
    ],
}


def init_db(path: Path | None = None) -> Path:
    """建表并灌入示例数据（覆盖已有）。"""
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        # 覆盖式灌入：先清再插
        conn.executescript(
            "DELETE FROM refund; DELETE FROM orders; DELETE FROM inventory; DELETE FROM product;"
        )
        conn.executemany("INSERT INTO product VALUES (?,?,?,?,?,?)", SAMPLE_DATA["product"])
        conn.executemany("INSERT INTO inventory VALUES (?,?,?)", SAMPLE_DATA["inventory"])
        conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", SAMPLE_DATA["orders"])
        conn.executemany("INSERT INTO refund VALUES (?,?,?,?,?)", SAMPLE_DATA["refund"])
        conn.commit()
    finally:
        conn.close()
    return path


def connect():
    """只读连接（Text2SQL 执行用）。"""
    return sqlite3.connect(DB_PATH)


if __name__ == "__main__":
    p = init_db()
    print(f"数据库已初始化: {p}")
    conn = connect()
    for t in ("product", "inventory", "orders", "refund"):
        n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t}: {n} 行")
    conn.close()
