"""审计日志：skill 选择 / 工具调用 / 风险拦截全链路记录。

每条记录同时写入 shared['audit']（供程序断言）与日志（供人查看）。
"""
from __future__ import annotations

import logging

_logger = logging.getLogger("nengliang.agent")
_configured = False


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
    _configured = True


def audit(shared: dict, event: str, **fields) -> None:
    _ensure_logging()
    shared.setdefault("audit", []).append({"event": event, **fields})
    _logger.info("%s | %s", event, " ".join(f"{k}={v}" for k, v in fields.items()))
