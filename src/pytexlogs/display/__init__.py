"""PyTeXLogs 显示子包：渲染模型、纯渲染器与输出终端分离。"""

from .formatter import (
    CATEGORY_LABEL,
    CATEGORY_ORDER,
    IMPORTANCE_LABEL,
    format_editor_jumps,
    set_summary_language,
)
from .model import LineKind, RenderLine, RenderSummary
from .printer import (
    format_footer,
    format_summary_ansi,
    format_summary_markup,
    format_summary_plain,
    log_editor_jumps,
    print_summary,
)
from .renderer import render_summary
from .sinks import ColorPolicy, ConsoleSink, LoggerSink, PlainSink, build_default_console

__all__ = [
    "CATEGORY_LABEL",
    "CATEGORY_ORDER",
    "IMPORTANCE_LABEL",
    "ColorPolicy",
    "ConsoleSink",
    "LineKind",
    "LoggerSink",
    "PlainSink",
    "RenderLine",
    "RenderSummary",
    "build_default_console",
    "format_editor_jumps",
    "format_footer",
    "format_summary_ansi",
    "format_summary_markup",
    "format_summary_plain",
    "log_editor_jumps",
    "print_summary",
    "render_summary",
    "set_summary_language",
]
