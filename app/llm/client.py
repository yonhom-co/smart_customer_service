"""统一 LLM 客户端：MockLLM（离线/测试）+ OpenAICompatLLM（真实）。

决策节点（SkillRouter / DecideAction）通过 chat_json 获取结构化决策 JSON。
- MockLLM：脚本化队列，按调用顺序返回预设决策；队列耗尽返回 done，避免无限循环。
- OpenAICompatLLM：OpenAI 兼容 /chat/completions（OpenAI/DeepSeek/Moonshot/通义/本地）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod

from app.config import get_llm_config


def extract_json(text: str) -> dict:
    """从 LLM 文本中稳健提取首个 JSON 对象（兼容 markdown 代码块）。"""
    t = text.strip()
    if t.startswith("```"):
        parts = t.split("```")
        if len(parts) >= 2:
            t = parts[1]
            if t.startswith("json"):
                t = t[4:]
            t = t.strip()
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"未找到 JSON: {text[:200]}")
    return json.loads(t[start : end + 1])


class LLMClient(ABC):
    """LLM 客户端抽象基类。"""

    @abstractmethod
    def chat(self, messages: list[dict]) -> str: ...

    def chat_json(self, messages: list[dict]) -> dict:
        return extract_json(self.chat(messages))

    @property
    def is_mock(self) -> bool:
        return False

    @abstractmethod
    def health_check(self) -> dict: ...


class MockLLM(LLMClient):
    """脚本化 mock：按队列返回预设决策。

    script 元素可为 dict（直接返回）或 callable(messages) -> dict。
    队列耗尽时返回 {"action":"done"}，防止 Agent Loop 失控。
    """

    def __init__(self, script: list | None = None):
        self._script: list = list(script or [])
        self.calls: list[list[dict]] = []

    def push(self, *responses) -> "MockLLM":
        self._script.extend(responses)
        return self

    def chat(self, messages: list[dict]) -> str:
        self.calls.append(messages)
        if not self._script:
            return json.dumps({"action": "done", "reply": "(mock: 脚本耗尽)"}, ensure_ascii=False)
        resp = self._script.pop(0)
        if callable(resp):
            resp = resp(messages)
        if isinstance(resp, dict):
            return json.dumps(resp, ensure_ascii=False)
        return str(resp)

    @property
    def is_mock(self) -> bool:
        return True

    def health_check(self) -> dict:
        return {"ok": True, "mode": "mock", "note": "MockLLM 脚本化模式。", "script_len": len(self._script)}


class OpenAICompatLLM(LLMClient):
    """OpenAI 兼容 /chat/completions（适用于 OpenAI/DeepSeek/Moonshot/通义/本地）。"""

    def __init__(self, cfg=None):
        from app.config import get_llm_config as _g
        self.cfg = cfg or _g()

    def _request(self, body: dict) -> str:
        cfg = self.cfg
        url = (cfg.base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                payload = json.loads(r.read())
            return payload["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"LLM HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}") from e

    def chat(self, messages: list[dict]) -> str:
        return self._request({
            "model": self.cfg.model, "messages": messages,
            "temperature": self.cfg.temperature, "max_tokens": self.cfg.max_tokens,
        })

    def chat_json(self, messages: list[dict]) -> dict:
        msgs = list(messages)
        if msgs and msgs[0]["role"] == "system":
            msgs[0] = {**msgs[0], "content": msgs[0]["content"].rstrip() + "\n严格只输出 JSON，不要 markdown 代码块。"}
        return extract_json(self._request({
            "model": self.cfg.model, "messages": msgs,
            "temperature": self.cfg.temperature, "max_tokens": self.cfg.max_tokens,
            "response_format": {"type": "json_object"},
        }))

    @property
    def is_mock(self) -> bool:
        return False

    def health_check(self) -> dict:
        return {
            "ok": True, "mode": "live", "provider": self.cfg.provider,
            "model": self.cfg.model or "(unset)", "base_url": self.cfg.base_url or "(default)",
        }


def get_llm(script: list | None = None) -> LLMClient:
    """工厂：有 script 或 mock 配置 → MockLLM；否则真实 OpenAICompatLLM。"""
    cfg = get_llm_config()
    if script is not None or cfg.is_mock:
        return MockLLM(script)
    return OpenAICompatLLM(cfg)


if __name__ == "__main__":
    import json as _json
    print(_json.dumps(get_llm().health_check(), ensure_ascii=False, indent=2))
