"""知识管理雏形：条目 CRUD + 重入库 + 评测（命令行）。

用法：
  python -m app.rag.admin ingest [dir]   # 入库目录（默认 data/knowledge）
  python -m app.rag.admin list           # 列出所有 chunk
  python -m app.rag.admin remove <id>    # 删除某 chunk
  python -m app.rag.admin reset          # 清空知识库
  python -m app.rag.admin eval           # 跑评测集看召回率
  python -m app.rag.admin search <query> # 检索测试
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from app.config import ROOT
from app.nodes.rag import retrieve
from app.rag.evalset import recall_at_k
from app.rag.ingest import ingest_dir, load_store


def cmd_ingest(args: list[str]):
    d = Path(args[0]) if args else ROOT / "data" / "knowledge"
    result = ingest_dir(d)
    print("入库完成：")
    for f, n in result.items():
        print(f"  {f}: {n} chunks")
    print(f"总计 {sum(result.values())} chunks")


def cmd_list(_args):
    store = load_store()
    print(f"知识库共 {len(store)} chunks：")
    for c in store.chunks:
        print(f"  [{c.id}] {c.source} | {c.metadata.get('heading', '')} | {c.text[:50]}")


def cmd_remove(args):
    if not args:
        print("用法: remove <chunk_id>"); return
    store = load_store()
    if store.remove(args[0]):
        store.save()
        print(f"已删除 {args[0]}")
    else:
        print(f"未找到 {args[0]}")


def cmd_reset(_args):
    store = load_store()
    store.chunks = []
    store._matrix = None
    store.save()
    print("知识库已清空")


def cmd_eval(_args):
    r = recall_at_k(top_k=3)
    print(f"Top-3 召回率: {r['hit']}/{r['total']} = {r['recall_at_k']}")
    for q, ok, got in r["details"]:
        mark = "✓" if ok else "✗"
        print(f"  {mark} {q}  -> {got}")


def cmd_search(args):
    if not args:
        print("用法: search <query>"); return
    q = " ".join(args)
    hits = retrieve(q, top_k=5, rerank_k=3)
    print(f"查询: {q}\n命中 {len(hits)} 条：")
    for c, s in hits:
        print(f"  [{s:.3f}] {c.source} | {c.metadata.get('heading','')}")
        print(f"        {c.text[:100]}")


COMMANDS = {
    "ingest": cmd_ingest, "list": cmd_list, "remove": cmd_remove,
    "reset": cmd_reset, "eval": cmd_eval, "search": cmd_search,
}


def main():
    args = sys.argv[1:]
    if not args or args[0] not in COMMANDS:
        print("用法: python -m app.rag.admin <ingest|list|remove|reset|eval|search> [args]")
        print(__doc__)
        sys.exit(1)
    COMMANDS[args[0]](args[1:])


if __name__ == "__main__":
    main()
