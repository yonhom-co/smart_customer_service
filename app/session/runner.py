"""异步 HITL Runner：跑 flow，处理暂停/恢复。

run_session(session_id, message, role):
  - 创建/加载会话
  - 跑 flow；若遇 PendingConfirmationError → 持久化 pending，返回 awaiting
  - 正常完成 → 持久化结果，返回 completed

decide(session_id, decision):
  - 加载会话，注入决策（approved/rejected）到 human_decisions
  - 重跑 flow（只读工具幂等可重放；写操作在确认后才执行，不会重复执行）
  - 返回新状态
"""
from __future__ import annotations

from typing import Callable

from app.llm.client import AnthropicLLM, MockLLM, get_llm
from app.audit import audit
from app.session.pending import PendingConfirmationError
from app.session.store import SessionStore

# 事件回调类型：on_event(event_type: str, data: dict)
EventHandler = Callable[[str, dict], None]

# 推送给前端的事件类型（其余 audit 事件内部用）
PUSH_EVENTS = {"skill_selected", "tool_executed", "risk_gate", "human_confirm", "guardrail"}


def _emit_audit(shared: dict, on_event: EventHandler | None) -> None:
    """把新产生的 audit 事件推给前端（仅 PUSH_EVENTS 类型）。"""
    if not on_event:
        return
    for a in shared.get("audit", []):
        if a.get("event") in PUSH_EVENTS and not a.get("_pushed"):
            on_event("step", a)
            a["_pushed"] = True


def _stream_reply(shared: dict, llm, on_event: EventHandler | None) -> str:
    """用 llm.stream() 逐字生成最终回复，逐 token 推送。返回完整 reply。"""
    reply = shared.get("reply", "")
    # mock 或无 reply：直接分块推
    if not isinstance(llm, AnthropicLLM) or not reply:
        if on_event:
            for i in range(0, len(reply), 8):
                on_event("token", {"text": reply[i:i + 8]})
        return reply
    # live：用 history 流式重放最终回复
    history = shared.get("history", [])
    msgs = [{"role": "system",
             "content": "你是能良电商AI助手。基于对话历史与工具执行结果，流式输出最终回复。"},
            *history,
            {"role": "user", "content": "请给出最终回复。"}]
    collected = ""
    try:
        for tok in llm.stream(msgs):
            collected += tok
            if on_event:
                on_event("token", {"text": tok})
        return collected or reply
    except Exception:
        # 流式失败，用已生成的 reply 分块推
        if on_event:
            for i in range(0, len(reply), 8):
                on_event("token", {"text": reply[i:i + 8]})
        return reply


def _load_shared_from_session(sess) -> dict:
    """从持久化会话重建 shared（含已加载 skill 正文）。"""
    from app.agent import new_shared   # 延迟导入避免循环
    shared = new_shared(
        sess.user_input, human_decisions=[],  # 决策由 decide 注入
        role=sess.role, session_id=sess.session_id,
    )
    shared["history"] = sess.history
    shared["loaded_skills"] = sess.loaded_skills
    shared["skill_bodies"] = sess.skill_bodies
    shared["audit"] = sess.audit
    shared["interactive"] = False   # Web 模式
    return shared


def _persist_shared(store: SessionStore, sess, shared, status: str, reply: str = "") -> None:
    """把 shared 状态写回会话。"""
    sess.history = shared.get("history", [])
    sess.loaded_skills = shared.get("loaded_skills", [])
    sess.skill_bodies = shared.get("skill_bodies", {})
    sess.audit = shared.get("audit", [])
    sess.status = status
    sess.reply = reply or shared.get("reply", "")
    store.update(sess)


def _record_eval(shared: dict, llm, session_id: str, reply: str) -> None:
    """会话结束采集评测数据入审计（→ /trace 可见，体现"效果可量化"）。

    - session_metrics：从 audit 派生（解决率/工具/HITL/是否完成），规则计算无 LLM 成本
    - session_judge：仅对真实 LLM 且有回复时跑 LLM-as-Judge（4 维打分）；mock/无回复跳过省成本
    """
    from app.eval.metrics import collect_from_audit, compute_metric_score
    metrics = collect_from_audit(shared, session_id)
    audit(shared, "session_metrics", **metrics.to_dict())
    # 度量分（纯规则，无 LLM 成本）：工具准确率/产物可用/引用真实/无滥用 + token 观测
    audit(shared, "session_metric_score", **compute_metric_score(shared))
    if reply and not llm.is_mock:
        from app.eval.judge import judge as _judge
        try:
            # 传 tool_result 作 context，让 judge 据实核准确性（而非凭空猜）
            j = _judge(llm, shared.get("user_input", ""), reply,
                       context=str(shared.get("tool_result", ""))[:500])
            audit(shared, "session_judge", score=j.score,
                  relevance=j.relevance, accuracy=j.accuracy,
                  completeness=j.completeness, helpfulness=j.helpfulness,
                  reason=(j.reason or "")[:120])
        except Exception as e:
            audit(shared, "session_judge", error=str(e)[:100])


def run_session(session_id: str, message: str, role: str = "operator",
                llm=None, store: SessionStore | None = None,
                on_event: EventHandler | None = None) -> dict:
    """跑会话。on_event 实时推送步骤/流式token。返回 {status, reply, pending?, audit}。"""
    from app.agent import build_agent_flow   # 延迟导入避免循环
    store = store or SessionStore()
    llm = llm or get_llm()

    # 多轮会话：已存在则追加新消息（保留历史），否则新建
    sess = store.get(session_id)
    if sess is None:
        sess = store.create(session_id, role, message)
    else:
        sess.user_input = message
        sess.role = role
        sess.history.append({"role": "user", "content": message})
        sess.status = "running"
        sess.pending = None
        store.update(sess)
    shared = _load_shared_from_session(sess)
    shared["interactive"] = False

    flow, _ = build_agent_flow(llm)
    try:
        flow.run(shared)
        # 推送执行步骤
        _emit_audit(shared, on_event)
        # 流式生成最终回复
        reply = _stream_reply(shared, llm, on_event)
        # 把本轮回复写入 history，供下一轮上下文
        if reply:
            shared.setdefault("history", []).append({"role": "assistant", "content": reply})
        _record_eval(shared, llm, session_id, reply)
        _persist_shared(store, sess, shared, "completed", reply)
        if on_event:
            on_event("done", {"reply": reply, "status": "completed"})
        return {"status": "completed", "reply": reply, "audit": sess.audit[-10:]}
    except PendingConfirmationError as e:
        _emit_audit(shared, on_event)
        sess.pending = e.pending
        _persist_shared(store, sess, shared, "awaiting_confirmation")
        if on_event:
            on_event("pending", {"pending": e.pending.__dict__, "session_id": session_id,
                                 "status": "awaiting_confirmation"})
            on_event("done", {"reply": "", "status": "awaiting_confirmation"})
        return {"status": "awaiting_confirmation", "pending": e.pending.__dict__,
                "session_id": session_id, "audit": sess.audit[-10:]}
    except Exception as e:
        _record_eval(shared, llm, session_id, reply="")
        _persist_shared(store, sess, shared, "failed", f"出错: {e}")
        if on_event:
            on_event("error", {"message": str(e)})
        return {"status": "failed", "reply": f"出错: {e}", "audit": sess.audit[-10:]}


def decide(session_id: str, decision: str, store: SessionStore | None = None, llm=None,
           on_event: EventHandler | None = None) -> dict:
    """用户对 pending 做决定，恢复执行（支持流式推送）。"""
    store = store or SessionStore()
    llm = llm or get_llm()
    sess = store.get(session_id)
    if not sess:
        return {"status": "error", "reply": "会话不存在"}
    if sess.status != "awaiting_confirmation":
        return {"status": "error", "reply": f"会话状态非待确认: {sess.status}"}

    shared = _load_shared_from_session(sess)
    shared["human_decisions"] = [decision]
    shared["interactive"] = False

    from app.agent import build_agent_flow
    flow, _ = build_agent_flow(llm)
    try:
        flow.run(shared)
        _emit_audit(shared, on_event)
        reply = _stream_reply(shared, llm, on_event)
        sess.pending = None
        _record_eval(shared, llm, session_id, reply)
        _persist_shared(store, sess, shared, "completed", reply)
        if on_event:
            on_event("done", {"reply": reply, "status": "completed"})
        return {"status": "completed", "reply": reply, "audit": sess.audit[-10:]}
    except PendingConfirmationError as e:
        _emit_audit(shared, on_event)
        sess.pending = e.pending
        _persist_shared(store, sess, shared, "awaiting_confirmation")
        if on_event:
            on_event("pending", {"pending": e.pending.__dict__, "session_id": session_id,
                                 "status": "awaiting_confirmation"})
            on_event("done", {"reply": "", "status": "awaiting_confirmation"})
        return {"status": "awaiting_confirmation", "pending": e.pending.__dict__,
                "session_id": session_id, "audit": sess.audit[-10:]}
    except Exception as e:
        _persist_shared(store, sess, shared, "failed", f"出错: {e}")
        if on_event:
            on_event("error", {"message": str(e)})
        return {"status": "failed", "reply": f"出错: {e}"}


def get_pending(session_id: str, store: SessionStore | None = None) -> dict | None:
    """查某会话的待确认项。"""
    store = store or SessionStore()
    sess = store.get(session_id)
    if not sess or sess.status != "awaiting_confirmation":
        return None
    return {
        "session_id": session_id,
        "status": sess.status,
        "pending": sess.pending.__dict__ if sess.pending else None,
        "role": sess.role,
        "user_input": sess.user_input,
    }
