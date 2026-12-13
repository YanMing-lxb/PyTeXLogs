"""消费边界契约：单一 ``LogEntry`` 贯穿解析→编排→报告→渲染，结构化字段不得丢失。"""

from __future__ import annotations

from pathlib import Path

from pytexlogs import hint_for_entry
from pytexlogs.core.models import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ToolResult,
    ToolResultReport,
)
from pytexlogs.parsers.latex import LatexLogParser

FIXTURE = Path(__file__).parent / "fixtures" / "latex_real" / "overfull_undefined.log"


def _parsed() -> ParsedLog:
    return LatexLogParser(root_file="main.tex").parse(FIXTURE.read_text(encoding="utf-8"))


def test_hint_for_entry_prefers_parsed_rule_id() -> None:
    entry = next(item for item in _parsed().entries if item.rule_id == "overfull_hbox")
    hint = hint_for_entry(entry, jobname="main")
    assert hint is not None
    assert hint.rule_id == "overfull_hbox"


def test_folded_report_preserves_structured_fields() -> None:
    parsed = _parsed()
    report = ToolResultReport._from_parsed_log(parsed)
    for original, kept in zip(parsed.entries, report.entries, strict=True):
        assert kept.rule_id == original.rule_id
        assert kept.line_end == original.line_end
        assert kept.page == original.page
        assert kept.metrics == original.metrics
        assert kept.context == original.context


def test_from_parsed_log_uses_structural_rule_id_before_hints() -> None:
    """手工/缓存条目也应保留 overfull_hbox，而不是退化成泛化 log_hint。"""
    parsed = ParsedLog(
        entries=[
            LogEntry(
                level=LogLevel.WARNING,
                file="main.tex",
                line=10,
                text="Overfull \\hbox (12.5pt too wide) in paragraph at lines 10--12",
            )
        ],
        tool_name="latex",
        category="compile",
    )
    report = ToolResultReport._from_parsed_log(parsed)
    assert report.entries[0].rule_id == "overfull_hbox"


def test_tool_result_fold_fills_missing_rule_id() -> None:
    result = ToolResult(
        tool_name="latex",
        category="compile",
        entries=[
            LogEntry(
                level=LogLevel.ERROR,
                file="main.tex",
                line=5,
                text="! Undefined control sequence.",
            )
        ],
    )
    report = ToolResultReport._from_tool_result(result)
    assert report.entries[0].rule_id == "undefined_control"


def test_engine_entry_conversion_fills_missing_rule_id() -> None:
    """engine 的条目转换点同样在出报告前预填 rule_id（结构化优先、hints 回退）。"""
    from pytexlogs.core.engine import _entry_to_report

    entry = LogEntry(
        level=LogLevel.ERROR,
        file="main.tex",
        line=5,
        text="! Undefined control sequence.",
    )
    report_entry = _entry_to_report(entry, tool_name="latex")
    assert report_entry.rule_id == "undefined_control"

    # 已有 rule_id 时不被覆盖；转换点返回的仍是同一对象。
    existing = LogEntry(level=LogLevel.WARNING, file="a.tex", line=1, text="x", rule_id="keep_me")
    again = _entry_to_report(existing, tool_name="latex")
    assert again is existing
    assert again.rule_id == "keep_me"


def test_tool_result_to_parsed_log_preserves_filtered_entries() -> None:
    parsed = _parsed()
    report = ToolResultReport._from_parsed_log(parsed)
    warnings = [entry for entry in report.entries if entry.level == LogLevel.WARNING]
    filtered = report.to_parsed_log(entries=warnings)
    assert len(filtered.entries) == len(warnings)
    assert all(entry.rule_id for entry in filtered.entries)
    assert filtered.tool_name == report.tool_name
    assert filtered.category == report.category


def test_parsed_log_round_trip_preserves_structured_fields() -> None:
    parsed = _parsed()
    report = ToolResultReport._from_parsed_log(parsed)
    warnings = [entry for entry in report.entries if entry.level == LogLevel.WARNING]
    restored = report.to_parsed_log(entries=warnings)

    for original, back in zip(warnings, restored.entries, strict=True):
        assert back.rule_id == original.rule_id
        assert back.line_end == original.line_end
        assert back.page == original.page
        assert back.metrics == original.metrics
        assert back.context == original.context
