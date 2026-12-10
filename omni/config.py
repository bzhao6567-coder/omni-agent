# SPDX-License-Identifier: MIT

"""配置加载：TOML 文件打底，环境变量覆盖。

查找顺序：
1. ``~/.omni/config.toml``（可用 ``OMNI_HOME`` 改目录）
2. 环境变量 ``OMNI_BASE_URL`` / ``OMNI_API_KEY`` / ``OMNI_MODEL`` ...
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(os.environ.get("OMNI_HOME") or (Path.home() / ".omni"))
CONFIG_PATH = APP_DIR / "config.toml"
DEFAULT_BASE_URL = "http://127.0.0.1:8081/v1"
DEFAULT_POLICY = {"read": "allow", "write": "ask", "exec": "ask", "network": "deny"}


@dataclass
class Config:
    """一次运行所需的全部配置。"""

    base_url: str = DEFAULT_BASE_URL
    api_key: str = ""
    model: str = ""
    system: str = ""
    temperature: float = 0.7
    max_tokens: int = 0  # 0 表示交给服务端默认值
    timeout: float = 300.0
    retry_max: int = 3
    retry_base: float = 0.5
    retry_cap: float = 8.0
    retry_budget: float = 30.0
    show_reasoning: bool = False
    insecure: bool = False
    trace: bool = True
    workspace: str = ""  # 空表示当前目录
    max_steps: int = 8
    auto_approve: bool = False
    use_tools: bool = True
    policy: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_POLICY))

    def api_root(self) -> str:
        """把 base_url 归一化成以 ``/v1`` 结尾的形式。"""
        base = (self.base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        if not base:
            base = DEFAULT_BASE_URL
        if not (base.endswith("/v1") or "/v1/" in base):
            base = base + "/v1"
        return base

    @property
    def chat_url(self) -> str:
        return self.api_root() + "/chat/completions"

    @property
    def models_url(self) -> str:
        return self.api_root() + "/models"


def _section(data: dict, name: str) -> dict:
    value = data.get(name, {})
    return value if isinstance(value, dict) else {}


def load(path: Path | None = None) -> Config:
    """读取配置文件并叠加环境变量。"""
    cfg = Config()
    config_path = path or CONFIG_PATH

    if config_path.is_file():
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
        server = _section(data, "server")
        chat = _section(data, "chat")
        ui = _section(data, "ui")

        cfg.base_url = str(server.get("base_url", cfg.base_url))
        cfg.api_key = str(server.get("api_key", cfg.api_key))
        cfg.model = str(server.get("model", cfg.model))
        cfg.timeout = float(server.get("timeout", cfg.timeout))
        cfg.retry_max = int(server.get("retry_max", cfg.retry_max))
        cfg.retry_base = float(server.get("retry_base", cfg.retry_base))
        cfg.retry_cap = float(server.get("retry_cap", cfg.retry_cap))
        cfg.retry_budget = float(server.get("retry_budget", cfg.retry_budget))
        cfg.insecure = bool(server.get("insecure", cfg.insecure))
        cfg.workspace = str(server.get("workspace", cfg.workspace))
        cfg.max_steps = int(server.get("max_steps", cfg.max_steps))
        cfg.auto_approve = bool(server.get("auto_approve", cfg.auto_approve))

        policy = _section(data, "policy")
        for level, fallback in DEFAULT_POLICY.items():
            value = str(policy.get(level, cfg.policy.get(level, fallback))).strip().lower()
            if value in ("allow", "ask", "deny"):
                cfg.policy[level] = value

        cfg.system = str(chat.get("system", cfg.system))
        cfg.temperature = float(chat.get("temperature", cfg.temperature))
        cfg.max_tokens = int(chat.get("max_tokens", cfg.max_tokens))

        cfg.show_reasoning = bool(ui.get("show_reasoning", cfg.show_reasoning))
        cfg.trace = bool(ui.get("trace", cfg.trace))

    if value := os.environ.get("OMNI_BASE_URL"):
        cfg.base_url = value
    if value := os.environ.get("OMNI_API_KEY"):
        cfg.api_key = value
    if value := os.environ.get("OMNI_MODEL"):
        cfg.model = value
    if value := os.environ.get("OMNI_SYSTEM"):
        cfg.system = value
    if value := os.environ.get("OMNI_INSECURE"):
        cfg.insecure = value.strip().lower() in ("1", "true", "yes", "on")
    if value := os.environ.get("OMNI_WORKSPACE"):
        cfg.workspace = value

    return cfg
