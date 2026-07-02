"""Hello Flow demo — 验证 PocketFlow 图编排（Node/Flow/Shared Store + 条件分支）。

模拟 AI 中台意图分流（类 Claude Code 的"决策路由"雏形）：
IntentNode 按输入判断意图 → 条件路由到 RefundNode / QueryNode / FallbackNode。

离线可运行（不调 LLM，意图判断用规则 mock）。
运行：python flow_demo.py
"""
from pocketflow import Flow, Node


class IntentNode(Node):
    """决策路由节点：判断意图，返回 action 驱动条件路由（post 返回值即 action）。"""

    def prep(self, shared):
        return shared.get("user_input", "")

    def exec(self, text):
        if "退款" in text or "退" in text:
            return "refund"
        if "查" in text or "多少" in text or "销量" in text:
            return "query"
        return "fallback"

    def post(self, shared, prep_res, exec_res):
        shared["intent"] = exec_res
        print(f"[IntentNode] input={prep_res!r} -> intent={exec_res}")
        return exec_res  # action 字符串，驱动 Flow 选下一节点


class RefundNode(Node):
    def exec(self, _prep):
        return "已转入退款流程（高风险，Phase 1 将由 RiskGate 强制人工确认）"

    def post(self, shared, _prep, exec_res):
        shared["reply"] = exec_res
        print(f"[RefundNode] {exec_res}")


class QueryNode(Node):
    def prep(self, shared):
        return shared["user_input"]

    def exec(self, query):
        return f"查询结果：{query} -> (mock 数据，Phase 3 接 Text2SQL)"

    def post(self, shared, _prep, exec_res):
        shared["reply"] = exec_res
        print(f"[QueryNode] {exec_res}")


class FallbackNode(Node):
    def exec(self, _prep):
        return "抱歉未理解您的问题，已转人工客服"

    def post(self, shared, _prep, exec_res):
        shared["reply"] = exec_res
        print(f"[FallbackNode] {exec_res}")


def build_flow() -> Flow:
    """构建条件分支图：intent 节点按 action 路由到三个处理节点。"""
    intent = IntentNode()
    intent - "refund" >> RefundNode()
    intent - "query" >> QueryNode()
    intent - "fallback" >> FallbackNode()
    return Flow(start=intent)


DEMO_INPUTS = [
    "我想退款，订单123",
    "查一下这个月手机销量",
    "你们几点下班",
]


def main():
    flow = build_flow()
    print("=" * 60)
    print("Hello Flow demo — PocketFlow 条件分支验证（类 Claude Code 决策路由雏形）")
    print("=" * 60)
    for user_input in DEMO_INPUTS:
        shared = {"user_input": user_input}
        print(f"\n用户: {user_input}")
        flow.run(shared)
        print(f"-> 最终回复: {shared.get('reply')}")
    print("\n" + "=" * 60)
    print("✅ 图编排跑通：IntentNode 条件路由 -> refund / query / fallback 三分支均命中")
    print("   验证要素：Node(prep/exec/post) · 条件路由(- 'action' >>) · Shared Store · Flow")


if __name__ == "__main__":
    main()
