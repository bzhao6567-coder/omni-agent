# SPDX-License-Identifier: MIT

"""工具注册表：加一个工具只写一个函数，内核不动。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .platform import Workspace

PERMISSIONS = ("read", "write", "exec", "network")


@dataclass
class ToolContext:
    """工具运行时能拿到的东西，仅此三样。"""

    workspace: Workspace
    trace: Any = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    permission: str
    parameters: dict[str, Any]
    func: Callable[[dict[str, Any], ToolContext], str]

    def schema(self) -> dict[str, Any]:
        """OpenAI 的 tools 数组元素。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def add(self, item: Tool) -> None:
        if item.permission not in PERMISSIONS:
            raise ValueError(f"未知权限等级：{item.permission}")
        if item.name in self._tools:
            raise ValueError(f"工具重名：{item.name}")
        self._tools[item.name] = item

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [item.schema() for item in self._tools.values()]

    def describe(self) -> list[str]:
        return [
            f"{item.name:<12} {item.permission:<8} {item.description}"
            for item in self._tools.values()
        ]


GLOBAL = Registry()


def tool(
    name: str,
    description: str,
    *,
    permission: str = "read",
    parameters: dict[str, Any] | None = None,
) -> Callable[[Callable[[dict[str, Any], ToolContext], str]], Callable]:
    """注册一个工具。"""

    def decorator(func: Callable[[dict[str, Any], ToolContext], str]) -> Callable:
        GLOBAL.add(
            Tool(
                name=name,
                description=description,
                permission=permission,
                parameters=parameters
                or {"type": "object", "properties": {}, "required": []},
                func=func,
            )
        )
        return func

    return decorator
