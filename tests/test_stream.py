# SPDX-License-Identifier: MIT
"""流式解析的单元测试：思考内容两种字段名都要认。"""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from omni.config import Config
from omni.llm import LLMClient, reasoning_text


class _SSE(BaseHTTPRequestHandler):
    """一次返回预设好的 SSE 报文，模拟 /chat/completions 的流式响应。"""

    events = []

    def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler 约定
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = "".join(
            "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
            for event in _SSE.events
        ) + "data: [DONE]\n\n"
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):  # 静默
        pass


class ReasoningTest(unittest.TestCase):
    def setUp(self):
        _SSE.events = []
        self.server = HTTPServer(("127.0.0.1", 0), _SSE)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        base = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.cfg = Config(base_url=base, model="test-model", timeout=5)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def collect(self):
        client = LLMClient(self.cfg)
        chunks = list(client.chat_stream([{"role": "user", "content": "hi"}]))
        reasoning = "".join(chunk.reasoning for chunk in chunks)
        content = "".join(chunk.content for chunk in chunks)
        finish = next((c.finish_reason for c in chunks if c.finish_reason), None)
        return reasoning, content, finish

    def test_reasoning_text_prefers_reasoning_content(self):
        self.assertEqual(reasoning_text({"reasoning_content": "甲", "reasoning": "乙"}), "甲")
        self.assertEqual(reasoning_text({"reasoning": "乙"}), "乙")
        self.assertEqual(reasoning_text({}), "")

    def test_both_field_names_are_collected(self):
        _SSE.events = [
            {"choices": [{"delta": {"reasoning_content": "想"}}]},
            {"choices": [{"delta": {"reasoning": "一"}}]},
            {"choices": [{"delta": {"reasoning": "下"}}]},
            {"choices": [{"delta": {"content": "好"}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        ]
        reasoning, content, finish = self.collect()

        self.assertEqual(reasoning, "想一下")
        self.assertEqual(content, "好")
        self.assertEqual(finish, "stop")


if __name__ == "__main__":
    unittest.main()
