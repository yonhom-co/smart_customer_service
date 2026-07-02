"""Skill 加载器：扫描 skills/*.md，解析 frontmatter 生成索引。

混合方案的业务可变层入口：业务/运营在 skills/ 丢一个 markdown 即新增能力，
零代码改动。Phase 0 只做索引生成；SkillRouter/SkillExec 节点在 Phase 1 实现。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.config import ROOT, load_config

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)


@dataclass
class SkillIndex:
    """单个 skill 的索引项（拼进 Agent Prompt 的能力清单）。"""
    name: str
    description: str
    tools: list = field(default_factory=list)
    risk: str = "auto"      # auto / confirm / audit，与 config.security 风险矩阵对齐
    domain: str = "general" # customer / data / flow / report，二级路由分组
    body: str = ""          # markdown 正文，命中时才加载进上下文
    path: str = ""


# 域定义（二级路由用）
DOMAINS = {
    "customer": "客服问答（商品咨询/退换货/物流/售后）",
    "data": "数据查询与报表（销量/库存/销售额/退款率/日报/品类分析）",
    "flow": "业务流程操作（改价/上下架/补货/报活动，写操作需确认）",
}


def skills_dir() -> Path:
    cfg = load_config()["skills"]
    p = Path(cfg["dir"])
    if not p.is_absolute():
        p = (ROOT / cfg["dir"]).resolve()
    return p


def parse_skill(path: Path) -> SkillIndex | None:
    """解析单个 skill 文件的 frontmatter + 正文。"""
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(text)
    if not m:
        return None
    meta = yaml.safe_load(m.group(1)) or {}
    return SkillIndex(
        name=meta.get("name", path.stem),
        description=meta.get("description", ""),
        tools=meta.get("tools", []),
        risk=meta.get("risk", "auto"),
        domain=meta.get("domain", "general"),
        body=m.group(2).strip(),
        path=str(path),
    )


def load_skill_index() -> list[SkillIndex]:
    """扫描 skills/ 生成索引；_ 前缀文件视为模板，不纳入。

    Phase 7：feature flag 关闭的 skill 不入索引（紧急下线/灰度）。
    """
    from app.feature_flag import is_skill_enabled
    d = skills_dir()
    if not d.exists():
        return []
    out: list[SkillIndex] = []
    for p in sorted(d.glob("*.md")):
        if p.name.startswith("_"):
            continue
        skill = parse_skill(p)
        if skill and is_skill_enabled(skill.name):
            out.append(skill)
    return out
