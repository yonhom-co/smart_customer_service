"""文档切块器：markdown/txt → Chunk。

策略：
- 按 markdown 二级/三级标题（## / ###）分段，保留标题作为 chunk 上下文
- 超长段按 max_chars 二次切分（不破坏句子）
- 过短段（<min_chars）合并到上一段
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class TextChunk:
    text: str
    heading: str = ""   # 所属标题，作为 metadata


def _is_heading(line: str) -> tuple[int, str] | None:
    """返回 (级别, 标题文本) 或 None。"""
    m = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    return None


def chunk_markdown(text: str, max_chars: int = 600, min_chars: int = 80) -> list[TextChunk]:
    """按标题分段 + 超长切分 + 过短合并。"""
    lines = text.split("\n")
    sections: list[tuple[str, str]] = []   # (heading, body)
    cur_heading, cur_body = "", []

    for line in lines:
        h = _is_heading(line)
        if h and h[0] <= 3:   # 一二三级标题分段
            if cur_body:
                sections.append((cur_heading, "\n".join(cur_body)))
            cur_heading, cur_body = h[1], []
        else:
            cur_body.append(line)
    if cur_body:
        sections.append((cur_heading, "\n".join(cur_body)))

    chunks: list[TextChunk] = []
    for heading, body in sections:
        body = body.strip()
        if not body:
            continue
        # 跳过纯元信息块（> 引用块、纯链接、文件头说明），不作为知识入库
        non_meta = "\n".join(
            ln for ln in body.split("\n")
            if ln.strip() and not ln.lstrip().startswith(">")
        ).strip()
        if not non_meta:
            continue
        body = non_meta
        # 超长按句号/换行切分
        if len(body) > max_chars:
            parts = re.split(r"(?<=[。！？\n])", body)
            buf = ""
            for p in parts:
                if not p:
                    continue
                if len(buf) + len(p) > max_chars and buf:
                    chunks.append(TextChunk(buf, heading))
                    buf = p
                else:
                    buf += p
            if buf.strip():
                chunks.append(TextChunk(buf, heading))
        else:
            chunks.append(TextChunk(body, heading))

    # 过短合并到上一段
    merged: list[TextChunk] = []
    for c in chunks:
        if merged and len(c.text) < min_chars:
            merged[-1].text += "\n" + c.text
        else:
            merged.append(c)
    return merged or chunks
