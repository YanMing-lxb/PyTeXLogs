"""输出终端：把 :class:`RenderSummary` 落到 Console / 字符串流 / logger。

本层不做分组、折行或配色标记，只消费渲染器产出的 :class:`RenderLine`。
控制台只有两个来源：调用方显式注入，或 :func:`build_default_console` 按颜色策略
当场创建；不缓存到模块全局，嵌入方传入自己的 Console 不会触碰任何私有结构。
"""

from __future__ import annotations

import logging
import os
import sys
from enum import StrEnum
from typing import IO, Any

from ..core.level_meta import LEVEL_DISPLAY
from .model import RenderLine, RenderSummary

logger = logging.getLogger("pytexlogs")


class ColorPolicy(StrEnum):
    """终端颜色策略：自动探测 / 强制上色 / 强制纯文本。"""

    AUTO = "auto"
    ALWAYS = "always"
    NEVER = "never"


def _auto_allows_color() -> bool:
    """AUTO 策略下是否上色：NO_COLOR / FORCE_COLOR / TERM=dumb / TTY 统一在此判定。"""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR") not in (None, "", "0"):
        return True
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    try:
        return sys.stdout.isatty()
    except AttributeError, ValueError:
        return False


class ConsoleSink:
    """把 ``RenderLine.markup`` 打到注入的 rich Console。"""

    def __init__(self, console: Any) -> None:
        self._console = console

    def emit(self, line: RenderLine) -> None:
        if line.markup:
            self._console.print(line.markup)
        else:
            self._console.print()


class PlainSink:
    """把 ``RenderLine.plain`` 写到字符串流；无流时回退写到标准输出并留存内存列表。"""

    def __init__(self, stream: IO[str] | None = None) -> None:
        self._stream = stream if stream is not None else sys.stdout
        self._lines: list[str] = []

    def emit(self, line: RenderLine) -> None:
        self._lines.append(line.plain)
        self._stream.write(line.plain)
        if not line.plain.endswith("\n"):
            self._stream.write("\n")

    def text(self) -> str:
        """拼接已收集的纯文本行。"""
        return "\n".join(self._lines)


class LoggerSink:
    """按等级写 Python logging；提示类统一走 info，避免误记成 warning。"""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or logging.getLogger("pytexlogs")

    def emit(self, line: RenderLine) -> None:
        if not line.plain:
            return
        level_meta = LEVEL_DISPLAY.get(line.level or "")
        level = level_meta.logger_level if level_meta else "info"
        getattr(self._logger, level)(line.plain)


def _build_rich_console(*, width: int | None, force_terminal: bool) -> Any:
    from rich.console import Console

    return Console(
        highlight=False,
        markup=True,
        soft_wrap=False,
        # Windows 11 / Windows Terminal 支持 ANSI；rich 默认按 legacy Windows
        # 控制台处理会直接剥掉颜色，必须显式关闭。
        legacy_windows=False,
        width=width,
        force_terminal=force_terminal,
    )


def build_default_console(
    policy: ColorPolicy = ColorPolicy.AUTO,
    *,
    width: int | None = None,
    file: IO[str] | None = None,
) -> ConsoleSink | PlainSink:
    """按颜色策略 + 环境变量 + TTY 状态创建输出 sink；rich 缺失时回退 PlainSink。

    不在模块导入时急切 import rich：只跑解析/导出、不打印摘要的调用方不应为
    可选依赖付出启动开销。创建结果不缓存，并发/重复调用互不串台。
    """
    if policy is ColorPolicy.NEVER:
        return PlainSink(file)

    allows_color = policy is ColorPolicy.ALWAYS or (policy is ColorPolicy.AUTO and _auto_allows_color())
    if not allows_color:
        return PlainSink(file)

    try:
        console = _build_rich_console(width=width, force_terminal=policy is ColorPolicy.ALWAYS)
    except Exception as exc:
        logger.debug("rich console build failed after %s, fallback to plain: %s", type(exc).__name__, exc)
        return PlainSink(file)
    return ConsoleSink(console)


def dispatch(summary: RenderSummary, *, sink: str, console: Any, policy: ColorPolicy, stream: IO[str] | None) -> None:
    """按 sink 选择把摘要行落地到对应终端。"""
    if sink == "logger":
        target: Any = LoggerSink()
    elif sink == "plain":
        target = PlainSink(stream)
    elif sink == "console":
        target = (
            ConsoleSink(console)
            if console is not None
            else build_default_console(policy, width=summary.meta.width if summary.meta else None, file=stream)
        )
    else:
        target = build_default_console(policy, width=summary.meta.width if summary.meta else None, file=stream)

    for line in summary.lines:
        target.emit(line)
