# SPDX-License-Identifier: MIT

"""全屏 TUI：转录区 + 常驻输入框 + 状态栏。

这一层只做终端界面，不含 Agent 逻辑——循环、工具、权限都在内核里。
换成 Android 的 Compose 时，被替换的就是这个文件。
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Header, Input, Markdown, Static
from rich.text import Text

from ..config import Config
from ..executor import Executor
from ..llm import LLMClient
from ..loop import run_turn
from ..platform import Workspace
from ..registry import Registry
from ..trace import Trace
from .screens import ConfirmScreen

# 命令表：名字、说明、补全后是否补一个空格（等参数）
COMMANDS: list[tuple[str, str, str]] = [
    ("/help", "显示本帮助", ""),
    ("/reset", "清空上下文", ""),
    ("/clear", "清屏（不动上下文）", ""),
    ("/model", "查看或切换模型", " "),
    ("/tools", "列出可用工具", ""),
    ("/reasoning", "开关思考过程显示", " "),
    ("/exit", "退出", ""),
]

HELP_TEXT = "\n".join(f"{name:<17}{desc}" for name, desc, _ in COMMANDS) + """

输入 / 会列出命令：↑↓ 选择，Tab 补全并往下遍历，Esc 收起。
Ctrl+C 中断生成，空闲时退出；Ctrl+L 清屏；Ctrl+R 切换思考显示。"""


def copy_windows(text: str) -> bool:
    """Windows 下直接用 Win32 剪贴板，不依赖终端是否支持 OSC 52。"""
    try:
        import ctypes

        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32

        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p

        data = text.encode("utf-16-le") + b"\x00\x00"
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                return False
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                return False
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            return bool(user32.SetClipboardData(CF_UNICODETEXT, handle))
        finally:
            user32.CloseClipboard()
    except Exception:  # noqa: BLE001 - 剪贴板失败不该影响主流程
        return False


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
        app = self.app
        if isinstance(app, ChatApp) and app.suggest_active():
            if event.key == "up":
                event.stop()
                event.prevent_default()
                app.move_suggest(-1)
                return
            if event.key == "down":
                event.stop()
                event.prevent_default()
                app.move_suggest(1)
                return
            if event.key == "tab":
                event.stop()
                event.prevent_default()
                app.cycle_suggest()
                return
            if event.key == "escape":
                event.stop()
                event.prevent_default()
                app.hide_suggest(mute=True)
                return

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
    #suggest { height: auto; max-height: 10; border: round $accent; background: $panel; margin: 0 1; padding: 0 1; }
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
        Binding("ctrl+c", "interrupt", "复制/中断", priority=True),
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
        self._suggest: Static
        self._suggest_matches: list[tuple[str, str, str]] = []
        self._suggest_index = 0
        self._suggest_muted = False
        self._completed_value: str | None = None

    # -- 布局 ---------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        yield VerticalScroll(id="transcript")
        yield Static("", id="suggest")
        yield PromptInput(placeholder="问点什么，Enter 发送；/help 看命令", id="prompt")
        yield Static("", id="status")

    def on_mount(self) -> None:
        self.title = "OmniAgent"
        self._transcript = self.query_one("#transcript", VerticalScroll)
        self._status = self.query_one("#status", Static)
        self._input = self.query_one("#prompt", PromptInput)
        self._suggest = self.query_one("#suggest", Static)
        self._suggest.display = False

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
        self.hide_suggest()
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

    # -- 命令补全 -----------------------------------------------------------

    def suggest_active(self) -> bool:
        return bool(self._suggest_matches) and self._suggest.display

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._completed_value is not None and event.value == self._completed_value:
            self._completed_value = None  # 自己填进去的值，列表保持不动
            return
        self._completed_value = None
        self._suggest_muted = False
        self.refresh_suggest(event.value)

    def refresh_suggest(self, value: str) -> None:
        if self._suggest_muted or not value.startswith("/") or " " in value:
            self.hide_suggest()
            return
        matches = [item for item in COMMANDS if item[0].startswith(value)]
        if not matches:
            self.hide_suggest()
            return
        self._suggest_matches = matches
        self._suggest_index = 0
        self.render_suggest()

    def render_suggest(self) -> None:
        text = Text()
        for index, (name, desc, _) in enumerate(self._suggest_matches):
            hit = index == self._suggest_index
            text.append("› " if hit else "  ", style="bold cyan" if hit else "")
            text.append(name, style="bold reverse" if hit else "bold")
            text.append(f"  {desc}\n", style="reverse" if hit else "dim")
        self._suggest.update(text)
        self._suggest.display = True

    def hide_suggest(self, mute: bool = False) -> None:
        self._suggest_matches = []
        self._suggest_index = 0
        self._suggest_muted = mute
        self._suggest.display = False

    def move_suggest(self, delta: int) -> None:
        if not self.suggest_active():
            return
        self._suggest_index = (self._suggest_index + delta) % len(self._suggest_matches)
        self.render_suggest()

    def cycle_suggest(self) -> None:
        """Tab：补全当前高亮项，高亮下移一格，连续按就能把候选遍历一遍。"""
        if not self.suggest_active():
            return
        name, _, suffix = self._suggest_matches[self._suggest_index]
        value = name + suffix
        self._completed_value = value
        self._input.value = value
        self._input.cursor_position = len(value)
        self._suggest_index = (self._suggest_index + 1) % len(self._suggest_matches)
        self.render_suggest()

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
            if rest:
                self.cfg.show_reasoning = rest.lower() in ("on", "1", "true", "yes")
            else:
                self.cfg.show_reasoning = not self.cfg.show_reasoning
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
        selected = self.screen.get_selected_text()
        if selected:
            self.write_clipboard(selected)
            self.screen.clear_selection()
            self.add_note(f"[已复制 {len(selected)} 字]")
            return
        if self._busy:
            self._cancel.set()
            self.add_note("[正在中断…]")
        else:
            self.exit()

    def write_clipboard(self, text: str) -> None:
        """Windows 直接写 Win32 剪贴板；其他平台走终端的 OSC 52。"""
        if os.name == "nt" and copy_windows(text):
            return
        self.copy_to_clipboard(text)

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
