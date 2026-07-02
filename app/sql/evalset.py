"""Text2SQL 评测集 + 准确率指标。

评测集：自然语言问题 → 期望结果（行数或关键值）。
准确率：生成的 SQL 执行成功且结果正确的比例。
自愈：故意构造能被修正的场景（首轮 SQL 错误，修正后成功）。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.llm.client import MockLLM
from app.nodes.text2sql import text2sql


@dataclass
class SQLEvalCase:
    question: str
    expect_ok: bool = True
    expect_contains: list = None   # 期望结果中包含的值（用于断言正确性）
    mock_sqls: list = None         # mock 模式下 LLM 返回的 SQL 序列（测自愈用）


# 用 mock SQL 测，避免调真实 API（省流量）
EVAL_SET = [
    SQLEvalCase(
        question="各品类有多少个商品",
        mock_sqls=["SELECT category, COUNT(*) FROM product GROUP BY category"],
        expect_contains=[("手机", 2), ("耳机", 1), ("充电器", 1), ("净化器", 1)],
    ),
    SQLEvalCase(
        question="已签收订单总金额",
        mock_sqls=["SELECT SUM(amount) FROM orders WHERE status='已签收'"],
        expect_contains=[25968.0],
    ),
    SQLEvalCase(
        question="天猫平台库存总和",
        mock_sqls=["SELECT SUM(stock_qty) FROM inventory WHERE platform='天猫'"],
        expect_contains=[1890],   # 320+150+500+800+120
    ),
    SQLEvalCase(
        question="退款订单有多少笔",
        mock_sqls=["SELECT COUNT(*) FROM orders WHERE status='已退款'"],
        expect_contains=[2],
    ),
]


def eval_text2sql() -> dict:
    """用 mock LLM 跑评测集（不调真实 API）。"""
    results = []
    correct = 0
    for case in EVAL_SET:
        llm = MockLLM(case.mock_sqls)
        result = text2sql(llm, case.question, max_rounds=2)
        ok = result.ok
        # 检查期望值是否在结果中（expect_contains 元素可为元组或单值）
        if ok and case.expect_contains:
            all_vals = [v for row in result.rows for v in row]
            for exp in case.expect_contains:
                # 元组 (a,b) 表示某行应同时含 a 和 b；单值表示结果中应含此值
                targets = exp if isinstance(exp, tuple) else (exp,)
                if not all(any(_match(t, v) for v in all_vals) for t in targets):
                    ok = False
                    break
        if ok:
            correct += 1
        results.append({"question": case.question, "ok": ok, "rows": result.row_count,
                        "sample": result.rows[:2] if ok else None})
    return {"total": len(EVAL_SET), "correct": correct,
            "accuracy": round(correct / len(EVAL_SET), 3), "details": results}


def _match(expected, val) -> bool:
    """匹配期望值（数值近似相等，字符串包含）。"""
    if isinstance(expected, (int, float)) and isinstance(val, (int, float)):
        return abs(expected - val) < 0.01
    return str(expected) in str(val)


def eval_self_healing() -> dict:
    """自愈测试：首轮 SQL 错误，反馈后修正成功。"""
    # 首轮故意给一个会报错的 SQL（查不存在的表），第二轮给正确的
    llm = MockLLM([
        "SELECT * FROM nonexistent_table",
        "SELECT COUNT(*) FROM orders WHERE status='已签收'",
    ])
    result = text2sql(llm, "已签收订单数", max_rounds=2)
    # 首轮应失败（表不存在），自愈后第二轮成功
    return {"healed": result.ok, "final_sql": result.sql, "rows": result.row_count}
