"""审计日志：skill 选择 / 工具调用 / 风险拦截全链路记录。

每条记录同时写入 shared['audit']（供程序断言）与日志（供人查看）。
Phase 7：加 session_id 串联全链路 trace；落盘到 audit log 文件供查询。
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from app.config import ROOT

_logger = logging.getLogger("nengliang.agent")
_file_logger = logging.getLogger("nengliang.audit_file")
_configured = False
AUDIT_LOG_PATH = ROOT / "data" / "local" / "audit.log"


def _ensure_logging() -> None:
    global _configured
    if _configured:
        return
    try:
        from app.config import load_config
        level = load_config().get("app", {}).get("log_level", "INFO")
    except Exception:
        level = "INFO"
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # 审计文件 handler（独立，全量落盘）
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(AUDIT_LOG_PATH, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
    _file_logger.addHandler(fh)
    _file_logger.setLevel(logging.INFO)
    _file_logger.propagate = False
    _configured = True


def audit(shared: dict, event: str, **fields) -> None:
    _ensure_logging()
    session_id = shared.get("session_id", "")
    entry = {"event": event, "ts": time.strftime("%H:%M:%S"), "session": session_id, **fields}
    shared.setdefault("audit", []).append(entry)
    _logger.info("%s | %s", event, " ".join(f"{k}={v}" for k, v in fields.items()))
    # 落盘（一行一条 JSON，便于 grep/jq 查询）
    _file_logger.info(json.dumps(entry, ensure_ascii=False))


def trace_session(session_id: str) -> list[dict]:
    """从审计日志查某 session 的全链路轨迹。"""
    if not AUDIT_LOG_PATH.exists():
        return []
    out = []
    for line in AUDIT_LOG_PATH.read_text(encoding="utf-8").splitlines():
        # 每行格式：时间 | {json}
        if "|" in line:
            line = line.split("|", 1)[1].strip()
        try:
            entry = json.loads(line)
            if entry.get("session") == session_id:
                out.append(entry)
        except json.JSONDecodeError:
            continue
    return out

