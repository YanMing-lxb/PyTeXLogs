"""终端输出薄封装：调纯渲染器，再选 sink 落地。

渲染分组、折行、截断、配色标记在 :mod:`pytexlogs.display.renderer`；本模块只负责
把 :class:`RenderSummary` 分派到 Console / Plain / Logger 终端。控制台由调用方
显式注入，或由 :mod:`pytexlogs.display.sinks` 按策略当场创建，模块内不保留全局
可变控制台。
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import IO, Any

from ..core.models import LogEntry
from . import formatter as _formatter
from .formatter import _display_path, _footer_text, _t
from .model import RenderSummary
from .renderer import render_summary
from .sinks import ColorPolicy, dispatch

logger = logging.getLogger(__name__)


def log_editor_jumps(entries: list[LogEntry], logger: logging.Logger | None = None, level: int = logging.INFO) -> None:
    logger = logger or logging.getLogger("pytexlogs")
    sorted_entries = sorted(entries, key=lambda e: (e.level.value, e.file, e.line))
    for e in sorted_entries:
        pathname = _display_path(str(e.file or ""), str(Path.cwd()))
        msg = f"{pathname}:{e.line}: {e.text}"
        logger.log(level, msg)


def format_footer(has_errors: bool = False, *, language: str | None = None) -> str:
    """统一的「下一步」页脚：只给动作，不重复计数。

    language: 仅本次调用临时覆盖语言（zh/en），返回前恢复；``None`` 沿用
    当前上下文（``set_summary_language``）。
    """
    if language is None:
        return _t("下一步：") + _footer_text(has_errors)
    lang_token = _formatter._LANG.set(language.lower())
    tfn_token = _formatter._TRANSLATE_FN.set(None)
    try:
        return _t("下一步：") + _footer_text(has_errors)
    finally:
        _formatter._LANG.reset(lang_token)
        _formatter._TRANSLATE_FN.reset(tfn_token)


def print_summary(
    records: Any,
    *,
    console: Any = None,
    policy: ColorPolicy = ColorPolicy.AUTO,
    sink: str = "auto",
    stream: IO[str] | None = None,
    use_logger: bool = False,
    **options: Any,
) -> RenderSummary:
    """渲染摘要并按 sink 落地，返回 :class:`RenderSummary`。

    Args:
        console: 调用方注入的 rich Console；``sink="console"`` 时使用，库不替换
            任何全局。
        policy: 颜色策略（AUTO / ALWAYS / NEVER）。
        sink: ``auto`` / ``console`` / ``plain`` / ``logger``。
        stream: ``plain`` sink 写入的文本流；不传则只收集到摘要对象。
        use_logger: 兼容旧调用方：为 True 时等价于 ``sink="logger"``。
        options: 透传给 :func:`render_summary` 的展示选项（宽度、max_entries、
            hints、refs、jobname 等）。
    """
    if sink == "auto":
        if use_logger:
            sink = "logger"
        elif stream is not None:
            sink = "plain"

    summary = render_summary(records, **options)
    dispatch(summary, sink=sink, console=console, policy=policy, stream=stream)
    return summary


def format_summary_plain(summary: RenderSummary) -> str:
    """拼接摘要全部行的纯文本（剥色后）。"""
    return "\n".join(line.plain for line in summary.lines)


def format_summary_markup(summary: RenderSummary) -> str:
    """拼接摘要全部行的 rich markup 源串。"""
    return "\n".join(line.markup for line in summary.lines)


def format_summary_ansi(summary: RenderSummary, *, color: bool = True) -> str:
    """拼接摘要为带 ANSI 转义色的字符串。

    经可选依赖 rich 在内存 Console 把每行 markup 渲染成 ANSI（标准 8 色），
    不打印、不碰全局控制台。``color=False`` 或 rich 不可用时退回纯文本
    （等同 :func:`format_summary_plain`），保证无 rich 环境仍能拿到可读结果。
    """
    if not color:
        return format_summary_plain(summary)

    try:
        from rich.console import Console
    except Exception as exc:  # noqa: BLE001 — rich 为可选依赖，任何导入失败都降级
        logger.debug("rich unavailable for ANSI render, fallback to plain: %s", exc)
        return format_summary_plain(summary)

    buf = io.StringIO()
    width = summary.meta.width if summary.meta else None
    console = Console(
        file=buf,
        force_terminal=True,
        markup=True,
        highlight=False,
        legacy_windows=False,
        width=width,
        color_system="standard",
    )
    for line in summary.lines:
        console.print(line.markup)
    return buf.getvalue().rstrip("\n")
