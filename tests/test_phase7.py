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


# ===== 评测数据入审计 =====

class _StubLLM:
    """非 mock 桩 LLM：chat 返回预设 JSON，测 _record_eval 的 judge 路径（不调真实 API）。"""
    is_mock = False

    def __init__(self, resp):
        self._resp = resp

    def chat(self, messages):
        import json
        return json.dumps(self._resp, ensure_ascii=False)

    def chat_json(self, messages, max_retries=2):
        from app.llm.client import extract_json
        return extract_json(self.chat(messages))

    def health_check(self):
        return {"ok": True}


def test_record_eval_adds_metrics_and_judge_to_audit():
    """会话结束 → session_metrics（规则）+ session_judge（LLM 4 维打分）入审计，/trace 可见。"""
    from app.session.runner import _record_eval
    shared = {
        "session_id": "s-eval",
        "user_input": "查一下 O20260601001",
        "reply": "订单 O20260601001 已签收，金额 3999 元。",
        "audit": [
            {"event": "skill_selected", "skill": "order-query", "domain": "customer"},
            {"event": "tool_executed", "tool": "query_order"},
        ],
    }
    llm = _StubLLM({"relevance": 5, "accuracy": 5, "completeness": 4, "helpfulness": 5, "reason": "准确"})
    _record_eval(shared, llm, "s-eval", shared["reply"])
    events = [a["event"] for a in shared["audit"]]
    assert "session_metrics" in events
    assert "session_judge" in events
    m = next(a for a in shared["audit"] if a["event"] == "session_metrics")
    assert m["skill"] == "order-query" and m["tools_used"] == ["query_order"] and m["completed"] is True
    j = next(a for a in shared["audit"] if a["event"] == "session_judge")
    assert j["score"] == 4.75 and j["relevance"] == 5 and j["completeness"] == 4


def test_record_eval_skips_judge_for_mock():
    """mock LLM 不跑 judge（省成本），但仍记 session_metrics。"""
    from app.session.runner import _record_eval
    from app.llm.client import MockLLM
    shared = {"session_id": "s2", "user_input": "x", "reply": "y", "audit": []}
    _record_eval(shared, MockLLM(), "s2", "y")
    events = [a["event"] for a in shared["audit"]]
    assert "session_metrics" in events
    assert "session_judge" not in events


# ===== 度量分（规则）=====

def test_compute_metric_score_clean_session():
    """干净会话：工具命中/产物可用/引用真实/无滥用 全 1 → 综合分 4。"""
    from app.eval.metrics import compute_metric_score
    shared = {
        "audit": [
            {"event": "skill_selected", "skill": "order-query"},
            {"event": "tool_executed", "tool": "query_order"},
        ],
        "loaded_skills": ["order-query"],
        "reply": "订单 O20260601001 金额 3999 元，已签收。",
        "tool_result": '{"order_id":"O20260601001","amount":3999.0,"status":"已签收"}',
        "history": [{"role": "user", "content": "查订单"}, {"role": "assistant", "content": "3999"}],
    }
    m = compute_metric_score(shared)
    assert m["tool_accuracy"] == 1
    assert m["artifact_usable"] == 1
    assert m["citation_authentic"] == 1
    assert m["no_abuse"] == 1
    assert m["metric_score"] == 4
    assert m["est_tokens"] > 0


def test_compute_metric_score_fabricated_numbers():
    """reply 含工具结果里没有的数字 → 引用真实性 0 → 综合分 3。"""
    from app.eval.metrics import compute_metric_score
    shared = {
        "audit": [{"event": "tool_executed", "tool": "query_order"}],
        "loaded_skills": ["order-query"],
        "reply": "订单金额 99999 元。",   # 99999 不在 tool_result
        "tool_result": '{"amount":3999.0}',
    }
    m = compute_metric_score(shared)
    assert m["citation_authentic"] == 0
    assert m["metric_score"] == 3


def test_compute_metric_score_tool_abuse():
    """同一工具连续调用 6 次 → 无滥用 0 → 综合分 3。"""
    from app.eval.metrics import compute_metric_score
    shared = {
        "audit": [{"event": "tool_executed", "tool": "query_order"} for _ in range(6)],
        "loaded_skills": ["order-query"],
        "reply": "订单 3999 元。",
        "tool_result": '{"amount":3999.0}',
    }
    m = compute_metric_score(shared)
    assert m["no_abuse"] == 0
    assert m["max_tool_run"] == 6
    assert m["metric_score"] == 3
