"""SQL 执行层：校验 → 只读执行 → 结果格式化。"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from app.sql.safety import DEFAULT_LIMIT, validate_sql
from app.sql.schema import DB_PATH, connect


@dataclass
class QueryResult:
    ok: bool
    columns: list[str]
    rows: list[tuple]
    sql: str
    error: str = ""
    row_count: int = 0

    def to_text(self) -> str:
        """格式化为表格文本（含列名）。"""
        if not self.ok:
            return f"查询失败：{self.error}"
        if not self.rows:
            return "查询成功，无数据。"
        lines = [" | ".join(self.columns), " | ".join("-" * max(8, len(c)) for c in self.columns)]
        for r in self.rows:
            lines.append(" | ".join(str(v) for v in r))
        lines.append(f"\n共 {self.row_count} 行")
        return "\n".join(lines)


def execute_query(sql: str, limit: int = DEFAULT_LIMIT) -> QueryResult:
    """校验并执行只读查询。任何不安全 SQL 直接拒绝，不执行。"""
    vr = validate_sql(sql, limit)
    if not vr.ok:
        return QueryResult(ok=False, columns=[], rows=[], sql=sql, error=vr.reason)

    conn = sqlite3.connect(DB_PATH)  # 普通连接（已校验只读）
    try:
        cur = conn.execute(vr.sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall()
        return QueryResult(
            ok=True, columns=columns, rows=rows, sql=vr.sql, row_count=len(rows)
        )
    except sqlite3.Error as e:
        return QueryResult(ok=False, columns=[], rows=[], sql=vr.sql, error=str(e))
    finally:
        conn.close()
