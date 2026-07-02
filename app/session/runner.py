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

from app.llm.client import MockLLM, get_llm
from app.session.pending import PendingConfirmationError
from app.session.store import SessionStore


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


def run_session(session_id: str, message: str, role: str = "operator",
                llm=None, store: SessionStore | None = None) -> dict:
    """跑会话。返回 {status, reply, pending?, audit}。"""
    from app.agent import build_agent_flow   # 延迟导入避免循环
    store = store or SessionStore()
    llm = llm or get_llm()

    # 创建会话
    sess = store.create(session_id, role, message)
    shared = _load_shared_from_session(sess)
    shared["interactive"] = False

    flow, _ = build_agent_flow(llm)
    try:
        flow.run(shared)
        _persist_shared(store, sess, shared, "completed", shared.get("reply", ""))
        return {"status": "completed", "reply": sess.reply, "audit": sess.audit[-10:]}
    except PendingConfirmationError as e:
        # 暂停：存 pending
        sess.pending = e.pending
        _persist_shared(store, sess, shared, "awaiting_confirmation")
        return {
            "status": "awaiting_confirmation",
            "pending": e.pending.__dict__,
            "session_id": session_id,
            "audit": sess.audit[-10:],
        }
    except Exception as e:
        _persist_shared(store, sess, shared, "failed", f"出错: {e}")
        return {"status": "failed", "reply": f"出错: {e}", "audit": sess.audit[-10:]}


def decide(session_id: str, decision: str, store: SessionStore | None = None, llm=None) -> dict:
    """用户对 pending 做决定（approved/rejected），恢复执行。

    重跑 flow，注入决策。写操作在 AskHuman 通过后才执行，避免重复。
    """
    store = store or SessionStore()
    llm = llm or get_llm()
    sess = store.get(session_id)
    if not sess:
        return {"status": "error", "reply": "会话不存在"}
    if sess.status != "awaiting_confirmation":
        return {"status": "error", "reply": f"会话状态非待确认: {sess.status}"}

    shared = _load_shared_from_session(sess)
    shared["human_decisions"] = [decision]   # 注入决策
    shared["interactive"] = False

    from app.agent import build_agent_flow   # 延迟导入
    flow, _ = build_agent_flow(llm)
    try:
        flow.run(shared)
        sess.pending = None
        _persist_shared(store, sess, shared, "completed", shared.get("reply", ""))
        return {"status": "completed", "reply": sess.reply, "audit": sess.audit[-10:]}
    except PendingConfirmationError as e:
        # 又遇到下一个待确认（多步写操作）
        sess.pending = e.pending
        _persist_shared(store, sess, shared, "awaiting_confirmation")
        return {"status": "awaiting_confirmation", "pending": e.pending.__dict__,
                "session_id": session_id, "audit": sess.audit[-10:]}
    except Exception as e:
        _persist_shared(store, sess, shared, "failed", f"出错: {e}")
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
