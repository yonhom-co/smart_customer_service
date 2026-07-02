"""FastAPI + SSE 流式应用。

端点：
- POST /chat  : 流式对话，SSE 返回事件流（工具执行进度 + 最终回复逐字）
- GET  /health: 健康检查
- GET  /skills: 列出可用 skill

SSE 事件类型：
- event: step      data: {"type":"skill_selected"/"tool_executed"/..., ...}
- event: token     data: {"text":"..."}      最终回复逐字
- event: done      data: {"reply":"..."}     结束
"""
from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agent import build_agent_flow, new_shared
from app.audit import trace_session
from app.eval.metrics import MetricsStore, collect_from_audit
from app.llm.client import AnthropicLLM, MockLLM, get_llm
from app.security.permission import ROLE_PERMISSIONS
from app.sql.schema import init_db

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="能良电商 AI 中台", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def request_logger(request: Request, call_next):
    """请求日志中间件：记录每个请求的方法/路径/耗时/状态。"""
    start = time.time()
    response = await call_next(request)
    ms = round((time.time() - start) * 1000)
    print(f"[{request.method}] {request.url.path} -> {response.status_code} ({ms}ms)")
    return response


@app.get("/")
def index():
    """前端首页。"""
    return FileResponse(STATIC_DIR / "index.html")


@app.middleware("http")
async def request_logger(request: Request, call_next):
    """请求日志中间件：记录每个请求的方法/路径/耗时/状态。"""
    start = time.time()
    response = await call_next(request)
    ms = round((time.time() - start) * 1000)
    print(f"[{request.method}] {request.url.path} -> {response.status_code} ({ms}ms)")
    return response


class ChatRequest(BaseModel):
    message: str
    role: str = "operator"
    session_id: str | None = None


class DecideRequest(BaseModel):
    decision: str   # approved / rejected


@app.get("/health")
def health():
    """健康检查：LLM 状态 + 知识库规模 + DB 状态。"""
    import sqlite3
    from app.rag.ingest import load_store
    from app.sql.schema import DB_PATH
    db_ok = False
    try:
        conn = sqlite3.connect(DB_PATH)
        db_ok = conn.execute("SELECT COUNT(*) FROM product").fetchone()[0] > 0
        conn.close()
    except Exception:
        pass
    return {
        "ok": True,
        "llm": get_llm().health_check(),
        "knowledge_chunks": len(load_store()),
        "db_ready": db_ok,
    }


@app.get("/skills")
def list_skills():
    from app.skills import load_skill_index
    return [{"name": s.name, "domain": s.domain, "description": s.description} for s in load_skill_index()]


@app.get("/trace/{session_id}")
def trace(session_id: str):
    """查某会话的全链路审计轨迹（可观测性）。"""
    events = trace_session(session_id)
    return {"session_id": session_id, "events": events, "count": len(events)}


@app.get("/roles")
def roles():
    """角色权限矩阵（供前端/管理用）。"""
    return {r: sorted(tools) for r, tools in ROLE_PERMISSIONS.items()}


@app.get("/metrics")
def metrics():
    """在线运营指标汇总（看板）。"""
    return MetricsStore().summary()


@app.post("/chat")
def chat(req: ChatRequest):
    """异步对话。返回结构化结果（含 pending 状态）。

    与旧版 SSE 的区别：遇到高风险操作暂停返回 awaiting_confirmation，
    前端拿到 pending 后调 /decide 决定，再恢复执行。
    """
    import uuid as _uuid
    from app.session import run_session
    session_id = req.session_id or f"s{_uuid.uuid4().hex[:10]}"
    result = run_session(session_id, req.message, req.role)
    return {"session_id": session_id, **result}


@app.get("/pending/{session_id}")
def pending(session_id: str):
    """查某会话的待确认项。"""
    from app.session import get_pending
    p = get_pending(session_id)
    if not p:
        return {"status": "no_pending"}
    return p


@app.post("/pending/{session_id}/decide")
def pending_decide(session_id: str, req: DecideRequest):
    """对待确认项做决定，恢复执行。"""
    from app.session import decide
    if req.decision not in ("approved", "rejected"):
        return JSONResponse({"status": "error", "reply": "decision 需为 approved/rejected"}, 400)
    result = decide(session_id, req.decision)
    return {"session_id": session_id, **result}


@app.get("/sessions")
def sessions(role: str | None = None):
    """列会话（客服工作台用）。可按 role 过滤待确认。"""
    from app.session import SessionStore
    store = SessionStore()
    return [s.__dict__ | {"pending": s.pending.__dict__ if s.pending else None}
            for s in store.list_pending(role)]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
