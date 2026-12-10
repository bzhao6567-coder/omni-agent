# SPDX-License-Identifier: MIT

"""命令执行工具：默认走 exec 权限，需用户确认。"""

from __future__ import annotations

import subprocess
from typing import Any

from ..registry import ToolContext, tool

MAX_OUTPUT = 8000


@tool(
    "run_command",
    "在工作目录内执行一条 shell 命令，返回退出码与合并后的输出",
    permission="exec",
    parameters={
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "要执行的命令"},
            "timeout": {"type": "number", "description": "超时秒数，默认 30，最多 120"},
        },
        "required": ["command"],
    },
)
def run_command(args: dict[str, Any], ctx: ToolContext) -> str:
    command = str(args.get("command") or "").strip()
    if not command:
        return "错误：command 不能为空"

    try:
        timeout = float(args.get("timeout") or 30)
    except (TypeError, ValueError):
        timeout = 30.0
    timeout = max(1.0, min(timeout, 120.0))

    try:
        code, output = ctx.workspace.run(command, timeout)
    except subprocess.TimeoutExpired:
        return f"错误：命令超过 {timeout:.0f}s 未结束，已终止"

    output = output.strip() or "(无输出)"
    if len(output) > MAX_OUTPUT:
        output = output[:MAX_OUTPUT] + "\n…输出过长，已截断"
    return f"退出码 {code}\n{output}"
