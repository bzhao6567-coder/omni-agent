# SPDX-License-Identifier: MIT

"""CLI 契约导出：必须写出合法 UTF-8，且中文不能被控制台代码页损坏。"""

import json
import tempfile
import unittest
from pathlib import Path

from omni.cli import main


class ToolsOutTest(unittest.TestCase):
    def test_out_writes_utf8_without_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "tool.schema.json"
            self.assertEqual(main(["tools", "--out", str(target)]), 0)

            raw = target.read_bytes()
            text = raw.decode("utf-8")  # 解码失败即说明写坏了
            data = json.loads(text)

            names = [item["function"]["name"] for item in data]
            self.assertIn("read_file", names)
            self.assertIn("search_cases", names)
            self.assertIn("读取", text)
            self.assertNotIn("\ufffd", text)
            self.assertTrue(raw.endswith(b"\n"))
            self.assertNotIn(b"\r\n", raw)


if __name__ == "__main__":
    unittest.main()
