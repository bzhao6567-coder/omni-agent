# SPDX-License-Identifier: MIT

"""调用留痕：每次请求写一行 JSONL，方便回看「它当时到底看到了什么」。

日志默认落在 ``~/.omni/traces/``。不记录 API Key。
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from .config import APP_DIR


class Trace:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.path: Path | None = None
        if not enabled:
            return
        folder = APP_DIR / "traces"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = folder / f"{stamp}-{uuid.uuid4().hex[:6]}.jsonl"

    def record(self, event: str, **fields: Any) -> None:
        if not self.enabled or self.path is None:
            return
        payload = {"ts": round(time.time(), 3), "event": event, **fields}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
