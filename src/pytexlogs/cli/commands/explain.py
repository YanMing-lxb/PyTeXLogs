"""``pytexlogs explain``：按提示文本检索内置建议并输出修复命令。"""

from __future__ import annotations

import sys
from typing import Any

from pytexlogs.core.hints import hint_for_text

from ..views import _msg

__all__ = ["run"]


def run(args: Any, lang: str) -> int:
    """执行 ``explain`` 子命令；返回 0/1/2。"""
    text = " ".join(getattr(args, "text", []) or [])
    if not text:
        print(_msg("explain_empty", lang), file=sys.stderr)
        return 2

    hint = hint_for_text(
        text,
        jobname=getattr(args, "jobname", None),
        root_file=str(args.root_file) if getattr(args, "root_file", None) else None,
        language=lang,
        tool_name=getattr(args, "tool", None),
    )
    if hint is None:
        print(_msg("explain_none", lang), file=sys.stderr)
        return 1
    print(hint.text)
    for cmd in hint.commands:
        print(f"  $ {cmd}")
    return 0
