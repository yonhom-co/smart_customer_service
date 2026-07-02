"""入库 pipeline：文档 → 切块 → embedding → 入向量库。

支持 markdown/txt。重入库某文档时先清旧 chunks（按 source）。
"""
from __future__ import annotations

from pathlib import Path

from app.audit import audit
from app.config import ROOT, load_config
from app.rag.chunker import chunk_markdown
from app.rag.embedder import embed_texts
from app.rag.models import KnowledgeStore


def vector_dir() -> Path:
    cfg = load_config().get("vector", {})
    p = Path(cfg.get("dir", "./data/local/vector"))
    if not p.is_absolute():
        p = (ROOT / p).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def store_path() -> Path:
    return vector_dir() / "knowledge.json"


def load_store() -> KnowledgeStore:
    return KnowledgeStore.load(store_path())


def ingest_file(path: Path, store: KnowledgeStore, category: str = "") -> int:
    """入库单个文档，返回新增 chunk 数。"""
    text = path.read_text(encoding="utf-8")
    chunks = chunk_markdown(text)
    # 先清旧（按 source 重入库）
    store.update_source(path.name)
    texts = [c.text for c in chunks]
    embeddings = embed_texts(texts)
    for c, emb in zip(chunks, embeddings):
        store.add(
            text=c.text, source=path.name, embedding=emb,
            metadata={"heading": c.heading, "category": category or path.stem},
        )
    store.save(store_path())
    return len(chunks)


def ingest_dir(dir_path: Path, store: KnowledgeStore | None = None) -> dict[str, int]:
    """批量入库目录下所有 .md/.txt。返回 {文件名: chunk数}。"""
    store = store or load_store()
    result: dict[str, int] = {}
    for p in sorted(dir_path.glob("*.md")) + sorted(dir_path.glob("*.txt")):
        result[p.name] = ingest_file(p, store)
    return result
