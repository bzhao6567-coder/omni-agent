# SPDX-License-Identifier: MIT

"""平台边界：文件与命令只能在工作目录里活动。

内核不认识 Windows 与 Android 的差异，凡是落地的东西都从这里过一道。
将来移植时，这一层换成 Kotlin 的等价实现，上面的循环不用改。
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

MAX_READ_BYTES = 200_000


class OutsideWorkspace(PermissionError):
    """目标路径解析后落在工作目录之外。"""


def decode_output(raw: bytes) -> str:
    """命令输出可能是 UTF-8，也可能是 Windows 控制台的 GBK。"""
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


@dataclass
class Workspace:
    """一个被锁定的根目录。"""

    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser().resolve()

    def resolve(self, raw: str | None) -> Path:
        """把用户给的路径解析成绝对路径，越界即拒绝。"""
        text = (raw or ".").strip() or "."
        path = Path(text).expanduser()
        if not path.is_absolute():
            path = self.root / path
        resolved = path.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise OutsideWorkspace(f"{text} 不在工作目录 {self.root} 内")
        return resolved

    def relative(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:  # pragma: no cover - 已在 resolve 里挡掉
            return str(path)

    def read_text(self, raw: str | None, limit: int = MAX_READ_BYTES) -> str:
        path = self.resolve(raw)
        if path.is_dir():
            raise IsADirectoryError(f"{self.relative(path)} 是目录")
        data = path.read_bytes()[:limit]
        return decode_output(data)

    def run(self, command: str, timeout: float = 30.0) -> tuple[int, str]:
        """在工作目录里跑一条命令，返回 (退出码, 合并输出)。"""
        completed = subprocess.run(
            command,
            shell=True,
            cwd=str(self.root),
            capture_output=True,
            timeout=timeout,
        )
        output = decode_output(completed.stdout) + decode_output(completed.stderr)
        return completed.returncode, output
