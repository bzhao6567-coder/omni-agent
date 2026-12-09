# SPDX-License-Identifier: MIT
"""重试策略的单元测试：等量抖动、Retry-After、错误分类。"""

import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from omni.config import Config
from omni.llm import APIError, LLMClient, parse_retry_after, retry_delay


class _Plan(BaseHTTPRequestHandler):
    """按预设剧本依次返回响应，用于模拟 429 与鉴权失败。"""

    plan = []
    hits = 0

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler 约定
        index = min(_Plan.hits, len(_Plan.plan) - 1)
        status, headers, body = _Plan.plan[index]
        _Plan.hits += 1
        payload = body.encode("utf-8")
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):  # 静默，避免测试输出噪声
        pass


class RetryTest(unittest.TestCase):
    def setUp(self):
        _Plan.plan = []
        _Plan.hits = 0
        self.server = HTTPServer(("127.0.0.1", 0), _Plan)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/probe"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_delay_never_near_zero(self):
        """等量抖动：下界是标称值的一半，不会出现瞬间重试。"""
        for attempt in range(5):
            nominal = min(8.0, 0.5 * 2**attempt)
            for _ in range(50):
                value = retry_delay(attempt, 0.5, 8.0)
                self.assertGreaterEqual(value, nominal / 2 - 1e-9)
                self.assertLessEqual(value, nominal + 1e-9)

    def test_parse_retry_after_seconds(self):
        self.assertEqual(parse_retry_after("3"), 3.0)
        self.assertEqual(parse_retry_after(" 0 "), 0.0)
        self.assertIsNone(parse_retry_after(None))
        self.assertIsNone(parse_retry_after("not-a-date"))

    def test_retry_after_header_is_honored(self):
        _Plan.plan = [
            (429, {"Retry-After": "1"}, "slow down"),
            (200, {}, "ok"),
        ]
        cfg = Config(timeout=5, retry_max=3, retry_budget=10)
        notes = []
        client = LLMClient(cfg, notify=notes.append)

        started = time.monotonic()
        with client._open(self.url) as resp:
            body = resp.read().decode("utf-8")
        elapsed = time.monotonic() - started

        self.assertEqual(body, "ok")
        self.assertGreaterEqual(elapsed, 0.9)
        self.assertEqual(_Plan.hits, 2)
        self.assertTrue(any("429" in note for note in notes))

    def test_client_error_is_not_retried(self):
        _Plan.plan = [(401, {}, "unauthorized")]
        cfg = Config(timeout=5, retry_max=3, retry_budget=10)
        client = LLMClient(cfg)

        with self.assertRaises(APIError) as ctx:
            client._open(self.url)
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(_Plan.hits, 1)

    def test_retry_exhausted(self):
        _Plan.plan = [(503, {}, "busy")]
        cfg = Config(timeout=5, retry_max=2, retry_base=0.01, retry_cap=0.02, retry_budget=5)
        client = LLMClient(cfg)

        with self.assertRaises(APIError) as ctx:
            client._open(self.url)
        self.assertEqual(ctx.exception.status, 503)
        self.assertEqual(_Plan.hits, 3)  # 首次 + 两次重试


if __name__ == "__main__":
    unittest.main()
