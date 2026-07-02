"""Agentic-RAG：agent 自主决定读哪些文档、是否需要多轮检索。

把 retrieve 包装成 ToolRegistry 里的代码工具，供 DecideAction 在 skill 步骤中调用。
同时提供 AgenticRAGNode：自主判断检索结果是否足够，不足则换 query 重检索。
"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.nodes.rag import build_context, retrieve


def search_knowledge(args: dict) -> str:
    """代码工具：检索知识库。供 ToolRegistry 注册，skill/DecideAction 调用。

    args: {"query": "查询词"}
    返回拼好的上下文文本（含来源与相关度）。
    """
    query = args.get("query", "")
    if not query:
        return "(查询为空)"
    hits = retrieve(query, top_k=5, rerank_k=3)
    if not hits:
        return f"知识库中未检索到与「{query}」相关的内容"
    return build_context(hits, max_chunks=3)


class AgenticRAGNode(Node):
    """自主 RAG：检索 → 判断是否充分 → 不足则换词重检索（最多 N 轮）。"""

    def __init__(self, llm, max_rounds: int = 2, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        self.llm = llm
        self.max_rounds = max_rounds

    def prep(self, shared):
        return shared.get("rag_query") or shared.get("user_input", "")

    def _judge_sufficient(self, query: str, context: str) -> tuple[bool, str]:
        """让 LLM 判断检索结果是否足以回答；不足则返回改写后的 query。"""
        system = (
            "你是知识检索评估器。判断检索到的上下文是否足以回答用户问题。\n"
            '返回 JSON: {"sufficient": true/false, "refined_query": "改写后的查询（不足时）"}'
        )
        msgs = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"问题: {query}\n\n检索上下文:\n{context}"},
        ]
        try:
            return self.llm.chat_json(msgs).get("sufficient", True), ""
        except Exception:
            return True, ""   # 解析失败默认充分，避免死循环

    def exec(self, query):
        context = search_knowledge({"query": query})
        refined = query
        for _ in range(self.max_rounds):
            ok, rq = self._judge_sufficient(query, context)
            if ok or not rq:
                break
            refined = rq
            context = search_knowledge({"query": refined})
        return {"context": context, "final_query": refined, "rounds": self.max_rounds}

    def post(self, shared, query, result):
        shared["rag_context"] = result["context"]
        shared["rag_query"] = result["final_query"]
        audit(shared, "agentic_rag", query=query[:60], final=result["final_query"][:60])
        return "default"
