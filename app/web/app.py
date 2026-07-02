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
    # 启动时构建产品语义索引（供 query_order embedding 兜底；模型首次加载 2-5s）
    from app.rag.product_index import build_product_index
    build_product_index()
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


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/chat")
def chat(req: ChatRequest):
    """流式对话。SSE 推送 step/token/pending/done 事件。

    遇高风险操作：推 pending 事件后结束流（前端弹卡片）；
    用户 decide 后走 /pending/{id}/decide/stream 流式恢复。
    """
    import uuid as _uuid
    from app.session import run_session
    session_id = req.session_id or f"s{_uuid.uuid4().hex[:10]}"

    def event_stream():
        # 每个事件通过队列同步推送（PocketFlow 同步执行，回调直接 yield）
        queue: list[str] = []

        def on_event(ev: str, data: dict) -> None:
            queue.append(_sse(ev, {**data, "session_id": session_id}))

        import threading
        # 在线程中跑（同步 flow 不阻塞生成器），主线程 yield
        result_holder: dict = {}
        def _run():
            result_holder["result"] = run_session(session_id, req.message, req.role, on_event=on_event)
        t = threading.Thread(target=_run)
        t.start()
        # 主线程轮询推送
        import time as _t
        while t.is_alive():
            while queue:
                yield queue.pop(0)
            _t.sleep(0.02)
        t.join()
        while queue:
            yield queue.pop(0)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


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
    """对待确认项做决定（非流式，兼容）。"""
    from app.session import decide
    if req.decision not in ("approved", "rejected"):
        return JSONResponse({"status": "error", "reply": "decision 需为 approved/rejected"}, 400)
    result = decide(session_id, req.decision)
    return {"session_id": session_id, **result}


@app.post("/pending/{session_id}/decide/stream")
def pending_decide_stream(session_id: str, req: DecideRequest):
    """流式恢复：decide 后 SSE 推送 step/token/done。"""
    from app.session import decide

    def event_stream():
        queue: list[str] = []

        def on_event(ev: str, data: dict) -> None:
            queue.append(_sse(ev, {**data, "session_id": session_id}))

        import threading, time as _t
        result_holder: dict = {}
        def _run():
            result_holder["result"] = decide(session_id, req.decision, on_event=on_event)
        t = threading.Thread(target=_run)
        t.start()
        while t.is_alive():
            while queue:
                yield queue.pop(0)
            _t.sleep(0.02)
        t.join()
        while queue:
            yield queue.pop(0)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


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
