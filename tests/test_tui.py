# SPDX-License-Identifier: MIT
"""TUI 的无头冒烟测试：能挂载、能收发一条消息。"""

import tempfile
import unittest
from pathlib import Path

from omni.config import Config
from omni.llm import Chunk
from omni.platform import Workspace
from omni.registry import Registry
from omni.trace import Trace
from omni.tui.app import COMMANDS, ChatApp


class StubClient:
    """假的协议客户端：不联网，直接吐两段增量。"""

    model = "stub-model"

    def __init__(self) -> None:
        self.seen: list[list[dict]] = []

    def chat_stream(self, messages, tools=None, **kwargs):
        self.seen.append([dict(item) for item in messages])
        yield Chunk(content="你好")
        yield Chunk(usage={"completion_tokens": 2})

    def set_model(self, name: str) -> None:
        self.model = name


class TuiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.client = StubClient()
        self.app = ChatApp(
            cfg=Config(model="stub-model", trace=False),
            client=self.client,
            registry=Registry(),
            workspace=Workspace(Path(self.tmp.name)),
            trace=Trace(enabled=False),
        )

    async def asyncTearDown(self) -> None:
        self.tmp.cleanup()

    async def test_mount_reports_ready(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            self.assertIn("就绪", self.app.status_text)

    async def test_submit_streams_answer_into_history(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            self.app.query_one("#prompt").value = "你好"
            await pilot.press("enter")
            for _ in range(60):
                await pilot.pause(0.05)
                if not self.app._busy:
                    break
            self.assertEqual(self.app.last_content, "你好")
            self.assertEqual(self.app.history[-1]["role"], "assistant")
            self.assertEqual(self.app.history[-1]["content"], "你好")

    async def test_slash_reset_keeps_system_prompt(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            self.app.history.append({"role": "user", "content": "x"})
            self.app.run_command("/reset")
            await pilot.pause()
            self.assertEqual(self.app.history, [])


    async def test_suggest_list_and_tab_cycle(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            self.app.query_one("#prompt").value = "/"
            await pilot.pause()
            self.assertTrue(self.app.suggest_active())
            self.assertEqual(len(self.app._suggest_matches), len(COMMANDS))

            await pilot.press("down")
            await pilot.pause()
            self.assertEqual(self.app._suggest_index, 1)

            await pilot.press("tab")
            await pilot.pause()
            self.assertEqual(self.app.query_one("#prompt").value, COMMANDS[1][0])

            await pilot.press("tab")
            await pilot.pause()
            self.assertEqual(self.app.query_one("#prompt").value, COMMANDS[2][0])

            await pilot.press("escape")
            await pilot.pause()
            self.assertFalse(self.app.suggest_active())


    async def test_reasoning_toggles_without_argument(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            before = self.app.cfg.show_reasoning
            self.app.run_command("/reasoning")
            await pilot.pause()
            self.assertNotEqual(self.app.cfg.show_reasoning, before)
            self.app.run_command("/reasoning")
            await pilot.pause()
            self.assertEqual(self.app.cfg.show_reasoning, before)

            self.app.run_command("/reasoning on")
            self.assertTrue(self.app.cfg.show_reasoning)
            self.app.run_command("/reasoning off")
            self.assertFalse(self.app.cfg.show_reasoning)

    async def test_ctrl_c_copies_selection_first(self) -> None:
        async with self.app.run_test() as pilot:
            await pilot.pause()
            copied: dict[str, str] = {}
            self.app.write_clipboard = lambda text: copied.setdefault("text", text)
            self.app.screen.get_selected_text = lambda: "选中的内容"
            self.app.screen.clear_selection = lambda: None

            await pilot.press("ctrl+c")
            await pilot.pause()
            self.assertEqual(copied.get("text"), "选中的内容")
            self.assertFalse(self.app._busy)


if __name__ == "__main__":
    unittest.main()
