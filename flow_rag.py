"""Phase 2 RAG 端到端 demo：知识库问答。

- 未配 key → mock 模式：脚本化演示检索+回答流程
- 配齐 key → 真实 LLM：自主检索知识库回答商品/FAQ 问题

运行：python flow_rag.py
"""
from __future__ import annotations

from app.agent import build_agent_flow, new_shared
from app.config import get_llm_config
from app.llm.client import MockLLM, get_llm


def _mock_script() -> list[dict]:
    """知识库问答脚本化决策。"""
    return [
        {"action": "skill", "skill": "knowledge-qa"},
        {"action": "tool", "tool": "search_knowledge", "args": {"query": "手机激活 退货"}},
        {"action": "done", "reply": "根据退款政策：手机一旦激活即不支持7天无理由退货，但可咨询以旧换新。"},
    ]


def main():
    cfg = get_llm_config()
    if cfg.is_mock:
        llm = MockLLM(_mock_script())
        query = "手机激活了还能退货吗"
        print("[demo] mock 模式：脚本化知识库问答")
    else:
        llm = get_llm()
        query = "星耀X9手机的电池容量多大，续航怎么样？"
        print("[demo] live 模式：真实 LLM 自主检索知识库回答")

    flow, _ = build_agent_flow(llm)
    shared = new_shared(query, max_steps=8)
    flow.run(shared)

    print("\n" + "=" * 64)
    print("问题:", query)
    print("回答:", shared.get("reply"))
    print("=" * 64)
    rag_hits = shared.get("rag_hits") or [a for a in shared.get("audit", []) if a["event"] == "rag_retrieve"]
    print("检索命中:", shared.get("rag_hits") or "(脚本化未记录)")
    print("加载 skills:", shared.get("loaded_skills"))


if __name__ == "__main__":
    main()
