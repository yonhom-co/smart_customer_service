"""Text2SQL 测试：安全校验拦截 + 自愈 + 查询准确率。

全 mock，不调真实 API（省流量）。
"""
from app.llm.client import MockLLM
from app.nodes.text2sql import text2sql
from app.sql.executor import execute_query
from app.sql.safety import validate_sql


# ===== 安全校验：写操作/危险函数全部拦截 =====

def test_blocks_drop():
    r = validate_sql("DROP TABLE product")
    assert not r.ok and "SELECT" in r.reason


def test_blocks_delete():
    r = validate_sql("DELETE FROM orders WHERE 1=1")
    assert not r.ok


def test_blocks_update():
    r = validate_sql("UPDATE product SET price=0")
    assert not r.ok


def test_blocks_insert():
    r = validate_sql("INSERT INTO product VALUES ('X','x','x','x',1,1)")
    assert not r.ok


def test_blocks_multi_statement():
    r = validate_sql("SELECT * FROM product; DROP TABLE orders")
    assert not r.ok and "多语句" in r.reason


def test_blocks_non_whitelist_table():
    r = validate_sql("SELECT * FROM evil_table")
    assert not r.ok and "白名单" in r.reason


def test_blocks_pragma():
    r = validate_sql("PRAGMA database_list")
    assert not r.ok


def test_auto_adds_limit():
    r = validate_sql("SELECT * FROM product")
    assert r.ok and "LIMIT" in r.sql


def test_keeps_existing_limit():
    r = validate_sql("SELECT * FROM product LIMIT 5")
    assert r.ok and r.sql.count("LIMIT") == 1


# ===== 自愈循环：首轮错，修正后成功 =====

def test_self_healing():
    """验收：错误 SQL 能自愈。"""
    llm = MockLLM([
        "SELECT * FROM nonexistent_table",            # 首轮：表不存在
        "SELECT COUNT(*) FROM orders WHERE status='已签收'",  # 修正
    ])
    result = text2sql(llm, "已签收订单数", max_rounds=2)
    assert result.ok
    assert result.row_count == 1
    assert result.rows[0][0] == 8   # 已签收订单数


def test_persistent_failure_returns_error():
    """多次修正仍失败，返回错误而非崩溃。"""
    llm = MockLLM(["SELECT * FROM bad1", "SELECT * FROM bad2", "SELECT * FROM bad3"])
    result = text2sql(llm, "查不到", max_rounds=2)
    assert not result.ok


# ===== 查询准确率（mock） =====

def test_query_accuracy():
    """验收：生成的 SQL 执行成功且结果正确。"""
    llm = MockLLM(["SELECT COUNT(*) FROM orders WHERE status='已退款'"])
    result = text2sql(llm, "退款订单数", max_rounds=0)
    assert result.ok
    assert result.rows[0][0] == 2


def test_execute_query_blocks_unsafe():
    """execute_query 对不安全 SQL 不执行（不触碰数据库）。"""
    r = execute_query("DROP TABLE product")
    assert not r.ok
    assert r.rows == []
