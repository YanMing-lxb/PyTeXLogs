"""摘要语言上下文：按线程/上下文隔离的语言与可插拔翻译函数。

纯语言层，不含任何文案对照表；文案翻译仍在 ``display.formatter``。
两个并发上下文各自渲染中/英文摘要时不会互相串台。
"""

from __future__ import annotations

import contextvars
from collections.abc import Callable

#: 自定义翻译函数（如 ``gettext.gettext``），输入 str 返回 str；未注入时用内置对照表。
_TRANSLATE_FN: contextvars.ContextVar[Callable[[str], str] | None] = contextvars.ContextVar(
    "pytexlogs_translate_fn",
    default=None,
)

#: 当前上下文语言：``zh`` | ``en``，默认 ``zh``。
_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("pytexlogs_lang", default="zh")


def set_summary_language(lang: str, /, *, translate_fn: Callable[[str], str] | None = None) -> None:
    """设置当前上下文的摘要语言与可插拔翻译函数。

    lang: "zh" | "en"（默认 "zh"）；当 translate_fn 未注入时，用内置中英对照表。
    translate_fn: 自定义翻译函数，输入 str 返回 str，供外部注入。
    """
    _LANG.set(lang.lower())
    _TRANSLATE_FN.set(translate_fn)
