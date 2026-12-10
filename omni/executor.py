# SPDX-License-Identifier: MIT

"""执行闸门：权限分级 + 二次确认。

策略来自配置的 ``[policy]``：``allow`` 直接放行，``ask`` 逐次问，
``deny`` 直接拒。被拒也作为工具结果回喂给模型，让它自己换路。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .platform import OutsideWorkspace, Workspace
from .registry import Registry, ToolContext

ALLOW, ASK, DENY = "allow", "ask", "deny"


class Executor:
    def __init__(
        self,
        registry: Registry,
        workspace: Workspace,
        policy: dict[str, str],
        confirm: Callable[[str], bool] | None = None,
        trace: Any = None,
    ) -> None:
        self.registry = registry
        self.workspace = workspace
        self.policy = policy
        self.confirm = confirm
        self.trace = trace

    def run(self, name: str, args: dict[str, Any]) -> tuple[str, str]:
        """执行一个工具，返回 (结果文本, 动作)。动作是 allow/ask/deny/error。"""
        tool = self.registry.get(name)
        if tool is None:
            return f"错误：没有名为 {name} 的工具", "error"

        level = tool.permission
        decision = self.policy.get(level, DENY)
        preview = f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"

        if decision == DENY:
            self._log(name, args, "deny", "策略拒绝")
            return f"权限不足：{level} 级操作被策略拒绝（deny）", "deny"

        if decision == ASK:
            if self.confirm is None or not self.confirm(preview):
                self._log(name, args, "deny", "用户拒绝")
                return "用户拒绝了这次操作，请换一种做法或先说明理由", "deny"

        try:
            result = tool.func(args, ToolContext(workspace=self.workspace, trace=self.trace))
        except OutsideWorkspace as exc:
            self._log(name, args, "error", str(exc))
            return f"错误：{exc}", "error"
        except FileNotFoundError:
            self._log(name, args, "error", "文件不存在")
            return "错误：文件或目录不存在", "error"
        except Exception as exc:  # noqa: BLE001 - 工具出错要回喂给模型
            self._log(name, args, "error", str(exc))
            return f"错误：{exc}", "error"

        self._log(name, args, decision, result[:200])
        return result, decision

    def _log(self, name: str, args: dict[str, Any], action: str, detail: str) -> None:
        if self.trace is None:
            return
        self.trace.record(
            "tool", tool=name, args=args, action=action, result=str(detail)[:500]
        )
