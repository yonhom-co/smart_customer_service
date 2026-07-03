"""统一 LLM 客户端：MockLLM（离线/测试）+ AnthropicLLM（真实，Anthropic API 格式）。

适配火山方舟(Ark)的 Anthropic 兼容网关（.env 的 ARK_* 字段）。

决策节点（SkillRouter / DecideAction）通过 chat_json 获取结构化决策 JSON。
- MockLLM：脚本化队列，按调用顺序返回预设决策；队列耗尽返回 done。
- AnthropicLLM：Anthropic /v1/messages 格式；正确处理 thinking block（glm-5.2 等带思考模型）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod

from app.config import get_llm_config


def extract_json(text: str) -> dict:
    """从 LLM 文本中稳健提取首个 JSON 对象。

    兼容 markdown 代码块；LLM 偶发返回单引号 JSON（非标准），用 ast 兜底。
    """
    import ast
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
    snippet = t[start : end + 1]
    try:
        return json.loads(snippet)
    except json.JSONDecodeError:
        pass
    # 兜底：LLM 偶发返回单引号 JSON，ast.literal_eval 兼容 Python 字面量
    try:
        evaluated = ast.literal_eval(snippet)
        if isinstance(evaluated, dict):
            return evaluated
    except (ValueError, SyntaxError):
        pass
    raise ValueError(f"非合法 JSON: {snippet[:200]}")


def _split_system(messages: list[dict]) -> tuple[str, list[dict]]:
    """Anthropic 把 system 提为顶层字段；其余 messages 必须严格 user/assistant 交替。"""
    sys_parts = [m["content"] for m in messages if m.get("role") == "system"]
    rest = [{"role": m["role"], "content": m["content"]}
            for m in messages if m.get("role") != "system"]
    return "\n\n".join(sys_parts), rest


class LLMClient(ABC):
    """LLM 客户端抽象基类。"""

    @abstractmethod
    def chat(self, messages: list[dict]) -> str: ...

    # 强制 JSON 输出提示（拼到 system 末尾，降低 LLM 返回 markdown/解释的概率）
    _JSON_SUFFIX = "\n严格只输出一个 JSON 对象，不要 markdown 代码块，不要解释。"

    def chat_json(self, messages: list[dict], max_retries: int = 2) -> dict:
        """调 LLM 取结构化 JSON 决策。

        解析失败（LLM 返回 markdown 表格/解释等非 JSON）时，把报错与上次输出
        回传给 LLM，要求按解析器期望的格式重出——比 PocketFlow 的盲重试（同输入）
        更有效：LLM 能据此修正格式而非重复同样的错误。最多 max_retries 次；仍失败
        则抛 ValueError，由调用方（DecideAction/SkillRouter）兜底降级为友好回复。
        """
        history = self._with_json_suffix(messages)
        last_err: ValueError | None = None
        for attempt in range(max_retries + 1):
            text = self.chat(history)
            try:
                return extract_json(text)
            except ValueError as e:
                last_err = e
                if attempt >= max_retries:
                    break
                # 把报错信息回传 LLM，促其按相同格式重出
                history = history + [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": (
                        f"上一条输出无法解析为 JSON：{e}\n"
                        f"你的输出（前 200 字）：{text[:200]}\n"
                        "请严格只输出一个 JSON 对象（不要 markdown 代码块、不要解释、"
                        "不要多余文字），格式须与系统提示完全一致。若已得到答案，"
                        '请用 {"action":"done","reply":"<你的答案>"} 包裹后输出。'
                    )},
                ]
        assert last_err is not None
        raise last_err

    @classmethod
    def _with_json_suffix(cls, messages: list[dict]) -> list[dict]:
        """给首条 system 消息追加 JSON 强制提示；无 system 则前置一条。"""
        out = [dict(m) for m in messages]
        for m in out:
            if m.get("role") == "system":
                m["content"] = m["content"].rstrip() + cls._JSON_SUFFIX
                return out
        out.insert(0, {"role": "system", "content": cls._JSON_SUFFIX.strip()})
        return out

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


class AnthropicLLM(LLMClient):
    """Anthropic /v1/messages 格式（适配 Ark 兼容网关）。

    正确处理 thinking block：glm-5.2 等模型会先输出 thinking，再输出 text，
    本客户端只返回 text block 内容拼接。
    """

    def __init__(self, cfg=None):
        self.cfg = cfg or get_llm_config()

    def _request(self, body: dict) -> dict:
        cfg = self.cfg
        url = cfg.base_url.rstrip("/") + "/v1/messages"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "x-api-key": cfg.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"LLM HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:400]}") from e

    @staticmethod
    def _extract_text(payload: dict) -> str:
        """从 Anthropic 响应中提取所有 text block 内容（跳过 thinking block）。"""
        out = []
        for block in payload.get("content", []):
            if block.get("type") == "text":
                out.append(block.get("text", ""))
        return "".join(out)

    def chat(self, messages: list[dict]) -> str:
        system, rest = _split_system(messages)
        body = {"model": self.cfg.model, "max_tokens": self.cfg.max_tokens,
                "temperature": self.cfg.temperature, "messages": rest,
                "thinking": {"type": "disabled"}}
        if system:
            body["system"] = system
        payload = self._request(body)
        return self._extract_text(payload)

    def stream(self, messages: list[dict]):
        """流式对话：yield text 增量（跳过 thinking block）。

        用 Anthropic stream API，逐 text_delta 产出。
        """
        import json as _json
        system, rest = _split_system(messages)
        body = {"model": self.cfg.model, "max_tokens": self.cfg.max_tokens,
                "temperature": self.cfg.temperature, "messages": rest,
                "thinking": {"type": "disabled"}, "stream": True}
        if system:
            body["system"] = system
        url = self.cfg.base_url.rstrip("/") + "/v1/messages"
        req = urllib.request.Request(
            url, data=_json.dumps(body).encode("utf-8"),
            headers={"x-api-key": self.cfg.api_key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            buf = ""
            for line in resp:
                if not line:
                    continue
                line = line.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = _json.loads(line[5:].strip())
                if data.get("type") == "content_block_delta":
                    delta = data.get("delta", {})
                    if delta.get("type") == "text_delta":
                        yield delta.get("text", "")

    @property
    def is_mock(self) -> bool:
        return False

    def health_check(self) -> dict:
        return {
            "ok": True, "mode": "live", "provider": self.cfg.provider,
            "format": "anthropic", "model": self.cfg.model or "(unset)",
            "base_url": self.cfg.base_url,
        }


def get_llm(script: list | None = None) -> LLMClient:
    """工厂：有 script 或无 key → MockLLM；否则 AnthropicLLM。"""
    cfg = get_llm_config()
    if script is not None or cfg.is_mock:
        return MockLLM(script)
    return AnthropicLLM(cfg)


if __name__ == "__main__":
    import json as _json
    print(_json.dumps(get_llm().health_check(), ensure_ascii=False, indent=2))
