"""Embedder：本地 sentence-transformers (bge-small-zh-v1.5)。

单例懒加载（模型只加载一次，省内存）。bge 中文检索需对 query 加前缀"为这个句子生成表示以用于检索相关文章："。
国内默认走 hf-mirror.com 镜像加速（避免 huggingface.co 直连慢）。
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："

# 国内镜像加速：未显式设置时默认走 hf-mirror.com
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")
# 模型已下载后离线运行，避免每次检索都联网校验文件（省 30s+ HEAD 请求）
if (Path.home() / ".cache/huggingface").exists():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")


@lru_cache(maxsize=1)
def _get_model():
    """懒加载模型（首次调用才加载，避免导入即下载）。"""
    from sentence_transformers import SentenceTransformer
    cache = os.path.expanduser("~/.cache/huggingface")
    return SentenceTransformer(_MODEL_NAME, cache_folder=cache)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """对文档切块编码。"""
    if not texts:
        return []
    model = _get_model()
    return model.encode(texts, normalize_embeddings=True).tolist()


def embed_query(query: str) -> list[float]:
    """对查询编码（bge 需加 query 前缀提升检索效果）。"""
    model = _get_model()
    return model.encode([_QUERY_PREFIX + query], normalize_embeddings=True)[0].tolist()


def dim() -> int:
    """返回 embedding 维度。"""
    return len(embed_texts(["测"])[0])
