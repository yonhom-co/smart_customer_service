"""Skill 热加载测试：新丢 .md 即纳入索引与 SkillRouter，零代码改动。"""
import app.skills.loader as loader
from app.llm.client import MockLLM
from app.nodes.decision import SkillRouter


def _skill_md(name):
    return (
        f"---\nname: {name}\ndescription: skill {name}\ntools: []\nrisk: auto\n"
        f"---\n# {name}\nbody\n"
    )


def test_new_skill_picked_up_without_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "skills_dir", lambda: tmp_path)
    (tmp_path / "a.md").write_text(_skill_md("a"), encoding="utf-8")
    assert {s.name for s in loader.load_skill_index()} == {"a"}

    # 丢一个新 skill，不重启
    (tmp_path / "b.md").write_text(_skill_md("b"), encoding="utf-8")
    idx = loader.load_skill_index()
    assert {s.name for s in idx} == {"a", "b"}


def test_router_index_reflects_new_skill(tmp_path, monkeypatch):
    """验收③：新 .md 进 skills/ → SkillRouter 自动纳入。"""
    monkeypatch.setattr(loader, "skills_dir", lambda: tmp_path)
    (tmp_path / "refund-flow.md").write_text(_skill_md("refund-flow"), encoding="utf-8")
    router = SkillRouter(MockLLM())
    shared = {"user_input": "x"}
    prep = router.prep(shared)
    assert "refund-flow" in [s.name for s in prep["skills"]]

    (tmp_path / "greet.md").write_text(_skill_md("greet"), encoding="utf-8")
    prep2 = router.prep(shared)            # 同一实例，下一次 prep 即纳入
    assert "greet" in [s.name for s in prep2["skills"]]
