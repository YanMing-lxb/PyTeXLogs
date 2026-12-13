"""check / summary / export 共享的「管线 → 渲染 → 写出」编排（无门禁退出码）。"""

from __future__ import annotations

from typing import Any

from .._pipeline import prepare
from .._summary import emit, render_json, render_text

__all__ = ["render_and_emit"]


def render_and_emit(args: Any, lang: str, raw_argv: list[str]) -> int:
    """跑管线并按 ``fmt`` 渲染写出；summary/export 恒返回 0。"""
    prepared = prepare(args, lang, raw_argv)
    fmt = getattr(args, "fmt", "text")
    if fmt == "json":
        output_text = render_json(prepared, args, lang)
        emit(output_text, getattr(args, "output", None), False)
    else:
        rendered = render_text(prepared, args, lang)
        emit(rendered.output_text, getattr(args, "output", None), rendered.printed_color)
    return 0
