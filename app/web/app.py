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
    human_decisions: list[str] | None = None  # 写操作确认（API 模式注入）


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
    """流式对话。SSE 返回步骤事件 + 最终回复 token。"""
    llm = get_llm()
    flow, _ = build_agent_flow(llm)

    def event_stream():
        shared = new_shared(req.message, human_decisions=req.human_decisions,
                            role=req.role, session_id=req.session_id)
        try:
            flow.run(shared)
        except Exception as e:
            yield _sse("error", {"message": str(e)})
            return
        # 采集在线指标
        m = collect_from_audit(shared, session_id=shared.get("session_id"))
        MetricsStore().record(m)
        # 推送执行步骤
        for a in shared.get("audit", []):
            ev = a.get("event")
            if ev in ("skill_selected", "tool_executed", "risk_gate", "human_confirm"):
                yield _sse("step", a)
        # 最终回复：若 live 模式，重新流式生成最终回复（基于上下文）
        reply = shared.get("reply", "")
        if isinstance(llm, AnthropicLLM) and reply:
            # 用历史上下文流式重放最终回复（演示流式效果）
            history = shared.get("history", [])
            msgs = [{"role": "system",
                     "content": "你是能良电商AI助手。基于对话历史与工具执行结果，流式输出最终回复。"},
                    *history,
                    {"role": "user", "content": "请给出最终回复。"}]
            collected = ""
            try:
                for tok in llm.stream(msgs):
                    collected += tok
                    yield _sse("token", {"text": tok})
            except Exception:
                # 流式失败则用已生成的 reply
                for tok in [reply[i:i+8] for i in range(0, len(reply), 8)]:
                    yield _sse("token", {"text": tok})
        else:
            # mock 模式或无 reply：分块推送
            for i in range(0, len(reply), 8):
                yield _sse("token", {"text": reply[i:i+8]})
        yield _sse("done", {"reply": reply})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
