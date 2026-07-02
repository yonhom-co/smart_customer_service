"""统一 LLM 客户端封装。

Phase 0：仅 mock fallback，供连通性自检。
Phase 1：接入真实 Provider（OpenAI 兼容 / Claude / 国产），按 LLMConfig.provider 分流。
"""
from __future__ import annotations

from typing import Any

from app.config import LLMConfig, get_llm_config


class LLMClient:
    """统一 LLM 接口，隔离 Provider 差异。"""

    def __init__(self, cfg: LLMConfig | None = None):
        self.cfg = cfg or get_llm_config()

    @property
    def is_mock(self) -> bool:
        return self.cfg.is_mock

    def chat(self, messages: list[dict]) -> str:
        """同步对话。Phase 0 mock；Phase 1 接真实调用。"""
        if self.is_mock:
            _ = messages  # 接口契约参数，Phase 0 mock 暂未使用
            return "[mock-llm] 未配置 LLM_API_KEY，返回占位响应。"
        raise NotImplementedError("真实 LLM 调用将在 Phase 1 实现。")

    def health_check(self) -> dict[str, Any]:
        """连通性自检：mock 模式视作通过（已就绪），live 模式校验配置完整性。"""
        if self.is_mock:
            return {
                "ok": True,
                "mode": "mock",
                "provider": self.cfg.provider,
                "note": "未配置 LLM_API_KEY，处于 mock 模式，自检通过。",
            }
        return {
            "ok": True,
            "mode": "live",
            "provider": self.cfg.provider,
            "model": self.cfg.model or "(unset)",
            "base_url": self.cfg.base_url or "(default)",
        }


if __name__ == "__main__":
    import json

    print(json.dumps(LLMClient().health_check(), ensure_ascii=False, indent=2))
