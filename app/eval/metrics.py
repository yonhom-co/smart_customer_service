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


def _extract_nums(text: str) -> set[float]:
    """提取文本中的数值（去千分位逗号，按 float 比较），用于核验引用真实性。"""
    import re
    return {float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def compute_metric_score(shared: dict) -> dict:
    """计算度量分（纯规则，无 LLM 成本）。

    ① tool_accuracy   工具准确率：是否命中已加载 skill 声明的工具（必要工具命中率）
    ② artifact_usable 产物可用率：reply 非空且非兜底/错误（如报告是否生成）
    ③ citation_authentic 引用真实性：reply 含的数字能在工具结果中找到（结论含真实数字）
    ④ no_abuse        无滥用：同一工具连续调用 ≤5 次
    ⑤ est_tokens      token 成本估算（仅观测，不计入综合分）
    综合分 = ①+②+③+④，范围 0-4。
    """
    import re
    audit = shared.get("audit", [])
    tools_executed = [a.get("tool") for a in audit if a.get("event") == "tool_executed"]
    reply = shared.get("reply", "")
    tool_result = str(shared.get("tool_result", ""))

    # ① 工具准确率：调用的工具是否命中已加载 skill 声明的工具
    idx = shared.get("skill_index")
    if not idx:
        from app.skills import load_skill_index
        idx = load_skill_index()
    declared = set()
    for name in shared.get("loaded_skills", []):
        for s in idx:
            if s.name == name:
                declared.update(s.tools)
    if not declared:
        tool_accuracy = 1          # 无 skill 声明工具（如开场白），不评
    else:
        tool_accuracy = 1 if (set(tools_executed) & declared) else 0

    # ② 产物可用率：reply 非空且非兜底/错误
    BAD = ("出错", "查不到订单", "抱歉，暂时无法", "抱歉，处理该请求",
           "(无回复)", "(mock", "脚本耗尽", "未找到该订单")
    artifact_usable = 1 if (reply and not any(m in reply for m in BAD)) else 0

    # ③ 引用真实性：reply 数字能在工具结果中找到（结论含真实数字）
    reply_nums = _extract_nums(reply)
    result_nums = _extract_nums(tool_result)
    if not reply_nums or not result_nums:
        citation_authentic = 1     # 无数字/无可比对结果，不判编造
    else:
        citation_authentic = 1 if (reply_nums & result_nums) else 0

    # ④ 无滥用：同一工具连续调用 ≤5
    max_run = cur = 0
    prev = None
    for t in tools_executed:
        cur = cur + 1 if t == prev else 1
        prev = t
        if cur > max_run:
            max_run = cur
    no_abuse = 1 if max_run <= 5 else 0

    # ⑤ token 成本估算（仅观测）：history + reply 字符数 / 3
    chars = sum(len(m.get("content", "")) for m in shared.get("history", [])) + len(reply)
    est_tokens = chars // 3

    metric_score = tool_accuracy + artifact_usable + citation_authentic + no_abuse
    return {
        "tool_accuracy": tool_accuracy,
        "artifact_usable": artifact_usable,
        "citation_authentic": citation_authentic,
        "no_abuse": no_abuse,
        "max_tool_run": max_run,
        "metric_score": metric_score,        # 综合分 0-4
        "est_tokens": est_tokens,           # 仅观测，不计入综合分
    }
