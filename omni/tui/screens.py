# SPDX-License-Identifier: MIT

"""二次确认弹窗：write / exec 级操作被拦下时由它出面。"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class ConfirmScreen(ModalScreen[bool]):
    """返回 True 表示允许这次操作。"""

    BINDINGS = [
        Binding("y", "yes", "允许"),
        Binding("n", "no", "拒绝"),
        Binding("escape", "no", "拒绝"),
    ]

    def __init__(self, preview: str) -> None:
        super().__init__()
        self.preview = preview

    def compose(self) -> ComposeResult:
        with Container(classes="dialog"):
            yield Static("需要你确认", classes="dialog-title")
            yield Static(self.preview, classes="dialog-body")
            with Horizontal(classes="dialog-buttons"):
                yield Button("拒绝 (n)", id="no")
                yield Button("允许 (y)", id="yes", variant="success")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_yes(self) -> None:
        self.dismiss(True)

    def action_no(self) -> None:
        self.dismiss(False)
