"""RAG 单元测试：切块、入库、检索、重排、知识库更新即生效。

注意：embedding 测试需加载本地模型（首次慢），但只测逻辑正确性，不调 LLM API。
"""
from pathlib import Path

import app.rag.ingest as ingest_mod
from app.rag.chunker import chunk_markdown
from app.rag.models import KnowledgeStore


def test_chunker_splits_by_heading():
    md = (
        "## 退款政策\n能良电商支持7天无理由退货，自签收次日零时起算。"
        "适用手机数码配件小家电等大部分商品，不适用已激活商品。\n"
        "## 换货流程\n自签收15天内出现性能故障可申请换货，需提供故障检测报告，"
        "换货运费由能良承担，同型号同规格更换。"
    )
    # 用较小 min_chars 避免短段被合并（默认80对中文偏大）
    chunks = chunk_markdown(md, min_chars=20)
    assert len(chunks) == 2
    assert chunks[0].heading == "退款政策"
    assert "7天无理由" in chunks[0].text
    assert "换货" in chunks[1].text


def test_chunker_skips_meta_quote_blocks():
    md = "## 段1\n> 这是说明元信息\n> 不应入库\n实际内容。"
    chunks = chunk_markdown(md)
    assert all("说明元信息" not in c.text for c in chunks)
    assert any("实际内容" in c.text for c in chunks)


def test_store_search_returns_relevant(tmp_path):
    store = KnowledgeStore(_path=tmp_path / "k.json")
    # 用人造 embedding 模拟：相关文本向量接近
    store.add("手机退款流程", "faq.md", [1.0, 0.0, 0.0])
    store.add("耳机续航参数", "products.md", [0.0, 1.0, 0.0])
    store.add("改价规则", "rules.md", [0.0, 0.0, 1.0])
    hits = store.search([1.0, 0.0, 0.0], top_k=2)
    assert hits[0][0].text == "手机退款流程"
    assert hits[0][1] > 0.99   # 余弦相似度接近 1


def test_store_persist_and_load(tmp_path):
    p = tmp_path / "k.json"
    s1 = KnowledgeStore(_path=p)
    s1.add("文本A", "a.md", [0.1, 0.2])
    s1.save(p)
    s2 = KnowledgeStore.load(p)
    assert len(s2) == 1
    assert s2.chunks[0].text == "文本A"


def test_knowledge_update_no_code_change(tmp_path, monkeypatch):
    """验收③：知识库更新后无需改代码即生效——重入库即更新。"""
    store = KnowledgeStore(_path=tmp_path / "k.json")
    # 模拟入库一个文档
    store.add("旧内容", "doc.md", [1.0, 0.0])
    assert len(store) == 1
    # 重入库（先清旧 source 再加新）
    n = store.update_source("doc.md")
    assert n == 1
    store.add("新内容", "doc.md", [1.0, 0.0])
    assert len(store) == 1              # 旧的被清，只剩新的
    assert store.chunks[0].text == "新内容"


def test_rerank_reorders_by_keyword():
    """重排应让含查询关键词的 chunk 排前（中文 bigram 分词后有效）。"""
    from app.rag.reranker import rerank
    store = KnowledgeStore()
    # faq 向量分低，但文本含查询关键词；products 向量分高但无关
    store.add("退款到账时间是48小时", "faq.md", [0.9, 0.1])
    store.add("耳机续航35小时", "products.md", [0.95, 0.05])
    hits = store.search([0.95, 0.05], top_k=2)
    assert hits[0][0].source == "products.md"   # 重排前 products 靠前
    reranked = rerank("退款到账时间", hits, top_k=2)
    assert reranked[0][0].source == "faq.md"    # 重排后 faq 靠前
