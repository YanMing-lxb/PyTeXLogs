"""``pytexlogs check``：收集、过滤、渲染，并按 CI 预算/门禁决定退出码。"""

from __future__ import annotations

import logging
import sys
from typing import Any

from pytexlogs.core.budget import evaluate_budget

from .._adapters import has_errors, has_warnings
from .._pipeline import Prepared, prepare
from .._summary import emit, render_json, render_text
from ..views import _msg

logger = logging.getLogger("pytexlogs.cli")

__all__ = ["run"]


def _budget_messages(prepared: Prepared, args: Any, lang: str) -> list[str]:
    """把 core 评估出的违规记录转成本地化文案；规格非法由 :func:`evaluate_budget` 抛 ValueError。"""
    violations = evaluate_budget(
        prepared.results,
        max_warnings=getattr(args, "max_warnings", None),
        max_rule_specs=getattr(args, "max_rule", ()) or (),
        max_non_error=getattr(args, "max_non_error", None),
    )
    messages: list[str] = []
    for violation in violations:
        if violation.kind == "warnings":
            messages.append(_msg("budget_warnings", lang, count=str(violation.actual), limit=str(violation.limit)))
        elif violation.kind == "non_error":
            messages.append(_msg("budget_non_error", lang, count=str(violation.actual), limit=str(violation.limit)))
        else:
            messages.append(
                _msg(
                    "budget_rule",
                    lang,
                    rule=violation.rule or "",
                    count=str(violation.actual),
                    limit=str(violation.limit),
                )
            )
    return messages


def run(args: Any, lang: str, raw_argv: list[str]) -> int:
    """执行 ``check`` 子命令；返回 0/1/2。"""
    prepared = prepare(args, lang, raw_argv)

    fmt = getattr(args, "fmt", "text")
    if fmt == "json":
        output_text = render_json(prepared, args, lang)
        emit(output_text, getattr(args, "output", None), False)
    else:
        rendered = render_text(prepared, args, lang)
        emit(rendered.output_text, getattr(args, "output", None), rendered.printed_color)

    # 解析器崩溃默认只影响输出、不影响退出码（0.6.4 契约）；
    # CI 需要把“解析失败”也当失败时显式打开 --fail-on-parse-error。
    if getattr(args, "fail_on_missing_input", False) and prepared.missing_inputs:
        return 1
    if getattr(args, "fail_on_fls_missing", False) and (prepared.fls_inputs or prepared.fls_outputs):
        return 1
    if getattr(args, "fail_on_parse_error", False) and any(r.parse_exception for r in prepared.results):
        return 1
    if getattr(args, "fail_on_no_output", False) and prepared.build_outcome in {"fatal", "truncated", "no_output"}:
        return 1

    try:
        budget_messages = _budget_messages(prepared, args, lang)
    except ValueError as exc:
        print(_msg("invalid_argument", lang, msg=str(exc)), file=sys.stderr)
        return 2
    if budget_messages:
        for message in budget_messages:
            print(message, file=sys.stderr)
        return 1

    fail_on = getattr(args, "fail_on", "error")
    if fail_on == "warning":
        return 1 if (has_errors(prepared.results) or has_warnings(prepared.results)) else 0
    return 1 if has_errors(prepared.results) else 0
