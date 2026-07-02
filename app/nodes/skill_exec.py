"""SkillExec：加载选中 skill 的完整 markdown 正文进上下文（按需加载，省 token）。"""
from __future__ import annotations

from pocketflow import Node

from app.audit import audit
from app.skills.loader import parse_skill
from app.skills.loader import skills_dir


class SkillExec(Node):
    """加载 chosen_skill 的正文到 shared['skill_bodies']，供 DecideAction 引用。"""

    def prep(self, shared):
        return shared.get("chosen_skill")

    def exec(self, name):
        if not name:
            return None
        for p in skills_dir().glob("*.md"):
            if p.name.startswith("_"):
                continue
            s = parse_skill(p)
            if s and s.name == name:
                return s
        return None

    def post(self, shared, name, skill):
        if skill is None:
            audit(shared, "skill_not_found", skill=name)
            shared["reply"] = f"skill {name} 未找到"
            return "done"
        shared.setdefault("skill_bodies", {})[skill.name] = skill.body
        shared.setdefault("loaded_skills", []).append(skill.name)
        audit(shared, "skill_loaded", skill=skill.name, declared_risk=skill.risk)
        return "default"
