"""会话持久化：跨请求保留对话状态。

存储：
- session_id, role, user_input, history（JSON）, skills（已加载）
- pending：待确认项（tool/args），有则表示 flow 暂停中
- status: running / awaiting_confirmation / completed / failed
- created_at / updated_at

恢复执行时：从 DB 读会话 → 用预填决策重跑 flow（只读工具幂等，可重放）
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.sql.schema import DB_PATH


@dataclass
class PendingConfirmation:
    """待确认项：高风险操作暂停时的快照。"""
    tool: str
    args: dict
    risk_level: str
    skill: str = ""
    domain: str = ""


@dataclass
class Session:
    session_id: str
    role: str = "operator"
    user_input: str = ""
    history: list = field(default_factory=list)
    loaded_skills: list = field(default_factory=list)
    skill_bodies: dict = field(default_factory=dict)
    pending: PendingConfirmation | None = None
    status: str = "running"   # running / awaiting_confirmation / completed / failed
    reply: str = ""
    audit: list = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def to_db_row(self) -> tuple:
        return (
            self.session_id, self.role, self.user_input,
            json.dumps(self.history, ensure_ascii=False),
            json.dumps(self.loaded_skills, ensure_ascii=False),
            json.dumps(self.skill_bodies, ensure_ascii=False),
            json.dumps(self.pending.__dict__ if self.pending else None, ensure_ascii=False),
            self.status, self.reply,
            json.dumps(self.audit, ensure_ascii=False),
            self.created_at, self.updated_at,
        )


SCHEMA = """
CREATE TABLE IF NOT EXISTS session (
    session_id TEXT PRIMARY KEY,
    role TEXT,
    user_input TEXT,
    history TEXT,          -- JSON
    loaded_skills TEXT,    -- JSON
    skill_bodies TEXT,     -- JSON
    pending TEXT,          -- JSON (PendingConfirmation 或 null)
    status TEXT,
    reply TEXT,
    audit TEXT,            -- JSON
    created_at TEXT,
    updated_at TEXT
);
"""


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    return conn


def _row_to_session(row) -> Session:
    s = Session(
        session_id=row[0], role=row[1], user_input=row[2],
        history=json.loads(row[3]) if row[3] else [],
        loaded_skills=json.loads(row[4]) if row[4] else [],
        skill_bodies=json.loads(row[5]) if row[5] else {},
        pending=PendingConfirmation(**json.loads(row[6])) if row[6] and row[6] != "null" else None,
        status=row[7], reply=row[8] or "",
        audit=json.loads(row[9]) if row[9] else [],
        created_at=row[10] or "", updated_at=row[11] or "",
    )
    return s


class SessionStore:
    """会话存储：CRUD + 状态更新。"""

    def create(self, session_id: str, role: str, user_input: str) -> Session:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        s = Session(session_id=session_id, role=role, user_input=user_input,
                    history=[{"role": "user", "content": user_input}],
                    created_at=now, updated_at=now)
        conn = _conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO session VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                s.to_db_row(),
            )
            conn.commit()
        finally:
            conn.close()
        return s

    def get(self, session_id: str) -> Session | None:
        conn = _conn()
        try:
            row = conn.execute(
                "SELECT * FROM session WHERE session_id=?", (session_id,)
            ).fetchone()
            return _row_to_session(row) if row else None
        finally:
            conn.close()

    def update(self, s: Session) -> None:
        s.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        conn = _conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO session VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                s.to_db_row(),
            )
            conn.commit()
        finally:
            conn.close()

    def list_recent(self, limit: int = 20) -> list[Session]:
        conn = _conn()
        try:
            rows = conn.execute(
                "SELECT * FROM session ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [_row_to_session(r) for r in rows]
        finally:
            conn.close()

    def list_pending(self, role: str | None = None) -> list[Session]:
        """列待确认会话（供客服工作台审批）。"""
        conn = _conn()
        try:
            if role:
                rows = conn.execute(
                    "SELECT * FROM session WHERE status='awaiting_confirmation' AND role=? ORDER BY updated_at DESC",
                    (role,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM session WHERE status='awaiting_confirmation' ORDER BY updated_at DESC"
                ).fetchall()
            return [_row_to_session(r) for r in rows]
        finally:
            conn.close()
