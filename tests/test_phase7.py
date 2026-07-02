"""Phase 7 测试：feature flag + trace + 可观测性端点。"""
import app.skills.loader as loader
from app.feature_flag import flag_for_role, get_flag, is_skill_enabled, is_tool_enabled


# ===== Feature Flag =====

def test_flag_default_true():
    assert get_flag("nonexistent") is True
    assert get_flag("nonexistent", default=False) is False


def test_skill_flag_excludes_from_index(tmp_path, monkeypatch):
    """skill flag 关闭 → 不入索引（紧急下线）。"""
    monkeypatch.setattr(loader, "skills_dir", lambda: tmp_path)
    (tmp_path / "a.md").write_text(
        "---\nname: a\ndescription: x\ntools: []\nrisk: auto\ndomain: data\n---\nbody\n", encoding="utf-8")
    (tmp_path / "b.md").write_text(
        "---\nname: b\ndescription: x\ntools: []\nrisk: auto\ndomain: data\n---\nbody\n", encoding="utf-8")
    # 默认都入索引
    assert {s.name for s in loader.load_skill_index()} == {"a", "b"}
    # 关闭 a：mock is_skill_enabled（loader 内部从 feature_flag 导入）
    import app.feature_flag as ff
    monkeypatch.setattr(ff, "is_skill_enabled", lambda name: name != "a")
    assert {s.name for s in loader.load_skill_index()} == {"b"}


def test_role_based_grayscale(monkeypatch):
    """按角色灰度：flag 值为 dict。"""
    monkeypatch.setattr("app.feature_flag.load_config",
                        lambda: {"feature_flags": {"new_feat": {"supervisor": True, "operator": False}}})
    assert flag_for_role("new_feat", "supervisor") is True
    assert flag_for_role("new_feat", "operator") is False
    assert flag_for_role("new_feat", "customer_service") is True  # 默认


def test_tool_disabled():
    """工具级开关默认开。"""
    assert is_tool_enabled("change_price") is True


# ===== Trace 全链路 =====

def test_trace_session_collects_events(tmp_path, monkeypatch):
    """audit 落盘 + trace_session 查询。"""
    import app.audit as audit_mod
    monkeypatch.setattr(audit_mod, "AUDIT_LOG_PATH", tmp_path / "audit.log")
    audit_mod._configured = False
    shared = {"session_id": "test-s1"}
    audit_mod.audit(shared, "skill_selected", skill="x")
    audit_mod.audit(shared, "tool_executed", tool="y")
    trace = audit_mod.trace_session("test-s1")
    assert len(trace) == 2
    assert trace[0]["event"] == "skill_selected"
    assert trace[0]["session"] == "test-s1"
    # 其他 session 查不到
    assert audit_mod.trace_session("other") == []


def test_new_shared_has_session_id():
    from app.agent import new_shared
    s = new_shared("hi", session_id="my-sess")
    assert s["session_id"] == "my-sess"
    s2 = new_shared("hi")
    assert s2["session_id"].startswith("s")  # 自动生成


# ===== 可观测性端点 =====

def test_health_endpoint():
    from fastapi.testclient import TestClient
    from app.web.app import app
    c = TestClient(app)
    r = c.get("/health")
    assert r.status_code == 200
    j = r.json()
    assert "llm" in j and "knowledge_chunks" in j and "db_ready" in j


def test_trace_endpoint():
    from fastapi.testclient import TestClient
    from app.web.app import app
    c = TestClient(app)
    r = c.get("/trace/nonexistent-session")
    assert r.status_code == 200
    assert r.json()["count"] == 0


def test_roles_endpoint():
    from fastapi.testclient import TestClient
    from app.web.app import app
    c = TestClient(app)
    r = c.get("/roles")
    assert r.status_code == 200
    roles = r.json()
    assert "operator" in roles
    assert "customer_service" in roles
    assert "change_price" in roles["operator"]


def test_metrics_endpoint():
    from fastapi.testclient import TestClient
    from app.web.app import app
    c = TestClient(app)
    r = c.get("/metrics")
    assert r.status_code == 200
    assert "total_sessions" in r.json()
