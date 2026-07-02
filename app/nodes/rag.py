"""检索节点：query → 向量检索 → 重排 → 拼 Prompt。

作为代码工具接入 Agent Loop（稳定引擎层，不付 skill 路由开销）。
也提供 Agentic-RAG：agent 自主决定是否多轮检索。
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.rag.embedder import embed_query
from app.rag.ingest import load_store
from app.rag.reranker import rerank


def retrieve(query: str, top_k: int = 5, rerank_k: int = 3) -> list[tuple[object, float]]:
    """检索函数：可被 Agent 当工具调用，也可被节点调用。"""
    store = load_store()
    if len(store) == 0:
        return []
    q_emb = embed_query(query)
    hits = store.search(q_emb, top_k=top_k)
    return rerank(query, hits, top_k=rerank_k)


def build_context(hits: list[tuple[object, float]], max_chunks: int = 3) -> str:
    """把检索结果拼成给 LLM 的上下文文本。"""
    if not hits:
        return "(无相关知识)"
    parts = []
    for i, (chunk, score) in enumerate(hits[:max_chunks], 1):
        parts.append(
            f"[{i}] (来源: {chunk.source} | 相关度: {score:.2f})\n{chunk.text}"
        )
    return "\n\n".join(parts)


class RetrieveNode(Node):
    """PocketFlow 检索节点：从 shared['rag_query'] 检索，写回 shared['rag_context']。"""

    def __init__(self, top_k: int = 5, rerank_k: int = 3, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        self.top_k = top_k
        self.rerank_k = rerank_k

    def prep(self, shared):
        return shared.get("rag_query") or shared.get("user_input", "")

    def exec(self, query):
        return retrieve(query, top_k=self.top_k, rerank_k=self.rerank_k)

    def post(self, shared, query, hits):
        ctx = build_context(hits)
        shared["rag_context"] = ctx
        shared["rag_hits"] = [{"source": c.source, "score": round(s, 3), "text": c.text[:120]} for c, s in hits]
        audit(shared, "rag_retrieve", query=query[:60], n_hits=len(hits))
        return "default"
