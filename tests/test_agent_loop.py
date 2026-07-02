"""Agent Loop 集成测试：多步任务经 skill 完成、调用 ≥2 工具、高风险确认。"""
import pytest

from app.agent import build_agent_flow, new_shared
from app.llm.client import MockLLM
from app.sql.schema import init_db


@pytest.fixture(autouse=True)
def _fresh_db():
    """每个测试前重置 DB（create_refund 落库需干净 orders/refund 表）。"""
    init_db()
    yield
    init_db()


def _events(shared, name):
    return [a for a in shared["audit"] if a["event"] == name]


def _executed_tools(shared):
    return [a["tool"] for a in _events(shared, "tool_executed")]


def test_refund_flow_calls_multiple_tools_and_completes():
    """验收①：内核自主完成多步任务（退款），经 skill，调用 ≥2 个代码工具。"""
    script = [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "tool", "tool": "query_order", "args": {"order_id": "O20260605002"}},
        {"action": "tool", "tool": "calc_refund", "args": {"order_id": "O20260605002"}},
        {"action": "tool", "tool": "create_refund", "args": {"order_id": "O20260605002"}},
        {"action": "done", "reply": "退款已创建。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("我想退款，订单O20260605002", human_decisions=["approved"], role="supervisor")
    flow.run(shared)

    assert "退款已创建" in shared["reply"]
    assert shared["loaded_skills"] == ["refund-flow"]
    # 调用了 3 个工具（≥2）
    tools = _executed_tools(shared)
    assert tools == ["query_order", "calc_refund", "create_refund"]
    # create_refund 经人工确认后才执行
    confirm = _events(shared, "human_confirm")
    assert confirm and confirm[0]["tool"] == "create_refund" and confirm[0]["decision"] == "approved"


def test_greet_skill_no_tools():
    """覆盖第二个示例 skill：客服开场护栏，无写操作。"""
    script = [
        {"action": "skill", "skill": "customer-service-greet"},
        {"action": "done", "reply": "您好，这里是能良电商客服，请问需要什么帮助？"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("你好")
    flow.run(shared)
    assert shared["loaded_skills"] == ["customer-service-greet"]
    assert _executed_tools(shared) == []          # 无工具调用
    assert "能良电商" in shared["reply"]


def test_rejected_high_risk_not_executed():
    """验收②：高风险被拒 → 工具 100% 不执行。"""
    script = [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "tool", "tool": "create_refund", "args": {"order_id": "O20260605002"}},
        {"action": "done", "reply": "退款未创建（用户未确认）。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("退款订单O20260605002", human_decisions=["rejected"], role="supervisor")
    flow.run(shared)
    # create_refund 经 RiskGate→AskHuman 拒绝，未执行
    assert "create_refund" not in _executed_tools(shared)
    confirm = _events(shared, "human_confirm")
    assert confirm[0]["decision"] == "rejected"
    gate = _events(shared, "risk_gate")
    assert any(g["tool"] == "create_refund" and g["decision"] == "ask" for g in gate)
