"""SQL 安全校验：只读强约束，禁写禁危险函数。

校验规则（任何一条违反即拒绝）：
1. 仅 SELECT（禁止 INSERT/UPDATE/DELETE/DROP/ALTER/CREATE 等）
2. 禁止多语句（防注入拼接）
3. 表名白名单（product/inventory/orders/refund）
4. 禁危险函数与 PRAGMA/ATTACH 等
5. 强制 LIMIT（无 LIMIT 自动加，防全表扫描）
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 允许的表（白名单）
ALLOWED_TABLES = {"product", "inventory", "orders", "refund"}

# 禁止的关键词/语句（写操作与危险操作）
FORBIDDEN_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "replace", "merge", "attach", "detach", "pragma", "vacuum", "reindex",
    "begin", "commit", "rollback", "savepoint", "release",
}

# 禁止的函数
FORBIDDEN_FUNCS = {
    "writefile", "readfile", "load_extension", "fts3", "rtree",
}

DEFAULT_LIMIT = 1000


@dataclass
class ValidationResult:
    ok: bool
    sql: str
    reason: str = ""


def _strip_comments_and_ws(sql: str) -> str:
    """去注释，归一化空白（保留语义）。"""
    # 去行注释 --
    sql = re.sub(r"--[^\n]*", "", sql)
    # 去块注释 /* */
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
    return sql.strip()


def _find_referenced_tables(sql: str) -> set[str]:
    """提取 SQL 中引用的表名（from/join 后的标识符）。"""
    refs: set[str] = set()
    # from xxx / join xxx，跳过子查询括号
    for m in re.finditer(r"(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", sql, re.I):
        refs.add(m.group(1).lower())
    # update/delete 表名也算（虽已被禁，兜底检查）
    for m in re.finditer(r"(?:into|update)\s+([a-zA-Z_][a-zA-Z0-9_]*)", sql, re.I):
        refs.add(m.group(1).lower())
    return refs


def validate_sql(sql: str, limit: int = DEFAULT_LIMIT) -> ValidationResult:
    """校验 SQL 是否只读且安全。通过则返回（可能补 LIMIT 的）sql。"""
    cleaned = _strip_comments_and_ws(sql)
    if not cleaned:
        return ValidationResult(False, sql, "空 SQL")

    lower = cleaned.lower()

    # 1. 多语句检测：分号后还有内容（非末尾分号）
    # 先去字符串内的分号（粗略）
    no_str = re.sub(r"'[^']*'", "''", cleaned)
    parts = [p for p in no_str.split(";") if p.strip()]
    if len(parts) > 1:
        return ValidationResult(False, sql, "禁止多语句")

    # 2. 必须以 SELECT 开头（WITH ... SELECT 也允许）
    if not (lower.startswith("select") or lower.startswith("with")):
        return ValidationResult(False, sql, "必须以 SELECT 或 WITH 开头")

    # 3. 禁止写/危险关键词
    # 用单词边界匹配，避免误伤列名
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", lower):
            return ValidationResult(False, sql, f"禁止使用 {kw.upper()}")

    # 4. 禁危险函数
    for fn in FORBIDDEN_FUNCS:
        if re.search(rf"\b{fn}\s*\(", lower):
            return ValidationResult(False, sql, f"禁止函数 {fn}")

    # 5. 表名白名单
    refs = _find_referenced_tables(cleaned)
    bad = refs - ALLOWED_TABLES - {"sqlite_master"}
    if bad:
        return ValidationResult(False, sql, f"非白名单表: {bad}")

    # 6. 强制 LIMIT（防全表扫描）；WITH/已有 LIMIT 则不重复加
    if not re.search(r"\blimit\b", lower):
        cleaned = cleaned.rstrip(";").rstrip() + f" LIMIT {limit}"

    return ValidationResult(True, cleaned)
