"""RAG 评测集与召回率指标（验收用）。

评测集：query → 期望命中的来源(可多个)。召回率 = Top-K 命中期望来源的比例。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.nodes.rag import retrieve


@dataclass
class EvalCase:
    query: str
    expected_sources: list[str]   # 期望命中的 chunk.source（文件名）


EVAL_SET: list[EvalCase] = [
    EvalCase("手机激活了还能退货吗", ["faq.md"]),
    EvalCase("星耀X9手机电池多大容量", ["products.md"]),
    EvalCase("退款多久能到账", ["faq.md"]),
    EvalCase("改价需要谁确认", ["platform_rules.md"]),
    EvalCase("空气净化器滤芯多久换", ["products.md"]),
    EvalCase("耳机续航多长", ["products.md"]),
    EvalCase("保修期内维修要多久", ["faq.md"]),
    EvalCase("新品上架需要什么资质", ["platform_rules.md"]),
    EvalCase("换货条件是什么", ["faq.md"]),
    EvalCase("65W充电器支持哪些协议", ["products.md"]),
]


def recall_at_k(top_k: int = 3) -> dict:
    """计算 Top-K 召回率：query 的检索结果中是否命中任一期望来源。"""
    results = []
    hit = 0
    for case in EVAL_SET:
        hits = retrieve(case.query, top_k=top_k + 2, rerank_k=top_k)
        got_sources = {h[0].source for h in hits[:top_k]}
        ok = bool(got_sources & set(case.expected_sources))
        results.append((case.query, ok, list(got_sources)))
        if ok:
            hit += 1
    return {
        "total": len(EVAL_SET),
        "hit": hit,
        "recall_at_k": round(hit / len(EVAL_SET), 3),
        "top_k": top_k,
        "details": results,
    }
