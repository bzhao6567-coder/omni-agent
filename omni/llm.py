# SPDX-License-Identifier: MIT

"""OpenAI 兼容协议客户端：只依赖标准库，只处理 chat/completions。

这一层刻意不掺业务逻辑：它不知道什么是 Agent，只负责把
``messages`` 送出去、把 SSE 里的增量原样吐回来。
"""

from __future__ import annotations

import datetime
import email.utils
import json
import random
import socket
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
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
    tool_calls: list[dict[str, Any]] | None = None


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


RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


def reasoning_text(delta: dict[str, Any]) -> str:
    """取增量里的思考内容。

    字段名各家不同：DeepSeek / llama.cpp 用 ``reasoning_content``，
    OpenRouter 系用 ``reasoning``。两个都认，前者优先。
    """
    return delta.get("reasoning_content") or delta.get("reasoning") or ""


def retry_delay(attempt: int, base: float, cap: float) -> float:
    """等量抖动：标称值的一半固定，另一半随机。

    纯 full jitter 会取到接近 0 的等待，等同于立刻重试。这里把下界抬到
    标称值的一半，既保留打散效果，也不会出现“瞬间重试”。
    """
    nominal = min(cap, base * (2**attempt))
    return nominal / 2 + random.uniform(0, nominal / 2)


def parse_retry_after(value: str | None) -> float | None:
    """解析 Retry-After：可能是秒数，也可能是 HTTP 日期。"""
    if not value:
        return None
    text = value.strip()
    if text.isdigit():
        return float(text)
    try:
        moment = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    delta = (moment - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    return max(0.0, delta)


class LLMClient:
    """一个极薄的 OpenAI 兼容客户端。"""

    def __init__(self, cfg: Config, notify: Callable[[str], None] | None = None) -> None:
        self.cfg = cfg
        self._model = cfg.model or None
        self._notify = notify or (lambda _msg: None)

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
        deadline = time.monotonic() + self.cfg.retry_budget

        attempt = 0
        while True:
            try:
                return urllib.request.urlopen(
                    request, timeout=self.cfg.timeout, context=context
                )
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                if exc.code not in RETRYABLE_STATUS or attempt >= self.cfg.retry_max:
                    raise APIError(exc.code, body) from exc
                hint = exc.headers.get("Retry-After") if exc.headers else None
                delay = self._delay_for(attempt, hint)
                if time.monotonic() + delay > deadline:
                    raise APIError(exc.code, body) from exc
                self._wait(attempt, f"HTTP {exc.code}", delay)
            except (urllib.error.URLError, socket.timeout, ConnectionError) as exc:
                if attempt >= self.cfg.retry_max:
                    raise ConnectionError(f"连接失败：{exc}") from exc
                delay = self._delay_for(attempt, None)
                if time.monotonic() + delay > deadline:
                    raise ConnectionError(f"连接失败：{exc}") from exc
                self._wait(attempt, "连接失败", delay)
            attempt += 1

    def _delay_for(self, attempt: int, retry_after: str | None) -> float:
        hinted = parse_retry_after(retry_after)
        if hinted is not None:
            return min(hinted, self.cfg.retry_cap)
        return retry_delay(attempt, self.cfg.retry_base, self.cfg.retry_cap)

    def _wait(self, attempt: int, reason: str, delay: float) -> None:
        self._notify(
            f"{reason}，{delay:.1f}s 后重试（{attempt + 1}/{self.cfg.retry_max}）"
        )
        time.sleep(delay)

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> Iterator[Chunk]:
        """发起一次流式对话，逐块产出增量。"""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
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
                calls = delta.get("tool_calls")
                chunk = Chunk(
                    content=delta.get("content") or "",
                    reasoning=reasoning_text(delta),
                    finish_reason=choice.get("finish_reason"),
                    tool_calls=calls if isinstance(calls, list) and calls else None,
                )
                if chunk.content or chunk.reasoning or chunk.finish_reason or chunk.tool_calls:
                    yield chunk
