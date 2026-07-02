"""Phase 6 测试：评测框架 + Judge + 指标采集。"""
from app.eval.framework import run_all
from app.eval.judge import Judgment, consistency_with_human
from app.eval.metrics import MetricsStore, SessionMetrics, collect_from_audit
from app.llm.client import MockLLM


# ===== 离线评测框架 =====

def test_run_all_covers_domains():
    r = run_all()
    assert set(r["domains"]) == {"routing", "rag", "text2sql", "flow"}
    s = r["summary"]
    assert s["_overall"]["rag_recall"] == 1.0
    assert s["_overall"]["sql_accuracy"] == 1.0
    assert s["_overall"]["flow_hitl_rate"] == 1.0


def test_routing_eval_guardrail():
    from app.eval.framework import eval_routing
    r = eval_routing()
    assert r.metrics["guardrail_accuracy"] == 1.0


def test_flow_eval_hitl():
    from app.eval.framework import eval_flow
    r = eval_flow()
    # 高风险工具都触发确认，只读都不触发
    assert r.metrics["rate"] == 1.0
    high = [c for c in r.cases if c["expect_human"]]
    assert all(c["ok"] for c in high)


# ===== LLM-as-Judge =====

def test_judge_returns_scores():
    script = [{"relevance": 5, "accuracy": 4, "completeness": 5, "helpfulness": 4, "reason": "准确"}]
    j = Judgment(relevance=5, accuracy=4, completeness=5, helpfulness=4, reason="准确")
    assert j.score == 4.5


def test_judge_with_mock_llm():
    from app.eval.judge import judge
    script = [{"relevance": 5, "accuracy": 5, "completeness": 4, "helpfulness": 5, "reason": "好"}]
    j = judge(MockLLM(script), "手机能退货吗", "未激活可7天无理由，已激活不支持")
    assert j.relevance == 5
    assert j.score == 4.75


def test_consistency_high():
    """LLM 与人工评分高度一致 → 相关系数接近 1。"""
    llm_scores = [4.5, 3.0, 5.0, 2.5, 4.0]
    human_scores = [4.0, 3.0, 5.0, 3.0, 4.0]
    r = consistency_with_human(llm_scores, human_scores)
    assert r > 0.7   # 高一致性


def test_consistency_low():
    """评分不一致 → 相关系数低。"""
    llm_scores = [5.0, 5.0, 5.0]
    human_scores = [1.0, 2.0, 3.0]
    r = consistency_with_human(llm_scores, human_scores)
    assert r < 0.5


# ===== 在线指标采集 =====

def test_collect_from_audit(tmp_path, monkeypatch):
    monkeypatch.setattr("app.eval.metrics.METRICS_PATH", tmp_path / "m.json")
    shared = {
        "user_input": "改价", "reply": "已改价",
        "audit": [
            {"event": "guardrail", "decision": "pass"},
            {"event": "skill_selected", "skill": "price-change", "domain": "flow"},
            {"event": "tool_executed", "tool": "change_price"},
            {"event": "human_confirm", "decision": "approved"},
        ],
    }
    m = collect_from_audit(shared, "s1")
    assert m.skill == "price-change"
    assert m.domain == "flow"
    assert m.hitl_triggered is True
    assert m.completed is True


def test_collect_guardrail_blocked():
    shared = {
        "user_input": "讲笑话", "reply": "转人工",
        "audit": [{"event": "guardrail", "decision": "human"}],
    }
    m = collect_from_audit(shared)
    assert m.guardrail_blocked is True
    assert m.completed is False   # 被拦截未正常完成


def test_metrics_store_summary(tmp_path):
    store = MetricsStore(tmp_path / "m.json")
    store.record(SessionMetrics(session_id="s1", user_input="q1", skill="data-query",
                                domain="data", completed=True))
    store.record(SessionMetrics(session_id="s2", user_input="q2", skill="price-change",
                                domain="flow", hitl_triggered=True, completed=True))
    s = store.summary()
    assert s["total_sessions"] == 2
    assert s["resolution_rate"] == 1.0
    assert s["human_intervention_rate"] == 0.5   # 2 会话 1 个 HITL
