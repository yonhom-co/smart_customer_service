"""知识库数据模型。

KnowledgeStore 内存向量库（Phase 2 起步用，零外部服务依赖）：
- chunks: 文档切块，每块含 id/text/metadata/source
- 向量化由 Embedder 提供，检索用余弦相似度
- 持久化：JSON 落盘到 VECTOR_DIR，启动时加载
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
import numpy as np


@dataclass
class Chunk:
    id: str
    text: str
    source: str                # 来源文档
    metadata: dict = field(default_factory=dict)   # 如 category/sku/tags
    embedding: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class KnowledgeStore:
    """内存向量库 + JSON 持久化。embedding 为 numpy 数组便于检索。"""
    chunks: list[Chunk] = field(default_factory=list)
    _matrix: np.ndarray | None = field(default=None, repr=False)
    _path: Path | None = field(default=None, repr=False)

    @classmethod
    def load(cls, path: Path) -> "KnowledgeStore":
        store = cls(_path=path)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            store.chunks = [Chunk(**c) for c in data.get("chunks", [])]
            store._rebuild_matrix()
        return store

    def save(self, path: Path | None = None) -> None:
        path = path or self._path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"chunks": [c.to_dict() for c in self.chunks]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add(self, text: str, source: str, embedding: list[float], metadata: dict | None = None) -> Chunk:
        chunk = Chunk(
            id=uuid.uuid4().hex[:12], text=text, source=source,
            metadata=metadata or {}, embedding=list(embedding),
        )
        self.chunks.append(chunk)
        self._matrix = None  # 标记需重建
        return chunk

    def remove(self, chunk_id: str) -> bool:
        before = len(self.chunks)
        self.chunks = [c for c in self.chunks if c.id != chunk_id]
        removed = len(self.chunks) < before
        if removed:
            self._matrix = None
        return removed

    def update_source(self, source: str) -> int:
        """按来源删除（重入库某文档时先清旧）。"""
        before = len(self.chunks)
        self.chunks = [c for c in self.chunks if c.source != source]
        n = before - len(self.chunks)
        if n:
            self._matrix = None
        return n

    def _rebuild_matrix(self) -> None:
        if not self.chunks:
            self._matrix = None
            return
        self._matrix = np.array([c.embedding for c in self.chunks], dtype=np.float32)

    def search(self, query_emb: list[float], top_k: int = 5) -> list[tuple[Chunk, float]]:
        """余弦相似度检索，返回 (chunk, score) 列表降序。"""
        if not self.chunks:
            return []
        if self._matrix is None:
            self._rebuild_matrix()
        q = np.array(query_emb, dtype=np.float32)
        q = q / (np.linalg.norm(q) + 1e-9)
        mat = self._matrix / (np.linalg.norm(self._matrix, axis=1, keepdims=True) + 1e-9)
        scores = mat @ q
        top = np.argsort(-scores)[:top_k]
        return [(self.chunks[i], float(scores[i])) for i in top]

    def __len__(self) -> int:
        return len(self.chunks)
