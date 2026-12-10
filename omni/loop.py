# SPDX-License-Identifier: MIT

"""Agent 循环：模型 → 工具 → 模型，直到给出答案或用完步数。

内核只有这一层循环，不认工具具体是什么。加工具改注册表，不加这里。
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Protocol

from .config import Config
from .executor import Executor
from .llm import LLMClient
from .registry import Registry
from .trace import Trace


class Sink(Protocol):
    """终端或 TUI 只要有这四个方法，就能接住循环的输出。"""

    def reasoning(self, text: str) -> None: ...
    def content(self, text: str) -> None: ...
    def end(self) -> None: ...
    def note(self, text: str) -> None: ...


def _merge_calls(pending: dict[int, dict[str, str]], deltas: list[dict[str, Any]]) -> None:
    """把流式返回的 tool_calls 增量按 index 拼起来。"""
    for item in deltas:
        index = int(item.get("index") or 0)
        slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
        if item.get("id"):
            slot["id"] = str(item["id"])
        function = item.get("function") or {}
        if function.get("name"):
            slot["name"] = str(function["name"])
        if function.get("arguments"):
            slot["arguments"] += str(function["arguments"])


def _parse_arguments(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if not text:
        return {}
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("参数必须是 JSON 对象")
    return value


def run_turn(
    *,
    client: LLMClient,
    cfg: Config,
    history: list[dict[str, Any]],
    printer: Sink,
    trace: Trace,
    executor: Executor,
    registry: Registry,
    stats: dict[str, Any] | None = None,
    cancel: threading.Event | None = None,
) -> str:
    """跑完一轮（可能包含多次工具调用），把增量直接打到终端。"""
    schemas = registry.schemas() if cfg.use_tools else []
    content = ""

    for step in range(1, cfg.max_steps + 1):
        parts: list[str] = []
        thoughts: list[str] = []
        usage: dict[str, Any] = {}
        pending: dict[int, dict[str, str]] = {}
        started = time.perf_counter()

        for chunk in client.chat_stream(history, tools=schemas):
            if cancel is not None and cancel.is_set():
                raise KeyboardInterrupt
            if chunk.reasoning:
                thoughts.append(chunk.reasoning)
                printer.reasoning(chunk.reasoning)
            if chunk.content:
                parts.append(chunk.content)
                printer.content(chunk.content)
            if chunk.usage:
                usage.update(chunk.usage)
            if chunk.tool_calls:
                _merge_calls(pending, chunk.tool_calls)
        printer.end()

        elapsed = round(time.perf_counter() - started, 2)
        content = "".join(parts)
        calls = [pending[index] for index in sorted(pending)]

        if stats is not None:
            stats.update(usage=usage, elapsed_s=elapsed, steps=step)

        trace.record(
            "reply",
            model=client.model,
            content=content,
            reasoning="".join(thoughts),
            usage=usage,
            elapsed_s=elapsed,
            step=step,
        )

        if not calls:
            if content:
                history.append({"role": "assistant", "content": content})
            if usage:
                printer.note(f"[{usage.get('completion_tokens', '?')} tok · {elapsed}s]")
            return content

        calls = [
            {
                "id": call["id"] or f"call_{step}_{index}",
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": call["arguments"] or "{}",
                },
            }
            for index, call in enumerate(calls)
        ]
        history.append({"role": "assistant", "content": content, "tool_calls": calls})

        for call in calls:
            name = call["function"]["name"]
            raw = call["function"]["arguments"]
            shown = raw if len(raw) <= 160 else raw[:160] + "…"
            printer.note(f"⚙ {name} {shown}")

            try:
                args = _parse_arguments(raw)
            except (json.JSONDecodeError, ValueError) as exc:
                result, action = f"错误：参数不是合法 JSON（{exc}）", "error"
            else:
                result, action = executor.run(name, args)

            first = next((line for line in result.splitlines() if line.strip()), "(空)")
            printer.note(f"  ↳ {action} · {first[:160]}")
            history.append(
                {"role": "tool", "tool_call_id": call["id"], "content": result}
            )

        if step >= cfg.max_steps:
            printer.note(f"[已达最大步数 {cfg.max_steps}，先停在这里]")
            return content

    return content
