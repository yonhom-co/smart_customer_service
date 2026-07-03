"""Skill 加载器测试（Phase 0 验收）。

验证 parse_skill 正确解析 frontmatter + 正文，且 load_skill_index 跳过 _ 前缀模板。
"""
from pathlib import Path

import app.skills.loader as loader
from app.skills.loader import load_skill_index, parse_skill

SKILL_TEXT = """\
---
name: refund-flow
description: 处理售后退款申请，金额>500需审核
tools: [query_order, calc_refund, create_refund]
risk: audit
---

# 退款流程
1. 调 query_order 取订单详情
2. 算退款金额
3. create_refund
"""


def test_parse_skill(tmp_path: Path):
    p = tmp_path / "refund-flow.md"
    p.write_text(SKILL_TEXT, encoding="utf-8")
    s = parse_skill(p)
    assert s is not None
    assert s.name == "refund-flow"
    assert "query_order" in s.tools
    assert s.risk == "audit"
    assert "退款流程" in s.body


def test_parse_skill_no_frontmatter(tmp_path: Path):
    p = tmp_path / "bad.md"
    p.write_text("just text, no frontmatter", encoding="utf-8")
    assert parse_skill(p) is None


def test_load_skill_index_skips_underscore(tmp_path: Path, monkeypatch):
    (tmp_path / "_template.md").write_text(SKILL_TEXT, encoding="utf-8")
    (tmp_path / "refund-flow.md").write_text(SKILL_TEXT, encoding="utf-8")
    monkeypatch.setattr(loader, "skills_dir", lambda: tmp_path)
    idx = load_skill_index()
    assert len(idx) == 1
    assert idx[0].name == "refund-flow"


def test_real_skills_index_has_readonly_order_query():
    """梳理技能列表：含只读 order-query，与退款写流程 refund-flow 区分。

    回归："看看耳机订单详情"是只读查询，此前因唯一带 query_order 的 skill 是
    refund-flow（audit 写流程）而被误选。
    """
    idx = {s.name: s for s in load_skill_index()}
    assert "order-query" in idx
    oq = idx["order-query"]
    assert "query_order" in oq.tools
    assert oq.risk == "auto"          # 只读，无需人工确认
    assert oq.domain == "customer"
    # refund-flow 仍为退款写流程（audit），且描述聚焦退款/退货
    rf = idx["refund-flow"]
    assert rf.risk == "audit"
    assert "退款" in rf.description or "退货" in rf.description
