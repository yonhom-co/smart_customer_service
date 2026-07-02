"""重排器：对检索结果二次打分，提升 Top-K 精度。

Phase 2 起步用轻量关键词重排（BM25 式，纯 numpy，无 API）：
向量召回粗筛 → 关键词重排精排。后续可换 LLM/cross-encoder 重排。
"""
from __future__ import annotations

import re
from collections import Counter

from app.rag.models import Chunk


def _tokenize(text: str) -> list[str]:
    """中文友好的 token 化：英文按词、中文按字（bigram 提升匹配）。

    无 jieba 依赖：中文逐字 + 相邻二字组作为 token，使关键词重排对中文有效。
    """
    text = text.lower()
    # 英文/数字 token
    en_tokens = re.findall(r"[a-z0-9]+", text)
    # 中文字符序列
    cn_seqs = re.findall(r"[一-鿿]+", text)
    cn_tokens: list[str] = []
    for seq in cn_seqs:
        # 单字 + bigram
        cn_tokens.extend(list(seq))
        cn_tokens.extend(seq[i:i + 2] for i in range(len(seq) - 1))
    return en_tokens + cn_tokens


def _bm25_score(query_tokens: list[str], doc_tokens: list[str], avg_dl: float, df: Counter, n_docs: int) -> float:
    """单文档 BM25 分数（df 来自当前候选集，近似）。"""
    k1, b = 1.5, 0.75
    dl = len(doc_tokens)
    tf = Counter(doc_tokens)
    score = 0.0
    for q in query_tokens:
        if q not in tf:
            continue
        idf = max(0, (n_docs - df.get(q, 0) + 0.5) / (df.get(q, 0) + 0.5))
        score += idf * (tf[q] * (k1 + 1)) / (tf[q] + k1 * (1 - b + b * dl / avg_dl))
    return score


def rerank(query: str, results: list[tuple[Chunk, float]], top_k: int = 3) -> list[tuple[Chunk, float]]:
    """对向量检索结果做关键词重排，融合向量分。"""
    if not results:
        return []
    q_tokens = _tokenize(query)
    if not q_tokens:
        return results[:top_k]
    docs_tokens = [_tokenize(c.text) for c, _ in results]
    avg_dl = sum(len(d) for d in docs_tokens) / len(docs_tokens) if docs_tokens else 1
    df = Counter()
    for d in docs_tokens:
        for t in set(d):
            df[t] += 1
    n_docs = len(docs_tokens)
    fused = []
    for (chunk, vec_score), doc_tokens in zip(results, docs_tokens):
        bm = _bm25_score(q_tokens, doc_tokens, avg_dl, df, n_docs)
        # 融合：向量分(0-1) + 关键词分(归一化)。向量为主，关键词为辅。
        fused.append((chunk, vec_score * 0.7 + min(bm, 10) / 10 * 0.3))
    fused.sort(key=lambda x: -x[1])
    return fused[:top_k]
