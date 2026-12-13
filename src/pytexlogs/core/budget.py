"""CI 预算评估（纯领域函数）。

只评估「超没超预算」，返回结构化违规记录；**不打印、不返回退出码、不做本地化**。
是否据此返回失败由调用方（CLI / MK）自己决定。阈值非法抛 :class:`ValueError`，
由 CLI 边界捕获后转成可读用法错误。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .hints import rule_id_for_entry_text

__all__ = ["BudgetViolation", "evaluate_budget"]


@dataclass(frozen=True, slots=True)
class BudgetViolation:
    """一条超预算记录。

    ``kind``：``warnings``（WARNING 总数）/ ``non_error``（非 ERROR 总数）/
    ``rule``（单条规则命中数）。``rule`` 仅在 ``kind == "rule"`` 时有值。
    """

    kind: str
    rule: str | None
    actual: int
    limit: int


def _entry_level(entry: Any) -> str:
    level = getattr(entry, "level", "")
    return getattr(level, "value", level)


def _rule_id_for_entry(entry: Any) -> str | None:
    rule = getattr(entry, "rule_id", None)
    if rule:
        return rule
    # 旧报告/手工构造的条目可能没有 rule_id；统一由 hints 的结构化优先回退补齐，
    # 避免 --max-rule 静默漏检。
    return rule_id_for_entry_text(
        getattr(entry, "text", "") or "",
        getattr(entry, "error_pos_text", "") or "",
        getattr(entry, "tool_name", "") or "",
    )


def evaluate_budget(
    results: Sequence[Any],
    *,
    max_warnings: int | None = None,
    max_rule_specs: Sequence[str] = (),
    max_non_error: int | None = None,
) -> list[BudgetViolation]:
    """按 ignore 之后的条目评估 CI 预算；返回超限记录（空表示通过）。

    规格形如 ``"overfull_hbox=0"``：分隔符缺失、规则名为空、上限非整数或为负，
    都抛 :class:`ValueError`。
    """
    violations: list[BudgetViolation] = []

    if max_warnings is not None:
        if max_warnings < 0:
            raise ValueError("--max-warnings 必须是非负整数")
        warning_count = sum(len(result.warnings) for result in results)
        if warning_count > max_warnings:
            violations.append(BudgetViolation("warnings", None, warning_count, max_warnings))

    if max_non_error is not None:
        if max_non_error < 0:
            raise ValueError("--max-non-error 必须是非负整数")
        non_error_count = sum(1 for result in results for entry in result.entries if _entry_level(entry) != "error")
        if non_error_count > max_non_error:
            violations.append(BudgetViolation("non_error", None, non_error_count, max_non_error))

    counts: dict[str, int] = {}
    for result in results:
        for entry in result.entries:
            rule = _rule_id_for_entry(entry)
            if rule:
                counts[rule] = counts.get(rule, 0) + 1

    for spec in max_rule_specs:
        rule, sep, raw_limit = str(spec).partition("=")
        if not sep or not rule:
            raise ValueError(f"--max-rule 需要 RULE=N 形式，收到 {spec!r}")
        try:
            limit = int(raw_limit)
        except ValueError as exc:
            raise ValueError(f"--max-rule {rule} 的上限必须是整数") from exc
        if limit < 0:
            raise ValueError(f"--max-rule {rule} 的上限必须是非负整数")
        actual = counts.get(rule, 0)
        if actual > limit:
            violations.append(BudgetViolation("rule", rule, actual, limit))

    return violations
