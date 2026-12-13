"""PyTeXLogs 显示子包：渲染模型、纯渲染器与输出终端分离。"""

from .formatter import (
    CATEGORY_LABEL,
    CATEGORY_ORDER,
    IMPORTANCE_LABEL,
    LEVEL_DISPLAY,
    LEVEL_LABEL,
    LEVEL_NAME,
    LEVEL_ORDER,
    set_summary_language,
)
from .model import LineKind, RenderLine, RenderSummary
from .printer import (
    format_diagnostic_notice,
    format_footer,
    format_summary_ansi,
    format_summary_markup,
    format_summary_plain,
    print_summary,
    render_diagnostic_notice,
)
from .renderer import render_summary
from .sinks import ColorPolicy, ConsoleSink, LoggerSink, PlainSink, build_default_console

__all__ = [
    "CATEGORY_LABEL",
    "CATEGORY_ORDER",
    "IMPORTANCE_LABEL",
    "LEVEL_DISPLAY",
    "LEVEL_LABEL",
    "LEVEL_NAME",
    "LEVEL_ORDER",
    "ColorPolicy",
    "ConsoleSink",
    "LineKind",
    "LoggerSink",
    "PlainSink",
    "RenderLine",
    "RenderSummary",
    "build_default_console",
    "format_diagnostic_notice",
    "format_footer",
    "format_summary_ansi",
    "format_summary_markup",
    "format_summary_plain",
    "print_summary",
    "render_diagnostic_notice",
    "render_summary",
    "set_summary_language",
]
