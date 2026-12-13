"""to_json / filter_by_level 的输入类型契约回归。"""

from __future__ import annotations

import json

import pytest

from pytexlogs import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ToolResult,
    ToolResultReport,
    ToolResultStats,
    to_json,
)
from pytexlogs.exporters.json import filter_by_level


def _entry(level: LogLevel = LogLevel.ERROR, text: str = "boom") -> LogEntry:
    return LogEntry(level=level, file="main.tex", line=7, text=text)


def _parsed_log() -> ParsedLog:
    return ParsedLog(
        entries=[_entry()],
        source_path="/tmp/main.log",
        tool_name="latex",
        category="compile",
        importance="high",
    )


def _tool_result_report() -> ToolResultReport:
    return ToolResultReport(
        tool_name="pdflatex",
        category="compile",
        source_path="/tmp/main.log",
        entries=[_entry()],
        stats={"entries_count": 1},
    )


def _tool_result() -> ToolResult:
    return ToolResult(
        tool_name="bibtex",
        category="bibliography",
        source_path="/tmp/main.blg",
        entries=[_entry(LogLevel.WARNING, "warn")],
        stats=ToolResultStats(entries_count=1, stats={}),
    )


def test_to_json_single_log_entry_and_parsed_log() -> None:
    """单条 LogEntry / 单个 ParsedLog 都要包成 results 数组。"""
    entry_data = json.loads(to_json(_entry()))
    assert entry_data["results"][0]["text"] == "boom"

    hint_entry = _entry(text="Undefined control sequence \\foo")
    parsed = ParsedLog(
        entries=[hint_entry],
        source_path="/tmp/main.log",
        tool_name="latex",
        category="compile",
        importance="high",
    )
    parsed_data = json.loads(to_json(parsed))
    assert parsed_data["results"][0]["tool_name"] == "latex"
    assert parsed_data["hints"], "ParsedLog 入口也必须收集可执行建议"


def test_to_json_mixed_list_of_all_supported_items() -> None:
    """列表中四种受支持对象都要按各自形状导出。"""
    payload = json.loads(to_json([_tool_result_report(), _tool_result(), _parsed_log(), _entry()]))

    assert len(payload["results"]) == 4
    assert payload["results"][0]["tool_name"] == "pdflatex"
    assert payload["results"][1]["tool_name"] == "bibtex"
    assert payload["results"][2]["tool_name"] == "latex"
    assert payload["results"][3]["text"] == "boom"


def test_to_json_rejects_unknown_list_item() -> None:
    """列表里混入不支持对象时必须报类型错误，不能静默丢弃。"""
    with pytest.raises(TypeError, match="不支持列表项类型"):
        to_json([_entry(), object()])


def test_to_json_rejects_unknown_top_level_object() -> None:
    """顶层非报告/条目对象必须报类型错误。"""
    with pytest.raises(TypeError, match="不支持输入类型"):
        to_json(object())


def test_filter_by_level_single_report_and_list_entries() -> None:
    """单报告过滤与 list[LogEntry] 过滤必须共用同一严重度口径。"""
    report = filter_by_level(_tool_result_report(), LogLevel.ERROR)
    assert [entry.text for entry in report.entries] == ["boom"]

    entries = [_entry(LogLevel.ERROR, "err"), _entry(LogLevel.INFO, "info")]
    filtered = filter_by_level(entries, LogLevel.ERROR)
    assert [entry.text for entry in filtered] == ["err"]


def test_filter_by_level_keeps_unknown_list_items_and_none() -> None:
    """未知列表项原样透传；None 输入直接返回 None。"""
    marker = object()
    assert filter_by_level([marker], LogLevel.ERROR) == [marker]
    assert filter_by_level(None, LogLevel.ERROR) is None
