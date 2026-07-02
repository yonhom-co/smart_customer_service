"""Phase 1 Agent Loop 端到端 demo。

- 未配 LLM_API_KEY → 脚本化 MockLLM 跑退款流程（离线可运行）
- 配齐 key    → 真实 LLM 自主决策（AskHuman 走 stdin）

运行：python flow_agent.py
"""
from __future__ import annotations

from app.agent import build_agent_flow, new_shared
from app.llm.client import MockLLM, get_llm
from app.config import get_llm_config


def _refund_script() -> list[dict]:
    """退款流程的脚本化决策（mock 模式）。"""
    return [
        {"action": "skill", "skill": "refund-flow"},
        {"action": "tool", "tool": "query_order", "args": {"order_id": "123"}},
        {"action": "tool", "tool": "calc_refund", "args": {"order_id": "123"}},
        {"action": "tool", "tool": "create_refund", "args": {"order_id": "123"}},
        {"action": "done", "reply": "退款已创建，单号 REFUND-123-001，48h 内到账。"},
    ]


def main():
    cfg = get_llm_config()
    if cfg.is_mock:
        llm: object = MockLLM(_refund_script())
        human = ["approved"]
        print("[demo] mock 模式：脚本化退款流程（无需 API key）")
    else:
        llm = get_llm()
        human = None  # AskHuman 走 stdin
        print("[demo] live 模式：真实 LLM 自主决策")

    flow, _registry = build_agent_flow(llm)
    shared = new_shared("我想退款，订单123", human_decisions=human)
    flow.run(shared)

    print("\n" + "=" * 64)
    print("最终回复:", shared.get("reply"))
    print("=" * 64)
    print("加载的 skills:", shared.get("loaded_skills"))
    print("历史条数:", len(shared.get("history", [])))
    print("\n审计日志:")
    for a in shared.get("audit", []):
        print("  ", a)


if __name__ == "__main__":
    main()
