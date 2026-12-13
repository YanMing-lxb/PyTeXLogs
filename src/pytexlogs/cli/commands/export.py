"""``pytexlogs export``：导出 text/json 报告，不做 CI 门禁退出码。"""

from __future__ import annotations

from typing import Any

from ._report import render_and_emit

__all__ = ["run"]


def run(args: Any, lang: str, raw_argv: list[str]) -> int:
    return render_and_emit(args, lang, raw_argv)
