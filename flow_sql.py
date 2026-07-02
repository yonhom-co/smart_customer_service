"""Phase 3 Text2SQL 端到端 demo：自然语言查经营数据。

- 未配 key → mock：脚本化查询流程
- 配齐 key → 真实 LLM：自主生成 SQL 查询

运行：python flow_sql.py
"""
from __future__ import annotations

from app.agent import build_agent_flow, new_shared
from app.config import get_llm_config
from app.llm.client import MockLLM, get_llm


def _mock_script() -> list[dict]:
    """数据查询脚本化决策。"""
    return [
        {"action": "skill", "skill": "data-query"},
        {"action": "tool", "tool": "query_data", "args": {"query": "各品类商品数量"}},
        {"action": "done", "reply": "各品类商品数量：手机2、耳机1、充电器1、净化器1。"},
    ]


def main():
    cfg = get_llm_config()
    if cfg.is_mock:
        llm = MockLLM(_mock_script())
        query = "各品类有多少个商品"
        print("[demo] mock 模式：脚本化数据查询")
    else:
        llm = get_llm()
        query = "已签收订单总金额是多少，退款率多少？"
        print("[demo] live 模式：真实 LLM 自主生成 SQL 查询")

    flow, _ = build_agent_flow(llm)
    shared = new_shared(query, max_steps=8)
    flow.run(shared)

    print("\n" + "=" * 64)
    print("问题:", query)
    print("回答:", shared.get("reply"))
    print("=" * 64)
    print("加载 skills:", shared.get("loaded_skills"))
    if shared.get("data_sql"):
        print("生成 SQL:", shared["data_sql"])


if __name__ == "__main__":
    main()
