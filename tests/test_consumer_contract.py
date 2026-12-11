"""消费边界契约：PyTeXMK 不应再手写 LogEntry 重建或丢失结构化字段。"""

from __future__ import annotations

from pathlib import Path

from pytexlogs import hint_for_entry
from pytexlogs.core.models import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ParsedPipelineReport,
    ReportEntry,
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


def test_report_entry_round_trip_preserves_structured_fields() -> None:
    entry = next(item for item in _parsed().entries if item.rule_id == "overfull_hbox")
    report_entry = ReportEntry.from_log_entry(entry)
    restored = report_entry.to_log_entry()
    assert restored.rule_id == entry.rule_id
    assert restored.line_end == entry.line_end
    assert restored.page == entry.page
    assert restored.metrics == entry.metrics
    assert restored.context == entry.context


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
    report = ToolResultReport.from_parsed_log(parsed)
    assert report.entries[0].rule_id == "overfull_hbox"


def test_tool_result_to_report_fills_missing_rule_id() -> None:
    """ToolResult.to_report() 与 from_parsed_log 一样，必须补齐稳定规则 ID。"""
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
    report = result.to_report()
    assert report.entries[0].rule_id == "undefined_control"


def test_tool_result_to_parsed_log_preserves_filtered_entries() -> None:
    parsed = _parsed()
    report = ToolResultReport.from_parsed_log(parsed)
    warnings = [entry for entry in report.entries if entry.level == "warning"]
    filtered = report.to_parsed_log(entries=warnings)
    assert len(filtered.entries) == len(warnings)
    assert all(entry.rule_id for entry in filtered.entries)
    assert filtered.tool_name == report.tool_name
    assert filtered.category == report.category


def test_pipeline_report_to_parsed_logs_preserves_tools() -> None:
    parsed = _parsed()
    tool = ToolResultReport.from_parsed_log(parsed)
    report = ParsedPipelineReport(jobname="main", tool_results=[tool])
    restored = report.to_parsed_logs()
    assert len(restored) == 1
    assert restored[0].tool_name == tool.tool_name
    assert any(entry.rule_id for entry in restored[0].entries)
    # pipeline 级无损还原必须保留全部结构化字段（回归 demo 手写重建丢
    # rule_id / metrics / context 的同类问题）。
    for original, back in zip(parsed.entries, restored[0].entries, strict=True):
        assert back.rule_id == original.rule_id
        assert back.line_end == original.line_end
        assert back.page == original.page
        assert back.metrics == original.metrics
        assert back.context == original.context
