# SPDX-License-Identifier: MIT

"""命令行入口：chat / run / models / config。"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any

from . import __version__
from .config import Config, load
from .llm import APIError, LLMClient
from .render import Printer, enable_ansi
from .trace import Trace

HELP = """\
/help              显示本帮助
/exit              退出（Ctrl+C 也可以）
/reset             清空对话上下文
/system <文本>      重设系统提示词
/model <名字>       切换模型
/reasoning on|off  切换是否显示思考过程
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
    parser.add_argument("--show-reasoning", action="store_true", help="显示模型思考过程")
    parser.add_argument("--no-color", action="store_true", help="关闭 ANSI 彩色输出")
    parser.add_argument("--no-trace", action="store_true", help="不写调用日志")

    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("chat", help="进入交互会话（默认）")

    run = sub.add_parser("run", help="单次执行一条指令")
    run.add_argument("prompt", nargs="+")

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
    if args.no_trace:
        cfg.trace = False
    return cfg


def stream_reply(
    client: LLMClient,
    cfg: Config,
    printer: Printer,
    history: list[dict[str, Any]],
    trace: Trace,
) -> str:
    """跑完一轮对话，把增量直接打到终端。"""
    parts: list[str] = []
    thoughts: list[str] = []
    usage: dict[str, Any] = {}
    started = time.perf_counter()

    try:
        for chunk in client.chat_stream(history):
            if chunk.reasoning:
                thoughts.append(chunk.reasoning)
                printer.reasoning(chunk.reasoning)
            if chunk.content:
                parts.append(chunk.content)
                printer.content(chunk.content)
            if chunk.usage:
                usage.update(chunk.usage)
    finally:
        printer.end()

    elapsed = round(time.perf_counter() - started, 2)
    answer = "".join(parts)
    if answer:
        history.append({"role": "assistant", "content": answer})

    trace.record(
        "reply",
        model=client.model,
        content=answer,
        reasoning="".join(thoughts),
        usage=usage,
        elapsed_s=elapsed,
    )
    if usage:
        printer.note(
            f"[{usage.get('completion_tokens', '?')} tok · {elapsed}s]"
        )
    return answer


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
    elif command == "/reasoning":
        cfg.show_reasoning = rest.lower() in ("on", "1", "true", "yes")
        printer.show_reasoning = cfg.show_reasoning
        print(f"[思考过程显示：{'开' if cfg.show_reasoning else '关'}]")
    else:
        print(f"未知命令：{command}，输入 /help 查看")
    return False


def cmd_chat(cfg: Config, args: argparse.Namespace, trace: Trace) -> int:
    printer = Printer(color=not args.no_color, show_reasoning=cfg.show_reasoning)
    client = LLMClient(cfg, notify=lambda msg: printer.note("↻ " + msg))
    history: list[dict[str, Any]] = []
    if cfg.system:
        history.append({"role": "system", "content": cfg.system})

    print(f"OmniAgent {__version__} · {cfg.api_root()}")
    try:
        print(f"模型：{client.model}")
    except Exception as exc:  # noqa: BLE001 - 连不上也不该拦住进入会话
        print(f"模型：未就绪（{exc}）")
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

        history.append({"role": "user", "content": line})
        trace.record("user", content=line)
        try:
            stream_reply(client, cfg, printer, history, trace)
        except KeyboardInterrupt:
            print("\n[已中断]")
            history.pop()
        except APIError as exc:
            print(f"\n[请求失败] {exc}")
            history.pop()
        except Exception as exc:  # noqa: BLE001
            print(f"\n[错误] {exc}")
            history.pop()
        print()


def cmd_run(cfg: Config, args: argparse.Namespace, trace: Trace) -> int:
    printer = Printer(color=not args.no_color, show_reasoning=cfg.show_reasoning)
    client = LLMClient(cfg, notify=lambda msg: printer.note("↻ " + msg))
    prompt = " ".join(args.prompt)

    history: list[dict[str, Any]] = []
    if cfg.system:
        history.append({"role": "system", "content": cfg.system})
    history.append({"role": "user", "content": prompt})
    trace.record("user", content=prompt)

    try:
        stream_reply(client, cfg, printer, history, trace)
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

    trace = Trace(enabled=cfg.trace)
    if args.cmd == "run":
        return cmd_run(cfg, args, trace)
    return cmd_chat(cfg, args, trace)


if __name__ == "__main__":
    sys.exit(main())
