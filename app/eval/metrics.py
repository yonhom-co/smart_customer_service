"""在线运营指标采集（对齐 JD 第6条）。

指标：
- usage       使用率（会话数 / 请求数）
- resolution  问题解决率（无需人工介入即完成）
- human_intervention 人工介入率（触发 HITL / Guardrail 转人工）
- satisfaction 满意度（用户反馈 1-5，可选）

从 Agent Loop 的 audit 事件采集，落盘 JSON。看板汇总。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.config import ROOT

METRICS_PATH = ROOT / "data" / "local" / "metrics.json"


@dataclass
class SessionMetrics:
    """单次会话指标。"""
    session_id: str
    user_input: str
    skill: str = ""
    domain: str = ""
    tools_used: list = field(default_factory=list)
    hitl_triggered: bool = False
    guardrail_blocked: bool = False
    completed: bool = False        # 是否正常完成（非拦截/非错误）
    reply: str = ""
    timestamp: str = ""

    def to_dict(self) -> dict:
        return self.__dict__


class MetricsStore:
    """指标存储：追加会话指标，汇总在线指标。"""

    def __init__(self, path: Path = METRICS_PATH):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8")).get("sessions", [])

    def record(self, m: SessionMetrics) -> None:
        sessions = self.load()
        sessions.append(m.to_dict())
        self.path.write_text(
            json.dumps({"sessions": sessions}, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def summary(self) -> dict:
        """汇总在线运营指标。"""
        sessions = self.load()
        n = len(sessions)
        if n == 0:
            return {"total": 0, "usage": 0, "resolution_rate": 0,
                    "human_intervention_rate": 0, "satisfaction": None}
        hitl = sum(1 for s in sessions if s.get("hitl_triggered"))
        blocked = sum(1 for s in sessions if s.get("guardrail_blocked"))
        completed = sum(1 for s in sessions if s.get("completed"))
        return {
            "total_sessions": n,
            "resolution_rate": round(completed / n, 3),            # 问题解决率
            "human_intervention_rate": round((hitl + blocked) / n, 3),  # 人工介入率
            "hitl_count": hitl,
            "guardrail_blocked_count": blocked,
            "skill_usage": _count(sessions, "skill"),
            "domain_usage": _count(sessions, "domain"),
        }


def _count(sessions: list[dict], key: str) -> dict:
    from collections import Counter
    return dict(Counter(s.get(key, "") for s in sessions if s.get(key)))


def collect_from_audit(shared: dict, session_id: str | None = None) -> SessionMetrics:
    """从 Agent Loop 的 shared/audit 采集会话指标。"""
    audit = shared.get("audit", [])
    skills = [a.get("skill") for a in audit if a.get("event") == "skill_selected"]
    domains = [a.get("domain") for a in audit if a.get("event") == "skill_selected"]
    tools = [a.get("tool") for a in audit if a.get("event") == "tool_executed"]
    hitl = any(a.get("event") == "human_confirm" for a in audit)
    blocked = any(a.get("event") == "guardrail" and a.get("decision") == "human" for a in audit)
    completed = bool(shared.get("reply")) and not blocked

    return SessionMetrics(
        session_id=session_id or f"s{int(time.time())}",
        user_input=shared.get("user_input", "")[:100],
        skill=skills[-1] if skills else "",
        domain=domains[-1] if domains else "",
        tools_used=tools,
        hitl_triggered=hitl,
        guardrail_blocked=blocked,
        completed=completed,
        reply=shared.get("reply", "")[:200],
        timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
