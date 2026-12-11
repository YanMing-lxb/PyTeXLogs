"""``pytexlogs diff``：比较两份 ``--write-report`` 产物。

按「规则 + 文件」聚合，而不是按整段文本：文案或行号变化不应把同一个问题
判成“已修复 + 新增”。输出分为新增（added）、修复（fixed）、持续（persisting）
三组，供写作期与 CI 盯回归。
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import ReportEntry
from ..core.report import load_baseline_report

_DIFF_MSG: dict[str, dict[str, str]] = {
    "zh": {
        "summary": "新增 {added} / 修复 {fixed} / 持续 {persisting}（新增 ERROR：{added_errors}）",
        "added": "新增",
        "fixed": "修复",
        "persisting": "持续",
        "report_missing": "报告不存在：{path}",
        "report_invalid": "报告格式不可用：{msg}",
        "report_degraded": "提示：{path} 是 export 列表格式（没有 rule_id），只能按文本匹配比对；要按规则比对请用 --write-report 生成的完整报告",
        "outcome_changed": "构建结局：{old} → {new}（{trend}）",
        "trend_worse": "退化",
        "trend_better": "改善",
        "failed_steps_added": "新增失败步骤：{steps}",
    },
    "en": {
        "summary": "added {added} / fixed {fixed} / persisting {persisting} (new errors: {added_errors})",
        "added": "Added",
        "fixed": "Fixed",
        "persisting": "Persisting",
        "report_missing": "Report not found: {path}",
        "report_invalid": "Unsupported report: {msg}",
        "report_degraded": "note: {path} is an export list without rule_id, so entries can only be compared by text; use the full report from --write-report to compare by rule",
        "outcome_changed": "build outcome: {old} -> {new} ({trend})",
        "trend_worse": "regressed",
        "trend_better": "improved",
        "failed_steps_added": "new failed steps: {steps}",
    },
}

#: 构建结局的严重度顺序；越大越差。``unknown`` 只用于旧报告，不能当成退化。
_OUTCOME_RANK: dict[str, int] = {"unknown": 0, "ok": 1, "no_output": 2, "truncated": 3, "fatal": 4}


def _t(key: str, lang: str | None = None, **fields: str) -> str:
    table = _DIFF_MSG.get((lang or "zh").lower(), _DIFF_MSG["zh"])
    return table[key].format(**fields)


@dataclass
class DiffResult:
    added: list[ReportEntry] = field(default_factory=list)
    fixed: list[ReportEntry] = field(default_factory=list)
    persisting: list[ReportEntry] = field(default_factory=list)
    old_outcome: str = "unknown"
    new_outcome: str = "unknown"
    old_failed_steps: list[str] = field(default_factory=list)
    new_failed_steps: list[str] = field(default_factory=list)

    @property
    def failed_steps_added(self) -> list[str]:
        return sorted(set(self.new_failed_steps) - set(self.old_failed_steps))

    @property
    def outcome_regressed(self) -> bool:
        if self.old_outcome == "unknown" or self.new_outcome == "unknown":
            return False
        return _OUTCOME_RANK.get(self.new_outcome, 0) > _OUTCOME_RANK.get(self.old_outcome, 0)

    @property
    def added_errors(self) -> int:
        return sum(1 for entry in self.added if entry.level == "error")

    @property
    def regressed(self) -> bool:
        return bool(self.added_errors or self.outcome_regressed or self.failed_steps_added)

    def to_dict(self) -> dict[str, Any]:
        def _entries(items: list[ReportEntry]) -> list[dict[str, Any]]:
            return [
                {
                    "level": entry.level,
                    "file": entry.file,
                    "line": entry.line,
                    "rule_id": entry.rule_id or "",
                    "text": entry.text,
                }
                for entry in items
            ]

        return {
            "summary": {
                "added": len(self.added),
                "fixed": len(self.fixed),
                "persisting": len(self.persisting),
                "added_errors": self.added_errors,
                "outcome_old": self.old_outcome,
                "outcome_new": self.new_outcome,
                "outcome_regressed": self.outcome_regressed,
                "failed_steps_added": self.failed_steps_added,
            },
            "added": _entries(self.added),
            "fixed": _entries(self.fixed),
            "persisting": _entries(self.persisting),
        }


def _entry_keys(entry: ReportEntry) -> tuple[tuple[str, str], ...]:
    """同一问题可能因规则 ID 升级而改变键；规则键与文本键同时参与匹配。

    键内纳入等级：同一规则/文案从 warning 升级为 error 不能算“持续”，
    否则等级退化会被 diff 静默吞掉。
    """
    file_part = entry.file or ""
    level_part = entry.level or ""
    keys: list[tuple[str, str]] = []
    if entry.rule_id:
        keys.append((file_part, f"rule:{entry.rule_id}:{level_part}"))
    normalized = " ".join((entry.text or "").split())
    if normalized:
        keys.append((file_part, f"text:{normalized}:{level_part}"))
    return tuple(keys)


def _entry_identity(entry: ReportEntry) -> tuple[str, str, int, str, str]:
    return (
        entry.file or "",
        entry.level,
        entry.line or 0,
        " ".join((entry.text or "").split()),
        entry.rule_id or "",
    )


def _collect(report: Any) -> list[ReportEntry]:
    unique: dict[tuple[str, str, int, str, str], ReportEntry] = {}
    for tool_result in report.tool_results:
        for entry in tool_result.entries:
            unique.setdefault(_entry_identity(entry), entry)
    return list(unique.values())


def diff_reports(
    old_path: str | Path,
    new_path: str | Path,
    *,
    on_degraded: Callable[[str], None] | None = None,
) -> DiffResult:
    """读取两份报告并返回 added/fixed/persisting 与构建事实。

    ``on_degraded`` 透传给 :func:`load_baseline_report`：某一侧是 export 列表
    形状（无 ``rule_id``）时会回调，调用方据此提示“这里只能按文本比对”。
    """
    old_report = load_baseline_report(old_path, on_degraded=on_degraded)
    new_report = load_baseline_report(new_path, on_degraded=on_degraded)
    old_entries = _collect(old_report)
    new_entries = _collect(new_report)

    old_keys = {key for entry in old_entries for key in _entry_keys(entry)}
    new_keys = {key for entry in new_entries for key in _entry_keys(entry)}

    added = [entry for entry in new_entries if not any(key in old_keys for key in _entry_keys(entry))]
    fixed = [entry for entry in old_entries if not any(key in new_keys for key in _entry_keys(entry))]
    persisting = [entry for entry in new_entries if any(key in old_keys for key in _entry_keys(entry))]

    return DiffResult(
        added=added,
        fixed=fixed,
        persisting=persisting,
        old_outcome=old_report.pipeline.outcome,
        new_outcome=new_report.pipeline.outcome,
        old_failed_steps=list(old_report.pipeline.failed_steps),
        new_failed_steps=list(new_report.pipeline.failed_steps),
    )


def _format_text(result: DiffResult, lang: str | None = None) -> str:
    summary = result.to_dict()["summary"]
    lines = [
        _t(
            "summary",
            lang,
            added=str(summary["added"]),
            fixed=str(summary["fixed"]),
            persisting=str(summary["persisting"]),
            added_errors=str(summary["added_errors"]),
        )
    ]

    def _block(title_key: str, entries: list[ReportEntry], symbol: str) -> None:
        if not entries:
            return
        lines.append("")
        lines.append(f"{_t(title_key, lang)}:")
        for entry in entries:
            location = f"{entry.file or '?'}:{entry.line or '?'}"
            rule = f" [{entry.rule_id}]" if entry.rule_id else ""
            lines.append(f"  {symbol} ({entry.level}) {location}{rule} {entry.text}")

    _block("added", result.added, "+")
    _block("fixed", result.fixed, "-")
    _block("persisting", result.persisting, "=")

    if result.old_outcome != result.new_outcome and "unknown" not in (result.old_outcome, result.new_outcome):
        trend = _t("trend_worse" if result.outcome_regressed else "trend_better", lang)
        lines.append("")
        lines.append(
            _t(
                "outcome_changed",
                lang,
                old=result.old_outcome,
                new=result.new_outcome,
                trend=trend,
            )
        )
    if result.failed_steps_added:
        lines.append(_t("failed_steps_added", lang, steps=", ".join(result.failed_steps_added)))
    return "\n".join(lines)


def run_diff(args: Any, lang: str | None = None) -> int:
    """执行 ``diff`` 子命令；返回 0/1/2。"""
    degraded: list[str] = []
    try:
        result = diff_reports(args.old, args.new, on_degraded=degraded.append)
    except FileNotFoundError as exc:
        print(_t("report_missing", lang, path=str(exc.filename)), file=sys.stderr)
        return 2
    except (ValueError, OSError, TypeError) as exc:
        # TypeError 来自顶层不是 JSON object（数组/标量）；与格式错误一样降级为用法错误。
        print(_t("report_invalid", lang, msg=str(exc)), file=sys.stderr)
        return 2

    for path in degraded:
        print(_t("report_degraded", lang, path=path), file=sys.stderr)
    if degraded and getattr(args, "strict_baseline", False):
        return 2

    if args.format == "json":
        output = json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
    else:
        output = _format_text(result, lang)

    if args.output is not None:
        Path(args.output).write_text(output + "\n", encoding="utf-8")
    else:
        sys.stdout.write(output + "\n")

    if getattr(args, "fail_on_regression", False) and result.regressed:
        return 1
    return 0
