"""产品语义索引：复用 RAG 的 embedder + KnowledgeStore。

为 query_order 的产品名模糊查询提供 embedding 语义匹配兜底。
从 product 表构建小型向量索引（每产品拼成 "name brand category sku" 文本向量化），
落盘到 product_index.json。LIKE 字面匹配未命中时，用语义匹配处理口语/同义词/错别字
（如「充电头」→ 充电器、「空气净化」→ 净化器）。
"""
from __future__ import annotations

import sqlite3

from app.config import ROOT
from app.rag.embedder import embed_query, embed_texts
from app.rag.models import KnowledgeStore
from app.sql.schema import DB_PATH

PRODUCT_INDEX_PATH = ROOT / "data" / "local" / "vector" / "product_index.json"

# 语义匹配阈值：bge 余弦相似度（normalize 后 0~1）。
# 实测正确匹配 0.42~0.64、噪声 0.30~0.36，0.40 为去噪/召回平衡点
_MATCH_THRESHOLD = 0.40


def build_product_index() -> KnowledgeStore:
    """从 product 表构建产品语义索引（覆盖式重建，与 init_db 同步）。"""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT sku, name, brand, category FROM product").fetchall()
    conn.close()
    store = KnowledgeStore()
    if rows:
        texts = [f"{name} {brand} {category} {sku}" for sku, name, brand, category in rows]
        embeddings = embed_texts(texts)
        for (sku, name, brand, category), text, emb in zip(rows, texts, embeddings):
            store.add(
                text=text, source=sku, embedding=emb,
                metadata={"sku": sku, "name": name, "brand": brand, "category": category},
            )
    store.save(PRODUCT_INDEX_PATH)
    return store


def semantic_match_skus(query: str, top_k: int = 3,
                        threshold: float = _MATCH_THRESHOLD) -> list[str]:
    """语义匹配产品，返回命中产品 sku 列表（按相似度降序）。

    索引不存在时返回空列表（embedding 是增强非硬依赖，回退纯 LIKE）。
    """
    if not PRODUCT_INDEX_PATH.exists():
        return []
    store = KnowledgeStore.load(PRODUCT_INDEX_PATH)
    if not store.chunks:
        return []
    hits = store.search(embed_query(query), top_k=top_k)
    return [c.metadata["sku"] for c, score in hits if score > threshold]


if __name__ == "__main__":
    store = build_product_index()
    print(f"产品索引已构建: {PRODUCT_INDEX_PATH} ({len(store)} 个产品)")
