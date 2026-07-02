"""Phase 4 测试：业务流程 + HITL + 权限 + 审计。

全 mock LLM（省 API）。需 DB 就绪（业务工具改 SQLite）。
"""
import sqlite3

import pytest

from app.agent import build_agent_flow, new_shared
from app.llm.client import MockLLM
from app.security.permission import check_permission
from app.sql.schema import DB_PATH, init_db
from app.tools.business import change_price, restock


@pytest.fixture(autouse=True)
def _fresh_db():
    """每个测试前重置 DB，避免改价相互影响。"""
    init_db()
    yield
    init_db()  # 测试后还原


def _get_price(sku):
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute("SELECT price FROM product WHERE sku=?", (sku,)).fetchone()[0]
    finally:
        conn.close()


# ===== 端到端改价：HITL 确认后执行 =====

def test_change_price_approved_executes():
    """验收：改价经确认后执行，DB 真改了。"""
    script = [
        {"action": "skill", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
        {"action": "done", "reply": "已改价 X9-256 为 3799。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("把X9-256改成3799", human_decisions=["approved"], role="operator")
    flow.run(shared)
    assert _get_price("X9-256") == 3799   # DB 真改了
    # 审计有确认记录
    confirms = [a for a in shared["audit"] if a["event"] == "human_confirm"]
    assert confirms and confirms[0]["decision"] == "approved"


def test_change_price_rejected_not_executed():
    """验收：拒绝确认 → 不执行，DB 不变。"""
    original = _get_price("X9-256")
    script = [
        {"action": "skill", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 1}},
        {"action": "done", "reply": "未改价。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("改价", human_decisions=["rejected"], role="operator")
    flow.run(shared)
    assert _get_price("X9-256") == original   # 未变
    # change_price 未执行
    executed = [a["tool"] for a in shared["audit"] if a["event"] == "tool_executed"]
    assert "change_price" not in executed


# ===== 权限分级：越权拦截 =====

def test_permission_customer_service_cannot_change_price():
    """客服无改价权限 → RiskGate denied，不执行。"""
    assert check_permission("customer_service", "change_price") is False
    assert check_permission("operator", "change_price") is True
    script = [
        {"action": "skill", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
        {"action": "done", "reply": "ok"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("改价", human_decisions=[], role="customer_service")
    flow.run(shared)
    # RiskGate denied
    gates = [a for a in shared["audit"] if a["event"] == "risk_gate"]
    assert any(g["decision"] == "denied" for g in gates)
    executed = [a["tool"] for a in shared["audit"] if a["event"] == "tool_executed"]
    assert "change_price" not in executed
    assert _get_price("X9-256") == 3999   # 未改


def test_permission_supervisor_can_refund():
    """create_refund 所有角色均可发起（audit 强制 HITL 审批）。"""
    assert check_permission("supervisor", "create_refund") is True
    assert check_permission("operator", "create_refund") is True
    assert check_permission("customer_service", "create_refund") is True
    # 业务写操作仍限 operator/supervisor
    assert check_permission("customer_service", "change_price") is False


# ===== 业务工具直接调用 =====

def test_change_price_tool():
    r = change_price({"sku": "X9-256", "new_price": 3500})
    assert "3799" not in r and "3500" in r or "3500" in r
    assert _get_price("X9-256") == 3500


def test_restock_tool():
    r = restock({"sku": "X9-256", "platform": "天猫", "qty": 100})
    assert "320" in r and "420" in r   # 320 → 420


# ===== 审计可追溯 =====

def test_audit_trail_for_write_op():
    """写操作全链路审计：skill/risk_gate/human_confirm/tool_executed。"""
    script = [
        {"action": "skill", "skill": "price-change"},
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},
        {"action": "done", "reply": "done"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("改价", human_decisions=["approved"], role="operator")
    flow.run(shared)
    events = [a["event"] for a in shared["audit"]]
    assert "skill_selected" in events
    assert "risk_gate" in events
    assert "human_confirm" in events
    assert "tool_executed" in events
