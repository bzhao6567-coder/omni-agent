# SPDX-License-Identifier: MIT

"""OpenAI 兼容协议客户端：只依赖标准库，只处理 chat/completions。

这一层刻意不掺业务逻辑：它不知道什么是 Agent，只负责把
``messages`` 送出去、把 SSE 里的增量原样吐回来。
"""

from __future__ import annotations

import json
import socket
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from .config import Config


class APIError(RuntimeError):
    """服务端返回非 2xx。"""

    def __init__(self, status: int, body: str) -> None:
        self.status = status
        self.body = body
        super().__init__(f"HTTP {status} · {body[:300]}")


@dataclass
class Chunk:
    """SSE 的一个增量。"""

    content: str = ""
    reasoning: str = ""
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None


def _usage_from_timings(timings: dict[str, Any]) -> dict[str, Any]:
    prompt_n = timings.get("prompt_n")
    predicted_n = timings.get("predicted_n")
    if prompt_n is None or predicted_n is None:
        return {}
    return {
        "prompt_tokens": prompt_n,
        "completion_tokens": predicted_n,
        "total_tokens": prompt_n + predicted_n,
    }


class LLMClient:
    """一个极薄的 OpenAI 兼容客户端。"""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._model = cfg.model or None

    # -- 模型 ---------------------------------------------------------------

    @property
    def model(self) -> str:
        if not self._model:
            models = self.list_models()
            if not models:
                raise RuntimeError("服务端没有返回任何模型，请在配置里指定 model")
            self._model = models[0]
        return self._model

    def set_model(self, name: str) -> None:
        self._model = name
        self.cfg.model = name

    def list_models(self) -> list[str]:
        with self._open(self.cfg.models_url) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("data") or data.get("models") or []
        result: list[str] = []
        for item in items:
            if isinstance(item, dict):
                name = item.get("id") or item.get("name")
                if name:
                    result.append(str(name))
        return result

    # -- 请求 ---------------------------------------------------------------

    def _open(self, url: str, payload: dict[str, Any] | None = None):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.cfg.api_key:
            headers["Authorization"] = f"Bearer {self.cfg.api_key}"

        request = urllib.request.Request(
            url, data=data, headers=headers, method="POST" if data else "GET"
        )
        context = ssl._create_unverified_context() if self.cfg.insecure else None

        last_error: Exception | None = None
        for attempt in range(self.cfg.connect_retries + 1):
            try:
                return urllib.request.urlopen(
                    request, timeout=self.cfg.timeout, context=context
                )
            except urllib.error.HTTPError as exc:
                raise APIError(exc.code, exc.read().decode("utf-8", "replace")) from exc
            except (urllib.error.URLError, socket.timeout, ConnectionError) as exc:
                last_error = exc
                if attempt < self.cfg.connect_retries:
                    time.sleep(0.8 * (attempt + 1))
        raise ConnectionError(f"连接失败：{last_error}") from last_error

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[Chunk]:
        """发起一次流式对话，逐块产出增量。"""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        temp = self.cfg.temperature if temperature is None else temperature
        if temp is not None:
            payload["temperature"] = temp
        limit = self.cfg.max_tokens if max_tokens is None else max_tokens
        if limit:
            payload["max_tokens"] = limit

        with self._open(self.cfg.chat_url, payload) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if body == "[DONE]":
                    break
                try:
                    event = json.loads(body)
                except json.JSONDecodeError:
                    continue

                usage = event.get("usage") or _usage_from_timings(event.get("timings") or {})
                if usage:
                    yield Chunk(usage=usage)

                choices = event.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                delta = choice.get("delta") or {}
                chunk = Chunk(
                    content=delta.get("content") or "",
                    reasoning=delta.get("reasoning_content") or "",
                    finish_reason=choice.get("finish_reason"),
                )
                if chunk.content or chunk.reasoning or chunk.finish_reason:
                    yield chunk
