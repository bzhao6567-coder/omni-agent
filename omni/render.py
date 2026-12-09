# SPDX-License-Identifier: MIT

"""终端渲染：把「思考中」「思考过程」「正文」区分开。

只做 ANSI，不引入第三方 TUI 库——这一层将来会被 Android 的 Compose 整体替换。
"""

from __future__ import annotations

import os
import sys

DIM = "\033[2m"
RESET = "\033[0m"


def enable_ansi() -> None:
    """Windows 控制台默认不开 VT 序列，这里用空命令触发一次。"""
    if os.name == "nt":
        try:
            os.system("")
        except Exception:  # pragma: no cover - 极少数受限终端
            pass


class Printer:
    def __init__(self, color: bool = True, show_reasoning: bool = False) -> None:
        self.color = color
        self.show_reasoning = show_reasoning
        self._thinking = False
        self._reasoning_open = False

    def _write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def thinking(self) -> None:
        """模型开始吐思考内容、但我们选择不显示时，只留一个提示。"""
        if self._thinking:
            return
        self._thinking = True
        self._write("\r" + DIM + "思考中…" + RESET if self.color else "\r思考中…")

    def _clear_thinking(self) -> None:
        if not self._thinking:
            return
        self._thinking = False
        self._write("\r\033[K" if self.color else "\r          \r")

    def reasoning(self, text: str) -> None:
        self._clear_thinking()
        if not self.show_reasoning:
            return
        if not self._reasoning_open:
            self._reasoning_open = True
            self._write(DIM if self.color else "")
        self._write(text)

    def content(self, text: str) -> None:
        self._clear_thinking()
        if self._reasoning_open:
            self._reasoning_open = False
            self._write((RESET if self.color else "") + "\n\n")
        self._write(text)

    def end(self) -> None:
        self._clear_thinking()
        if self._reasoning_open:
            self._reasoning_open = False
            self._write(RESET if self.color else "")
        self._write("\n")

    def note(self, text: str) -> None:
        self._write((DIM + text + RESET if self.color else text) + "\n")
