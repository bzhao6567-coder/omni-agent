# SPDX-License-Identifier: MIT

"""文件类工具：读与列目录。"""

from __future__ import annotations

from typing import Any

from ..registry import ToolContext, tool

MAX_LINES = 2000


@tool(
    "read_file",
    "读取工作目录内的文本文件，返回带行号的内容",
    permission="read",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对工作目录的路径"},
            "offset": {"type": "integer", "description": "从第几行开始，1 起"},
            "limit": {"type": "integer", "description": "最多读多少行，默认 200"},
        },
        "required": ["path"],
    },
)
def read_file(args: dict[str, Any], ctx: ToolContext) -> str:
    raw = str(args.get("path") or "").strip()
    if not raw:
        return "错误：path 不能为空"

    path = ctx.workspace.resolve(raw)
    if path.is_dir():
        return f"错误：{ctx.workspace.relative(path)} 是目录，请用 list_dir"

    text = ctx.workspace.read_text(raw)
    lines = text.splitlines()
    offset = max(1, int(args.get("offset") or 1))
    limit = max(1, min(int(args.get("limit") or 200), MAX_LINES))
    window = lines[offset - 1 : offset - 1 + limit]
    if not window:
        return f"（{ctx.workspace.relative(path)} 共 {len(lines)} 行，offset 超出范围）"

    body = "\n".join(f"{offset + i:>5}| {line}" for i, line in enumerate(window))
    end = offset - 1 + limit
    if end < len(lines):
        body += f"\n…共 {len(lines)} 行，已截断，可用 offset={end + 1} 续读"
    return body


@tool(
    "list_dir",
    "列出目录内容，含类型与文件大小",
    permission="read",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对工作目录的路径，默认根目录"},
        },
        "required": [],
    },
)
def list_dir(args: dict[str, Any], ctx: ToolContext) -> str:
    target = ctx.workspace.resolve(str(args.get("path") or "."))
    if not target.is_dir():
        return f"错误：{ctx.workspace.relative(target)} 不是目录"

    entries = sorted(
        target.iterdir(), key=lambda item: (item.is_file(), item.name.lower())
    )
    if not entries:
        return "（空目录）"

    rows: list[str] = []
    for entry in entries[:500]:
        name = ctx.workspace.relative(entry)
        if entry.is_dir():
            rows.append(f"[目录] {name}/")
        else:
            try:
                size = entry.stat().st_size
            except OSError:  # pragma: no cover - 权限或竞态
                size = -1
            rows.append(f"[文件] {name}  {size} B")
    if len(entries) > 500:
        rows.append(f"…共 {len(entries)} 项，只列前 500 项")
    return "\n".join(rows)
