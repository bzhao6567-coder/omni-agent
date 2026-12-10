# SPDX-License-Identifier: MIT
"""工作目录锁定、工具执行与权限闸门的单元测试。"""

import tempfile
import unittest
from pathlib import Path

from omni.executor import Executor
from omni.platform import OutsideWorkspace, Workspace
from omni.registry import Registry, Tool, ToolContext
from omni.tools import list_dir, read_file  # noqa: F401 - 导入即注册


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "note.txt").write_text("第一行\n第二行\n第三行\n", encoding="utf-8")
        (self.root / "sub").mkdir()
        self.ws = Workspace(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_relative_path_resolves_inside(self):
        self.assertEqual(self.ws.resolve("note.txt"), (self.root / "note.txt").resolve())

    def test_dotdot_escape_is_blocked(self):
        with self.assertRaises(OutsideWorkspace):
            self.ws.resolve("../outside.txt")

    def test_absolute_escape_is_blocked(self):
        with self.assertRaises(OutsideWorkspace):
            self.ws.resolve(str(Path(tempfile.gettempdir()) / "elsewhere.txt"))


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "note.txt").write_text("alpha\nbeta\n", encoding="utf-8")
        (self.root / "sub").mkdir()
        self.ws = Workspace(self.root)
        self.ctx = ToolContext(workspace=self.ws)
        self.registry = Registry()
        for name in ("read_file", "list_dir"):
            from omni.registry import GLOBAL

            item = GLOBAL.get(name)
            assert item is not None
            self.registry.add(item)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_file_numbers_lines(self):
        text = read_file({"path": "note.txt"}, self.ctx)
        self.assertIn("    1| alpha", text)
        self.assertIn("    2| beta", text)

    def test_read_file_offset_and_limit(self):
        (self.root / "many.txt").write_text("\n".join(str(i) for i in range(1, 11)), encoding="utf-8")
        text = read_file({"path": "many.txt", "offset": 4, "limit": 2}, self.ctx)
        self.assertIn("    4| 4", text)
        self.assertIn("    5| 5", text)
        self.assertNotIn("    6| 6", text)

    def test_list_dir_marks_directories(self):
        text = list_dir({}, self.ctx)
        self.assertIn("[目录] sub/", text)
        self.assertIn("[文件] note.txt", text)


class ExecutorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Workspace(Path(self.tmp.name))
        (self.ws.root / "note.txt").write_text("hello\n", encoding="utf-8")
        self.registry = Registry()
        from omni.registry import GLOBAL

        item = GLOBAL.get("read_file")
        assert item is not None
        self.registry.add(item)

        self.write_tool = Tool(
            name="write_probe",
            description="只用于测试",
            permission="write",
            parameters={"type": "object", "properties": {}, "required": []},
            func=lambda args, ctx: "写入成功",
        )
        self.registry.add(self.write_tool)

    def tearDown(self):
        self.tmp.cleanup()

    def test_allow_policy_executes(self):
        executor = Executor(self.registry, self.ws, {"read": "allow"})
        result, action = executor.run("read_file", {"path": "note.txt"})
        self.assertEqual(action, "allow")
        self.assertIn("hello", result)

    def test_deny_policy_short_circuits(self):
        executor = Executor(self.registry, self.ws, {"write": "deny"})
        result, action = executor.run("write_probe", {})
        self.assertEqual(action, "deny")
        self.assertIn("权限不足", result)

    def test_ask_denied_by_user(self):
        executor = Executor(self.registry, self.ws, {"write": "ask"}, confirm=lambda _p: False)
        result, action = executor.run("write_probe", {})
        self.assertEqual(action, "deny")
        self.assertIn("用户拒绝", result)

    def test_ask_approved_by_user(self):
        executor = Executor(self.registry, self.ws, {"write": "ask"}, confirm=lambda _p: True)
        result, action = executor.run("write_probe", {})
        self.assertEqual(action, "ask")
        self.assertEqual(result, "写入成功")

    def test_unknown_tool(self):
        executor = Executor(self.registry, self.ws, {})
        result, action = executor.run("nope", {})
        self.assertEqual(action, "error")
        self.assertIn("没有名为 nope 的工具", result)

    def test_escape_returns_error_not_crash(self):
        executor = Executor(self.registry, self.ws, {"read": "allow"})
        result, action = executor.run("read_file", {"path": "../x.txt"})
        self.assertEqual(action, "error")
        self.assertIn("不在工作目录", result)


class SchemaTest(unittest.TestCase):
    def test_schema_shape(self):
        from omni.registry import GLOBAL

        schemas = GLOBAL.schemas()
        self.assertTrue(schemas)
        for item in schemas:
            self.assertEqual(item["type"], "function")
            self.assertIn("name", item["function"])
            self.assertEqual(item["function"]["parameters"]["type"], "object")


if __name__ == "__main__":
    unittest.main()
