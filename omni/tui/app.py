# SPDX-License-Identifier: MIT

"""全屏 TUI：转录区 + 常驻输入框 + 状态栏。

这一层只做终端界面，不含 Agent 逻辑——循环、工具、权限都在内核里。
换成 Android 的 Compose 时，被替换的就是这个文件。
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Header, Input, Markdown, Static

from ..config import Config
from ..executor import Executor
from ..llm import LLMClient
from ..loop import run_turn
from ..platform import Workspace
from ..registry import Registry
from ..trace import Trace
from .screens import ConfirmScreen

HELP_TEXT = """\
/help             显示本帮助
/reset            清空上下文
/clear            清屏（不动上下文）
/model <名字>      切换模型
/tools            列出可用工具
/reasoning on|off 切换思考过程显示
/exit             退出

Ctrl+C 中断生成，空闲时退出；Ctrl+L 清屏；Ctrl+R 切换思考显示。"""


class PromptInput(Input):
    """带历史的输入框：上/下翻之前问过的话。"""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.history: list[str] = []
        self._index = 0

    def remember(self, text: str) -> None:
        if not text:
            return
        if not self.history or self.history[-1] != text:
            self.history.append(text)
        self._index = len(self.history)

    def on_key(self, event: Any) -> None:
        if event.key == "up" and self.history:
            event.stop()
            event.prevent_default()
            self._index = max(0, self._index - 1)
            self.value = self.history[self._index]
        elif event.key == "down" and self.history:
            event.stop()
            event.prevent_default()
            self._index = min(len(self.history), self._index + 1)
            self.value = (
                self.history[self._index] if self._index < len(self.history) else ""
            )


class StreamSink:
    """把内核的流式增量搬到 UI 线程，顺带限流。"""

    def __init__(self, app: "ChatApp") -> None:
        self.app = app
        self.reason_text = ""
        self.content_text = ""
        self._last = 0.0

    def _flush(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last < 0.05:
            return
        self._last = now
        self.app.call_from_thread(
            self.app.render_stream, self.reason_text, self.content_text
        )

    def reasoning(self, text: str) -> None:
        self.reason_text += text
        self._flush()

    def content(self, text: str) -> None:
        self.content_text += text
        self._flush()

    def end(self) -> None:
        self._flush(force=True)
        self.app.call_from_thread(self.app.end_stream)

    def note(self, text: str) -> None:
        kind = "tool" if text.startswith(("⚙", "  ↳", "[")) else "note"
        self.app.call_from_thread(self.app.add_note, text, kind)


class ChatApp(App[None]):
    CSS = """
    Screen { background: $surface; }
    #transcript { height: 1fr; padding: 0 1; }
    #prompt { margin: 0 1; }
    #status { height: 1; background: $panel; color: $text-muted; padding: 0 1; }
    .user { color: $success; text-style: bold; margin: 1 0 0 0; }
    .note { color: $text-muted; }
    .tool { color: $accent; margin: 0 0 0 2; }
    .reasoning { color: $text-muted; text-style: italic; margin: 0 0 0 2; }
    .answer { margin: 1 0 0 0; }
    .dialog {
        width: 72; height: auto; padding: 1 2;
        background: $panel; border: thick $accent;
    }
    .dialog-title { text-style: bold; margin-bottom: 1; }
    .dialog-body { margin-bottom: 1; }
    .dialog-buttons { height: auto; align-horizontal: right; }
    ConfirmScreen { align: center middle; background: $background 60%; }
    """

    BINDINGS = [
        Binding("ctrl+c", "interrupt", "中断/退出", priority=True),
        Binding("ctrl+l", "clear", "清屏"),
        Binding("ctrl+r", "toggle_reasoning", "思考"),
        Binding("ctrl+q", "quit", "退出"),
    ]

    def __init__(
        self,
        *,
        cfg: Config,
        client: LLMClient,
        registry: Registry,
        workspace: Workspace,
        trace: Trace,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.client = client
        self.registry = registry
        self.workspace = workspace
        self.trace = trace
        self.history: list[dict[str, Any]] = []
        if cfg.system:
            self.history.append({"role": "system", "content": cfg.system})
        self.executor = Executor(
            registry, workspace, cfg.policy, confirm=self._confirm, trace=trace
        )

        self._busy = False
        self._cancel = threading.Event()
        self._mark = 0
        self._stats: dict[str, Any] = {}
        self._reason: Static | None = None
        self._answer: Markdown | None = None
        self.last_content = ""
        self.status_text = ""
        self.notes: list[str] = []

        self._transcript: VerticalScroll
        self._status: Static
        self._input: PromptInput

    # -- 布局 ---------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        yield VerticalScroll(id="transcript")
        yield PromptInput(placeholder="问点什么，Enter 发送；/help 看命令", id="prompt")
        yield Static("", id="status")

    def on_mount(self) -> None:
        self.title = "OmniAgent"
        self._transcript = self.query_one("#transcript", VerticalScroll)
        self._status = self.query_one("#status", Static)
        self._input = self.query_one("#prompt", PromptInput)

        self.sub_title = self.model_name()
        self.add_note(f"模型 {self.model_name()} · 工作目录 {self.workspace.root}")
        self.add_note("read 直接放行；write / exec 会先弹确认。Ctrl+C 中断生成，空闲时退出。")
        self.update_status("就绪")
        self._input.focus()

    def model_name(self) -> str:
        try:
            return self.client.model
        except Exception:  # noqa: BLE001 - 连不上也要能进界面
            return "未就绪"

    # -- 交互 ---------------------------------------------------------------

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        self._input.remember(text)

        if text.startswith("/"):
            self.run_command(text)
            return
        if self._busy:
            self.add_note("还在生成，稍等或按 Ctrl+C 中断。")
            return

        self._mark = len(self.history)
        self.history.append({"role": "user", "content": text})
        self.trace.record("user", content=text, workspace=str(self.workspace.root))
        self.add_user(text)
        self._busy = True
        self._cancel.clear()
        self.update_status("生成中…")
        self.stream_turn()

    @work(thread=True, exclusive=True, group="turn")
    def stream_turn(self) -> None:
        sink = StreamSink(self)
        try:
            run_turn(
                client=self.client,
                cfg=self.cfg,
                history=self.history,
                printer=sink,
                trace=self.trace,
                executor=self.executor,
                registry=self.registry,
                stats=self._stats,
                cancel=self._cancel,
            )
        except KeyboardInterrupt:
            self._rollback()
            self.call_from_thread(self.add_note, "[已中断]")
        except Exception as exc:  # noqa: BLE001 - 任何失败都要回到可交互状态
            self._rollback()
            self.call_from_thread(self.add_note, f"[错误] {exc}")
        finally:
            self.call_from_thread(self.finish_turn)

    def _rollback(self) -> None:
        del self.history[self._mark :]

    def finish_turn(self) -> None:
        self._busy = False
        usage = self._stats.get("usage") or {}
        if usage:
            self.update_status(
                f"就绪 · 上次 {usage.get('completion_tokens', '?')} tok · "
                f"{self._stats.get('elapsed_s', '?')}s · "
                f"{self._stats.get('steps', 1)} 步"
            )
        else:
            self.update_status("就绪")
        self._input.focus()

    # -- 渲染 ---------------------------------------------------------------

    def render_stream(self, reason: str, content: str) -> None:
        if self._reason is None:
            self._reason = Static("", classes="reasoning", markup=False)
            self._transcript.mount(self._reason)
        if self._answer is None:
            self._answer = Markdown("")
            self._transcript.mount(self._answer)

        show = self.cfg.show_reasoning and bool(reason)
        self._reason.display = show
        if show:
            self._reason.update(reason)
        if content:
            self._answer.update(content)
            self.last_content = content
        self.scroll_end()

    def end_stream(self) -> None:
        self._reason = None
        self._answer = None

    def add_user(self, text: str) -> None:
        self._transcript.mount(Static(f"› {text}", classes="user", markup=False))
        self.scroll_end()

    def add_note(self, text: str, kind: str = "note") -> None:
        self.notes.append(text)
        self._transcript.mount(Static(text, classes=kind, markup=False))
        self.scroll_end()

    def update_status(self, text: str) -> None:
        policy = " ".join(f"{k}={v}" for k, v in self.cfg.policy.items())
        self.status_text = f"{text} ｜ {self.workspace.root.name} ｜ {policy}"
        self._status.update(self.status_text)

    def scroll_end(self) -> None:
        self._transcript.scroll_end(animate=False)

    # -- 命令 ---------------------------------------------------------------

    def run_command(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        rest = rest.strip()

        if command in ("/exit", "/quit", "/q"):
            self.exit()
        elif command == "/help":
            self.add_note(HELP_TEXT)
        elif command in ("/clear", "/reset"):
            self._transcript.remove_children()
            if command == "/reset":
                self.history[:] = [
                    item for item in self.history if item["role"] == "system"
                ]
                self.add_note("[上下文已清空]")
        elif command == "/model":
            if rest:
                self.client.set_model(rest)
                self.cfg.model = rest
                self.sub_title = rest
                self.add_note(f"[模型已切换：{rest}]")
            else:
                self.add_note(f"当前模型：{self.model_name()}")
        elif command == "/tools":
            lines = self.registry.describe()
            self.add_note("\n".join(lines) if lines else "(没有可用工具)")
        elif command == "/reasoning":
            self.cfg.show_reasoning = rest.lower() in ("on", "1", "true", "yes")
            state = "开" if self.cfg.show_reasoning else "关"
            self.add_note(f"[思考过程显示：{state}]")
        else:
            self.add_note(f"未知命令：{command}，/help 查看")

    def action_clear(self) -> None:
        self._transcript.remove_children()

    def action_toggle_reasoning(self) -> None:
        self.cfg.show_reasoning = not self.cfg.show_reasoning
        state = "开" if self.cfg.show_reasoning else "关"
        self.add_note(f"[思考过程显示：{state}]")

    def action_interrupt(self) -> None:
        if self._busy:
            self._cancel.set()
            self.add_note("[正在中断…]")
        else:
            self.exit()

    # -- 确认弹窗 -----------------------------------------------------------

    def _confirm(self, preview: str) -> bool:
        """在工作线程里被调用：弹窗、等结果。"""
        if self.cfg.auto_approve:
            return True
        done = threading.Event()
        result = {"ok": False}

        def callback(value: bool | None) -> None:
            result["ok"] = bool(value)
            done.set()

        self.call_from_thread(self.push_screen, ConfirmScreen(preview), callback)
        done.wait(timeout=300)
        return result["ok"]


def launch(cfg: Config, trace: Trace) -> int:
    """TUI 入口：组装内核后交给 ChatApp。"""
    from .. import tools  # noqa: F401 - 导入即注册内置工具
    from ..registry import GLOBAL
    from ..llm import LLMClient

    root = Path(cfg.workspace) if cfg.workspace else Path.cwd()
    app = ChatApp(
        cfg=cfg,
        client=LLMClient(cfg),
        registry=GLOBAL,
        workspace=Workspace(root),
        trace=trace,
    )
    app.run()
    return 0
