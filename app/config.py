"""配置加载：合并 config.yaml 与 .env（环境变量优先级更高）。

不引入 pydantic，保持 Phase 0 轻量；仅依赖 PyYAML。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key: str
    temperature: float
    max_tokens: int

    @property
    def is_mock(self) -> bool:
        """无 key 或显式 mock → mock 模式，便于离线自检。"""
        return self.provider == "mock" or not self.api_key


def _load_dotenv() -> None:
    """简易 .env 解析（避免引入 python-dotenv 依赖）。"""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _expand(value: Any) -> Any:
    """展开 ${VAR} 与 ${VAR:-default} 语法。"""
    if isinstance(value, str):
        def repl(m: re.Match) -> str:
            var, default = m.group(1), m.group(2)
            return os.environ.get(var, default if default is not None else "")
        return re.sub(r"\$\{([A-Z_]+)(?::-([^}]*))?\}", repl, value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def load_config() -> dict:
    """加载 config.yaml 并展开环境变量引用。"""
    _load_dotenv()
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return _expand(cfg)


def get_llm_config() -> LLMConfig:
    cfg = load_config()["llm"]
    return LLMConfig(
        provider=cfg["provider"],
        model=cfg.get("model", ""),
        base_url=cfg.get("base_url", ""),
        api_key=os.environ.get("LLM_API_KEY", ""),
        temperature=cfg.get("temperature", 0.0),
        max_tokens=cfg.get("max_tokens", 2048),
    )
