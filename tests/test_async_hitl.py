"""异步 HITL 测试：会话持久化 + 暂停/恢复。

用 mock LLM 脚本化：第一个改价请求走到 change_price 会暂停，
decide(approved) 后恢复执行，DB 真改。
"""
import sqlite3

import pytest

from app.llm.client import MockLLM
from app.security.permission import check_permission
from app.session import SessionStore, decide, get_pending, run_session
from app.sql.schema import DB_PATH, init_db


@pytest.fixture(autouse=True)
def _fresh_db():
    init_db()
    yield
    init_db()


def _get_price(sku):
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute("SELECT price FROM product WHERE sku=?", (sku,)).fetchone()[0]
    finally:
        conn.close()


# 修复点：run_session 默认用 get_llm()，测试要注入 mock。
# 通过 monkeypatch get_llm 让它返回我们的 MockLLM。

def test_session_persist_and_get():
    store = SessionStore()
    s = store.create("test-s1", "operator", "hello")
    assert s.session_id == "test-s1"
    s2 = store.get("test-s1")
    assert s2 is not None
    assert s2.user_input == "hello"
    assert s2.history[0]["content"] == "hello"


def test_run_session_pauses_on_high_risk(monkeypatch):
    """改价走到 AskHuman → 暂停返回 awaiting_confirmation。"""
    script = [
        {"action": "skill", "domain": "flow", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
        # 这里 AskHuman 会因无预填决策抛 PendingConfirmationError
    ]
    monkeypatch.setattr("app.session.runner.get_llm", lambda: MockLLM(script))
    result = run_session("test-s2", "把X9-256改成3799", role="operator")
    assert result["status"] == "awaiting_confirmation"
    assert result["pending"]["tool"] == "change_price"
    # DB 未改
    assert _get_price("X9-256") == 3999
    # 会话已持久化为待确认
    p = get_pending("test-s2")
    assert p is not None
    assert p["pending"]["tool"] == "change_price"


def test_decide_approved_resumes_and_executes(monkeypatch):
    """decide(approved) → 恢复执行，DB 真改。"""
    script1 = [
        {"action": "skill", "domain": "flow", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
    ]
    monkeypatch.setattr("app.session.runner.get_llm", lambda: MockLLM(script1))
    run_session("test-s3", "改价", role="operator")
    assert _get_price("X9-256") == 3999  # 未改

    # 恢复：注入 approved 决策，重跑（mock 脚本重新提供）
    script2 = [
        {"action": "skill", "domain": "flow", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
        {"action": "done", "reply": "已改价 3999→3799"},
    ]
    monkeypatch.setattr("app.session.runner.get_llm", lambda: MockLLM(script2))
    result = decide("test-s3", "approved")
    assert result["status"] == "completed"
    assert _get_price("X9-256") == 3799  # 真改了


def test_decide_rejected_not_executes(monkeypatch):
    """decide(rejected) → 不执行，DB 不变。"""
    script1 = [
        {"action": "skill", "domain": "flow", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 1}},
    ]
    monkeypatch.setattr("app.session.runner.get_llm", lambda: MockLLM(script1))
    run_session("test-s4", "改价", role="operator")

    script2 = [
        {"action": "skill", "domain": "flow", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 1}},
        {"action": "done", "reply": "未改价"},
    ]
    monkeypatch.setattr("app.session.runner.get_llm", lambda: MockLLM(script2))
    result = decide("test-s4", "rejected")
    assert result["status"] == "completed"
    assert _get_price("X9-256") == 3999  # 未变


def test_list_pending():
    store = SessionStore()
    store.create("p1", "operator", "改价1").status = "running"
    s = store.get("p1")
    s.status = "awaiting_confirmation"
    store.update(s)
    pending = store.list_pending()
    assert any(p.session_id == "p1" for p in pending)


def test_decide_wrong_status():
    """非待确认状态 decide 报错。"""
    store = SessionStore()
    store.create("s5", "operator", "hi")  # status=running
    result = decide("s5", "approved")
    assert result["status"] == "error"
