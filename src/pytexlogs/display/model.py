"""渲染模型：纯数据结构，不 import rich、不触碰任何输出目的地。

渲染器（:mod:`pytexlogs.display.renderer`）把分组、折行、截断、配色标记全部
算成这里的 :class:`RenderLine`；输出终端（sink）只负责把它落到 Console / 流 /
logger。测试可以直接逐行断言 ``plain`` 与 ``markup``，不必捕获 stdout。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class LineKind(StrEnum):
    """摘要行的语义类别；供 sink 分组、过滤与测试断言使用。"""

    TITLE = "title"
    GROUP = "group"
    ENTRY = "entry"
    HINT = "hint"
    REFS = "refs"
    FOOTER = "footer"
    HEADER = "header"
    SEPARATOR = "separator"
    NOTICE = "notice"


@dataclass(slots=True)
class RenderLine:
    """一条已渲染摘要行：markup 源串与剥色纯文本成对保存。"""

    markup: str
    plain: str
    kind: LineKind
    #: 等级标识（error/warning/info/...）；非等级行为为 None。
    level: str | None = None


@dataclass(slots=True)
class SummaryMeta:
    """本次渲染的上下文元数据：不入正文，供嵌入方做回归快照或二次排版。"""

    jobname: str | None
    root_file: str | None
    width: int
    language: str
    cwd: str


@dataclass(slots=True)
class RenderSummary:
    """纯渲染产物：行列表 + 等级计数 + 上下文元数据。"""

    lines: list[RenderLine] = field(default_factory=list)
    #: level → 条数；另含 ``total`` 键。
    counts: dict[str, int] = field(default_factory=dict)
    meta: SummaryMeta | None = None
