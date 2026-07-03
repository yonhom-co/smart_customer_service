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


# LLM 偶发返回 markdown 表格而非 JSON 决策（非标准格式）——复现线上 "出错: 未找到 JSON"
_BAD_MARKDOWN = (
    "订单 **O20260605002** 的详细信息如下：\n\n"
    "| 项目 | 详情 |\n|---|---|\n"
    "| 订单编号 | O20260605002 |\n| 下单平台 | 京东 |\n"
    "| 订单金额 | 4,499元 |\n| 订单状态 | 已签收 |\n"
)


def test_chat_json_retry_recovers_from_non_json_output():
    """LLM 先返回 markdown（非 JSON），chat_json 把报错回传 LLM 重试后恢复。

    验收：流程不报 "出错"，最终回复为重试后 LLM 给出的合法结果。
    """
    script = [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "tool", "tool": "query_order", "args": {"order_id": "O20260605002"}},
        _BAD_MARKDOWN,  # DecideAction 第1次：markdown（解析失败 → 带报错重试）
        {"action": "done", "reply": "订单 O20260605002 已签收，金额 4499 元。"},  # 重试成功
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("查一下订单O20260605002")
    flow.run(shared)
    assert "O20260605002" in shared["reply"]
    assert "出错" not in shared["reply"]


def test_chat_json_persistent_failure_falls_back_gracefully():
    """LLM 持续返回 markdown，重试耗尽 → 兜底 "查不到订单"（而非 "出错: 未找到 JSON"）。"""
    script = [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "tool", "tool": "query_order", "args": {"order_id": "O20260605002"}},
        _BAD_MARKDOWN, _BAD_MARKDOWN, _BAD_MARKDOWN,  # 3 次（max_retries=2）全失败
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("查一下订单O20260605002")
    flow.run(shared)
    assert shared["reply"] == "查不到订单"
    assert "出错" not in shared["reply"]
    assert "未找到 JSON" not in shared["reply"]
    assert any(a["event"] == "decide_json_fallback" for a in shared["audit"])


def test_order_query_skill_is_readonly_no_confirmation():
    """查看订单详情走 order-query（只读 auto），不误选 refund-flow、不触发人工确认。

    回归："我只想看看耳机订单详情"曾被误路由到 refund-flow（audit 写流程）。
    """
    script = [
        {"action": "skill", "domain": "customer", "skill": "order-query"},
        {"action": "tool", "tool": "query_order", "args": {"product_name": "耳机"}},
        {"action": "done", "reply": "找到 3 笔耳机相关订单：O20260608003、O20260612005、O20260628011。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("我只想看看耳机订单详情")
    flow.run(shared)
    assert shared["loaded_skills"] == ["order-query"]
    assert _executed_tools(shared) == ["query_order"]
    # 只读查询（risk=auto）：不应触发人工确认
    assert _events(shared, "human_confirm") == []
    assert "耳机" in shared["reply"]


def test_fabricated_tool_name_blocked_and_recovers():
    """LLM 编造工具名 update_price → RiskGate not_found 拦截不执行 → 回主循环用 change_price 重试。

    防御 LLM 编造 get_sales_summary / update_price 等不存在的工具名：代码层强制拦截，
    把"严禁编造 + 可用工具列表"写进 history，引导 LLM 用真工具重试。
    """
    script = [
        {"action": "skill", "skill": "price-change"},
        {"action": "tool", "tool": "update_price", "args": {"sku": "X9-256", "price": 3799}},   # 编造
        {"action": "tool", "tool": "change_price", "args": {"sku": "X9-256", "new_price": 3799}},  # 重试用真工具
        {"action": "done", "reply": "已改价。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("把 X9-256 改成 3799", human_decisions=["approved"], role="operator")
    flow.run(shared)
    gates = [a for a in shared["audit"] if a["event"] == "risk_gate"]
    # 编造的工具被 not_found 拦截，未执行
    assert any(g["tool"] == "update_price" and g["decision"] == "not_found" for g in gates)
    executed = _executed_tools(shared)
    assert "update_price" not in executed
    # 纠正信息进了 history（LLM 下一轮能看到）
    assert any("update_price" in m.get("content", "") and "严禁编造" in m.get("content", "")
               for m in shared["history"])
    # 回主循环后用真工具重试，执行成功
    assert "change_price" in executed


def test_narrated_tool_call_corrected_to_real_call():
    """LLM 把 calc_refund 写进 reply（action=done + "调用工具 calc_refund(...) 返回异常"）→
    叙述守卫纠正重试 → 真 action=tool 调用 calc_refund，不再把"返回异常"推给用户。

    回归：用户问"退掉O20260628011"，LLM 叙述 calc_refund 调用并编造"返回异常"，
    实际 calc_refund 工具正常（直接调用返回"可退款 899 元"）。
    """
    script = [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "done", "reply": "调用工具 calc_refund({'order_id': 'O20260628011'})\n返回异常"},  # 叙述
        {"action": "tool", "tool": "calc_refund", "args": {"order_id": "O20260628011"}},  # 纠正后真调
        {"action": "done", "reply": "订单 O20260628011 可退款 899 元。"},
    ]
    flow, _ = build_agent_flow(MockLLM(script))
    shared = new_shared("那帮我退掉O20260628011这一笔吧", role="operator")
    flow.run(shared)
    # 真正调了 calc_refund（非叙述）
    assert "calc_refund" in _executed_tools(shared)
    # 触发了叙述守卫
    assert any(a["event"] == "decide_narration_retry" for a in shared["audit"])
    # 最终回复不含编造的"返回异常"
    assert "返回异常" not in shared.get("reply", "")
