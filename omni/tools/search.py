# SPDX-License-Identifier: MIT

"""用例检索工具：BM25 关键词召回，零第三方依赖。

用例库支持两种格式，放在工作区的 ``cases/`` 下（可用参数换目录）：

- ``*.md``：每个文件一条用例，首行标题算正文的一部分
- ``*.jsonl``：一行一条 ``{"id": ..., "title": ..., "body": ...}``

先用 BM25 把链路和指标跑通，之后可以换成向量召回——
``rank()`` 是唯一的排序入口，替换实现不影响工具契约。
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..registry import ToolContext, tool

MAX_CASES = 500
MAX_K = 20
SNIPPET = 140

_WORD = re.compile(r"[a-zA-Z0-9_]+")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")


@dataclass
class Case:
    id: str
    title: str
    body: str
    source: str


def tokenize(text: str) -> list[str]:
    """英文按词，中文按单字 + 相邻双字（不引 jieba，粗粒度但够召回）。"""
    text = text.lower()
    tokens = _WORD.findall(text)
    for run in _CJK_RUN.findall(text):
        chars = list(run)
        tokens.extend(chars)
        tokens.extend(a + b for a, b in zip(chars, chars[1:]))
    return tokens


def load_cases(base: Path) -> list[Case]:
    """读目录下的 md 与 jsonl，按 id 去重。"""
    cases: list[Case] = []
    seen: set[str] = set()

    def push(case: Case) -> None:
        if case.id in seen or not (case.title or case.body):
            return
        seen.add(case.id)
        cases.append(case)

    for path in sorted(base.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        title = next(
            (line.lstrip("# ").strip() for line in text.splitlines() if line.strip()),
            path.stem,
        )
        push(Case(id=path.relative_to(base).as_posix(), title=title, body=text, source=str(path)))

    for path in sorted(base.rglob("*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict):
                continue
            push(
                Case(
                    id=str(item.get("id") or f"{path.stem}#{number}"),
                    title=str(item.get("title") or ""),
                    body=str(item.get("body") or item.get("content") or ""),
                    source=path.name,
                )
            )

    return cases[:MAX_CASES]


class BM25:
    """经典 BM25（k1=1.5, b=0.75）。语料小，直接在内存里建索引。"""

    def __init__(self, cases: list[Case], k1: float = 1.5, b: float = 0.75) -> None:
        self.cases = cases
        self.k1 = k1
        self.b = b
        self.terms = [Counter(tokenize(f"{case.title} {case.body}")) for case in cases]
        self.lengths = [sum(counter.values()) for counter in self.terms]
        self.average = (sum(self.lengths) / len(cases)) if cases else 0.0

        document_freq: Counter[str] = Counter()
        for counter in self.terms:
            document_freq.update(counter.keys())
        total = len(cases)
        self.idf = {
            term: math.log(1 + (total - freq + 0.5) / (freq + 0.5))
            for term, freq in document_freq.items()
        }

    def search(self, query: str, k: int = 5) -> list[tuple[float, Case]]:
        tokens = tokenize(query)
        if not tokens or not self.cases:
            return []

        scored: list[tuple[float, int]] = []
        for index, counter in enumerate(self.terms):
            score = 0.0
            for term in tokens:
                freq = counter.get(term)
                if not freq:
                    continue
                norm = self.k1 * (
                    1 - self.b + self.b * self.lengths[index] / (self.average or 1.0)
                )
                score += self.idf.get(term, 0.0) * freq * (self.k1 + 1) / (freq + norm)
            if score > 0:
                scored.append((score, index))

        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [(score, self.cases[index]) for score, index in scored[:k]]


def rank(base: Path, query: str, k: int = 5) -> list[tuple[float, Case]]:
    """对外唯一的排序入口：换向量召回时只改这里。"""
    return BM25(load_cases(base)).search(query, k)


def _snippet(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= SNIPPET else flat[:SNIPPET] + "…"


@tool(
    "search_cases",
    "在工作区的用例库里检索历史测试用例（BM25 关键词召回），返回最相关的若干条",
    permission="read",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "查什么，比如「密码错误锁定」"},
            "k": {"type": "number", "description": "返回几条，默认 5，最多 20"},
            "dir": {"type": "string", "description": "用例库目录，默认 cases"},
        },
        "required": ["query"],
    },
)
def search_cases(args: dict[str, Any], ctx: ToolContext) -> str:
    query = str(args.get("query") or "").strip()
    if not query:
        return "错误：query 不能为空"

    try:
        k = int(args.get("k") or 5)
    except (TypeError, ValueError):
        k = 5
    k = max(1, min(k, MAX_K))

    relative = str(args.get("dir") or "cases")
    base = ctx.workspace.resolve(relative)
    if not base.is_dir():
        return f"错误：{relative} 不是目录（用例库放在工作区的 cases/ 下）"

    hits = rank(base, query, k)
    if not hits:
        return f"没有命中：{query}"

    lines = [f"命中 {len(hits)} 条（查询：{query}）"]
    for number, (score, case) in enumerate(hits, 1):
        lines.append(f"{number}. {case.id}  分数 {score:.2f}")
        lines.append(f"   标题：{case.title}")
        lines.append(f"   片段：{_snippet(case.body)}")
    return "\n".join(lines)
