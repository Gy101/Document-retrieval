from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Raised when the configured chat-completions provider cannot answer."""


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response.

    Free providers sometimes wrap JSON in markdown fences or add a short
    explanation before/after it. We deliberately keep this parser small: the
    planner output is validated again against the tool registry.
    """

    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.IGNORECASE)
        value = re.sub(r"\s*```$", "", value)
    start = value.find("{")
    end = value.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("模型没有返回 JSON 对象")
    try:
        parsed = json.loads(value[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"模型返回的 JSON 无法解析: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("模型返回的 JSON 根节点必须是对象")
    return parsed


class LLMClient:
    """Minimal OpenAI-compatible chat-completions client.

    Supported out of the box:
    - Pollinations (free/no-key demo): https://text.pollinations.ai/openai
    - DeepSeek: https://api.deepseek.com
    - Volcengine Ark / Doubao: https://ark.cn-beijing.volces.com/api/v3
    - Ollama: http://127.0.0.1:11434/v1
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self._pace_lock = asyncio.Lock()
        self._last_call_at = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.settings.llm_enabled and self.settings.llm_model)

    @property
    def model(self) -> str:
        return self.settings.llm_model

    @property
    def provider(self) -> str:
        return self.settings.llm_provider

    def _endpoint(self) -> str:
        base = (self.settings.llm_base_url or "").rstrip("/")
        if not base:
            raise LLMError("DOC_AGENT_LLM_BASE_URL 为空")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        if not self.enabled:
            raise LLMError("LLM 未启用")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Title": "doc-format-agent",
        }
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"

        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": self.settings.llm_temperature if temperature is None else temperature,
            "max_tokens": self.settings.llm_max_tokens if max_tokens is None else max_tokens,
            "stream": False,
        }
        timeout = httpx.Timeout(self.settings.llm_timeout_seconds, connect=15.0)
        last_error: Exception | None = None

        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                await self._pace()
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                    response = await client.post(self._endpoint(), headers=headers, json=payload)
                if response.status_code == 402 and attempt < self.settings.llm_max_retries:
                    # Pollinations anonymous tier: one reply per 45 seconds.
                    retry_after = self._retry_after_seconds(response.text)
                    await asyncio.sleep(min(50.0, retry_after))
                    continue
                if response.status_code in (429, 500, 502, 503, 504):
                    last_error = LLMError(f"LLM HTTP {response.status_code}: {response.text[:300]}")
                    if attempt < self.settings.llm_max_retries:
                        await asyncio.sleep(1.2 * (attempt + 1))
                        continue
                    raise last_error
                if response.status_code >= 400:
                    raise LLMError(f"LLM HTTP {response.status_code}: {response.text[:500]}")
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError("LLM 响应缺少 choices")
                message = choices[0].get("message") or {}
                content = message.get("content")
                if not isinstance(content, str) or not content.strip():
                    raise LLMError("LLM 返回了空内容")
                usage = data.get("usage") or {}
                prompt_tokens = int(usage.get("prompt_tokens") or 0)
                completion_tokens = int(usage.get("completion_tokens") or 0)
                total = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
                if total <= 0:
                    total = max(1, (sum(len(m.get("content", "")) for m in messages) + len(content)) // 4)
                return LLMResponse(
                    content=content.strip(),
                    model=str(data.get("model") or self.settings.llm_model),
                    provider=self.settings.llm_provider,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total,
                )
            except LLMError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt < self.settings.llm_max_retries:
                    await asyncio.sleep(1.2 * (attempt + 1))
                    continue
                raise LLMError(f"LLM 调用失败: {exc}") from exc

        raise LLMError(f"LLM 调用失败: {last_error}")

    async def _pace(self) -> None:
        interval = max(0.0, float(self.settings.llm_min_interval_seconds or 0))
        if interval <= 0:
            return
        async with self._pace_lock:
            wait = self._last_call_at + interval - asyncio.get_running_loop().time()
            if wait > 0:
                log.info("LLM rate-limit pacing: sleep %.1fs", wait)
                await asyncio.sleep(wait)
            self._last_call_at = asyncio.get_running_loop().time()

    @staticmethod
    def _retry_after_seconds(text: str) -> float:
        match = re.search(r"retry after\s+(\d+)\s*s", text or "", flags=re.IGNORECASE)
        if match:
            return float(match.group(1)) + 2.0
        return 45.0

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> tuple[dict[str, Any], LLMResponse]:
        response = await self.chat(messages, temperature=temperature, max_tokens=max_tokens)
        return extract_json_object(response.content), response
