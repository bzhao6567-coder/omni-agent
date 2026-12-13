# SPDX-License-Identifier: MIT

"""命令行入口：chat / run / models / config。"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__
from .config import Config, load
from .executor import Executor
from .llm import APIError, LLMClient
from .loop import run_turn
from .platform import Workspace
from .registry import GLOBAL as REGISTRY
from .render import Printer, enable_ansi
from .trace import Trace

HELP = """\
/help              显示本帮助
/exit              退出（Ctrl+C 也可以）
/reset             清空对话上下文
/system <文本>      重设系统提示词
/model <名字>       切换模型
/tools             列出当前可用工具
/reasoning [on|off] 切换是否显示思考过程（不带参数即切换）
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="omni",
        description="接入 OpenAI 兼容接口的本地 Agent 运行时",
    )
    parser.add_argument("--base-url", help="覆盖服务地址，例如 http://127.0.0.1:8081/v1")
    parser.add_argument("--model", help="覆盖模型名")
    parser.add_argument("--key", help="覆盖 API Key")
    parser.add_argument("--system", help="覆盖系统提示词")
    parser.add_argument("--show-reasoning", action="store_true", help="显示模型思考过程（已默认开启）")
    parser.add_argument("--no-reasoning", action="store_true", help="隐藏模型思考过程")
    parser.add_argument("--no-color", action="store_true", help="关闭 ANSI 彩色输出")
    parser.add_argument("--no-trace", action="store_true", help="不写调用日志")
    parser.add_argument("--workspace", help="限制工具活动范围，默认当前目录")
    parser.add_argument("--yes", action="store_true", help="自动同意所有二次确认（危险）")
    parser.add_argument("--no-tools", action="store_true", help="不启用工具，只聊天")
    parser.add_argument("--max-steps", type=int, help="一轮内最多几步工具调用，默认 8")

    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("chat", help="进入交互会话（默认）")
    sub.add_parser("tui", help="全屏终端界面（需要 textual）")

    run = sub.add_parser("run", help="单次执行一条指令")
    run.add_argument("prompt", nargs="+")

    tools_cmd = sub.add_parser("tools", help="列出可用工具")
    tools_cmd.add_argument("--json", action="store_true", help="输出 OpenAI tools 数组")
    tools_cmd.add_argument(
        "--out", metavar="PATH", help="把 JSON 直接写入文件（UTF-8），避开管道编码问题"
    )

    sub.add_parser("models", help="列出服务端可用模型")
    sub.add_parser("config", help="打印当前生效配置")
    return parser


def apply_overrides(cfg: Config, args: argparse.Namespace) -> Config:
    if args.base_url:
        cfg.base_url = args.base_url
    if args.model:
        cfg.model = args.model
    if args.key:
        cfg.api_key = args.key
    if args.system is not None:
        cfg.system = args.system
    if args.show_reasoning:
        cfg.show_reasoning = True
    if args.no_reasoning:
        cfg.show_reasoning = False
    if args.no_trace:
        cfg.trace = False
    if args.workspace:
        cfg.workspace = args.workspace
    if args.yes:
        cfg.auto_approve = True
    if args.no_tools:
        cfg.use_tools = False
    if args.max_steps:
        cfg.max_steps = max(1, args.max_steps)
    return cfg


def make_confirm(cfg: Config, printer: Printer):
    """二次确认：自动放行 / 交互询问 / 非交互直接拒。"""
    if cfg.auto_approve:
        return lambda _preview: True
    if not sys.stdin.isatty():
        return lambda _preview: False

    def confirm(preview: str) -> bool:
        printer.note(f"⚠ 待确认：{preview}")
        try:
            answer = input("  允许？[y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer in ("y", "yes")

    return confirm


def build_runtime(cfg: Config, printer: Printer, trace: Trace):
    """组装工作目录、注册表与执行器。"""
    from . import tools  # noqa: F401 - 导入即注册内置工具

    root = Path(cfg.workspace) if cfg.workspace else Path.cwd()
    workspace = Workspace(root)
    executor = Executor(
        REGISTRY,
        workspace,
        cfg.policy,
        confirm=make_confirm(cfg, printer),
        trace=trace,
    )
    return workspace, executor


def turn(
    client: LLMClient,
    cfg: Config,
    printer: Printer,
    trace: Trace,
    history: list[dict[str, Any]],
    executor: Executor,
) -> str:
    return run_turn(
        client=client,
        cfg=cfg,
        history=history,
        printer=printer,
        trace=trace,
        executor=executor,
        registry=REGISTRY,
    )


def handle_command(
    line: str,
    cfg: Config,
    history: list[dict[str, Any]],
    printer: Printer,
    client: LLMClient,
) -> bool:
    """处理会话内命令，返回 True 表示退出。"""
    command, _, rest = line.partition(" ")
    rest = rest.strip()

    if command in ("/exit", "/quit", "/q"):
        return True
    if command == "/help":
        print(HELP, end="")
    elif command == "/reset":
        history[:] = [item for item in history if item["role"] == "system"]
        print("[上下文已清空]")
    elif command == "/system":
        history[:] = [item for item in history if item["role"] != "system"]
        if rest:
            history.insert(0, {"role": "system", "content": rest})
            cfg.system = rest
        print("[系统提示词已" + ("更新" if rest else "清除") + "]")
    elif command == "/model":
        if rest:
            client.set_model(rest)
            print(f"[模型已切换：{rest}]")
        else:
            print(f"当前模型：{client.model}")
    elif command == "/tools":
        lines = REGISTRY.describe()
        print("\n".join(lines) if lines else "(没有可用工具)")
    elif command == "/reasoning":
        if rest:
            cfg.show_reasoning = rest.lower() in ("on", "1", "true", "yes")
        else:
            cfg.show_reasoning = not cfg.show_reasoning
        printer.show_reasoning = cfg.show_reasoning
        print(f"[思考过程显示：{'开' if cfg.show_reasoning else '关'}]")
    else:
        print(f"未知命令：{command}，输入 /help 查看")
    return False


def cmd_chat(cfg: Config, args: argparse.Namespace, trace: Trace) -> int:
    printer = Printer(color=not args.no_color, show_reasoning=cfg.show_reasoning)
    client = LLMClient(cfg, notify=lambda msg: printer.note("↻ " + msg))
    workspace, executor = build_runtime(cfg, printer, trace)
    history: list[dict[str, Any]] = []
    if cfg.system:
        history.append({"role": "system", "content": cfg.system})

    print(f"OmniAgent {__version__} · {cfg.api_root()}")
    try:
        print(f"模型：{client.model}")
    except Exception as exc:  # noqa: BLE001 - 连不上也不该拦住进入会话
        print(f"模型：未就绪（{exc}）")
    print(f"工作目录：{workspace.root}")
    print(f"工具：{'开启' if cfg.use_tools else '关闭'}（/tools 查看）")
    print("输入 /help 查看命令，/exit 退出\n")

    while True:
        try:
            line = input("› ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line.startswith("/"):
            if handle_command(line, cfg, history, printer, client):
                return 0
            continue

        mark = len(history)
        history.append({"role": "user", "content": line})
        trace.record("user", content=line)
        try:
            turn(client, cfg, printer, trace, history, executor)
        except KeyboardInterrupt:
            print("\n[已中断]")
            del history[mark:]
        except APIError as exc:
            print(f"\n[请求失败] {exc}")
            del history[mark:]
        except Exception as exc:  # noqa: BLE001
            print(f"\n[错误] {exc}")
            del history[mark:]
        print()


def cmd_run(cfg: Config, args: argparse.Namespace, trace: Trace) -> int:
    printer = Printer(color=not args.no_color, show_reasoning=cfg.show_reasoning)
    client = LLMClient(cfg, notify=lambda msg: printer.note("↻ " + msg))
    workspace, executor = build_runtime(cfg, printer, trace)
    prompt = " ".join(args.prompt)

    history: list[dict[str, Any]] = []
    if cfg.system:
        history.append({"role": "system", "content": cfg.system})
    history.append({"role": "user", "content": prompt})
    trace.record("user", content=prompt, workspace=str(workspace.root))

    try:
        turn(client, cfg, printer, trace, history, executor)
    except KeyboardInterrupt:
        print("\n[已中断]")
        return 130
    except APIError as exc:
        print(f"[请求失败] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_models(cfg: Config) -> int:
    client = LLMClient(cfg)
    try:
        models = client.list_models()
    except Exception as exc:  # noqa: BLE001
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    if not models:
        print("(服务端没有返回模型)")
    for name in models:
        print(name)
    return 0


def cmd_config(cfg: Config) -> int:
    if not cfg.api_key:
        key = "(未设置)"
    elif len(cfg.api_key) > 8:
        key = cfg.api_key[:4] + "…" + cfg.api_key[-4:]
    else:
        key = "***"

    print(f"base_url     {cfg.base_url}")
    print(f"chat_url     {cfg.chat_url}")
    print(f"model        {cfg.model or '(自动探测)'}")
    print(f"api_key      {key}")
    print(f"system       {cfg.system or '(无)'}")
    print(f"temperature  {cfg.temperature}")
    print(f"max_tokens   {cfg.max_tokens or '(服务端默认)'}")
    print(f"timeout      {cfg.timeout}s")
    print(f"reasoning    {'显示' if cfg.show_reasoning else '隐藏'}")
    print(f"trace        {'开启' if cfg.trace else '关闭'}")
    print(f"workspace    {cfg.workspace or '(当前目录)'}")
    print(f"tools        {'开启' if cfg.use_tools else '关闭'}")
    print(f"max_steps    {cfg.max_steps}")
    policy = ", ".join(f"{level}={mode}" for level, mode in cfg.policy.items())
    print(f"policy       {policy}")
    print(f"auto_approve {'是（危险）' if cfg.auto_approve else '否'}")
    return 0


def cmd_tools(as_json: bool, out: str | None = None) -> int:
    from . import tools  # noqa: F401 - 导入即注册内置工具

    if as_json or out:
        text = json.dumps(REGISTRY.schemas(), ensure_ascii=False, indent=2)
        if out:
            # 由 Python 自己落盘：不经过 shell 管道，中文不会被控制台代码页损坏
            Path(out).write_text(text + "\n", encoding="utf-8", newline="\n")
            print(f"[已写入 {out}，UTF-8，{len(text)} 字符]")
            return 0
        print(text)
        return 0
    lines = REGISTRY.describe()
    print("\n".join(lines) if lines else "(没有可用工具)")
    return 0


def main(argv: list[str] | None = None) -> int:
    enable_ansi()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass

    args = build_parser().parse_args(argv)
    cfg = apply_overrides(load(), args)

    if args.cmd == "models":
        return cmd_models(cfg)
    if args.cmd == "config":
        return cmd_config(cfg)
    if args.cmd == "tools":
        return cmd_tools(args.json, args.out)

    trace = Trace(enabled=cfg.trace)
    if args.cmd == "tui":
        try:
            from .tui import launch
        except ImportError as exc:
            print(
                "[错误] 缺少 TUI 依赖，先安装：python -m pip install textual\n"
                f"       ({exc})",
                file=sys.stderr,
            )
            return 1
        return launch(cfg, trace)
    if args.cmd == "run":
        return cmd_run(cfg, args, trace)
    return cmd_chat(cfg, args, trace)


if __name__ == "__main__":
    sys.exit(main())
