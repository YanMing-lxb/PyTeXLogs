"""P3 报告契约：快照形状单一、往返字段保留、旧版本/旧形状拒绝。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pytexlogs import (
    LogEntry,
    LogLevel,
    ParsedPipelineReport,
    ParseError,
    ToolResultReport,
    write_report,
)
from pytexlogs.core.models import REPORT_SCHEMA_VERSION
from pytexlogs.core.report import load_baseline_report, load_report


def _full_entry() -> LogEntry:
    return LogEntry(
        level=LogLevel.ERROR,
        file="a.tex",
        line=5,
        text="Undefined control sequence.",
        error_pos_text="\\foobar",
        rule_id="undefined_control",
        line_end=7,
        page=3,
        metrics={"magnitude_pt": 12.3},
        context="See the LaTeX manual",
    )


def _plain_entry() -> LogEntry:
    return LogEntry(level=LogLevel.WARNING, file="b.tex", line=2, text="Overfull \\hbox")


def _report() -> ParsedPipelineReport:
    return ParsedPipelineReport(
        tool_results=[ToolResultReport(tool_name="latex", entries=[_full_entry(), _plain_entry()])]
    )


def test_roundtrip_preserves_fields_and_reads_level_as_enum(tmp_path: Path) -> None:
    report = _report()
    path = tmp_path / "report.json"
    assert write_report(report, path) is not None

    loaded = load_report(path)
    full, plain = loaded.tool_results[0].entries
    assert full.level == LogLevel.ERROR
    assert full.rule_id == "undefined_control"
    assert full.line_end == 7
    assert full.page == 3
    assert full.metrics == {"magnitude_pt": 12.3}
    assert full.context == "See the LaTeX manual"
    assert plain.level == LogLevel.WARNING
    assert plain.rule_id is None
    assert plain.line_end is None
    assert plain.page is None
    assert plain.context is None


def test_disk_entry_shape_nullable_and_metrics_omitted(tmp_path: Path) -> None:
    report = _report()
    path = tmp_path / "report.json"
    assert write_report(report, path) is not None

    raw = json.loads(path.read_text(encoding="utf-8"))
    full, plain = raw["tool_results"][0]["entries"]

    # 可空字段为 None 出 null；metrics 为 None 省略该键。
    assert full["metrics"] == {"magnitude_pt": 12.3}
    assert "metrics" not in plain
    assert plain["rule_id"] is None
    assert plain["line_end"] is None
    assert plain["page"] is None
    assert plain["context"] is None

    # full 视图固定字段齐全。
    for key in ("level", "file", "line", "text", "error_pos_text", "rule_id", "line_end", "page", "context"):
        assert key in full, key
    assert full["level"] == "error"


def test_schema_version_is_current_on_disk(tmp_path: Path) -> None:
    report = _report()
    path = tmp_path / "report.json"
    assert write_report(report, path) is not None

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == REPORT_SCHEMA_VERSION


def test_old_schema_version_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "old.json"
    path.write_text(
        json.dumps({"schema_version": REPORT_SCHEMA_VERSION - 1, "tool_results": []}),
        encoding="utf-8",
    )
    with pytest.raises(ParseError, match="版本过旧"):
        load_report(path)


def test_missing_schema_version_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "no-version.json"
    path.write_text(json.dumps({"tool_results": []}), encoding="utf-8")
    with pytest.raises(ParseError):
        load_report(path)


def test_old_list_shape_baseline_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "export.json"
    path.write_text(
        json.dumps({"results": [{"tool_name": "latex", "entries": [{"level": "warning", "text": "x"}]}]}),
        encoding="utf-8",
    )
    with pytest.raises(ParseError):
        load_baseline_report(path)


def test_new_format_baseline_loads(tmp_path: Path) -> None:
    report = _report()
    path = tmp_path / "baseline.json"
    assert write_report(report, path) is not None

    baseline = load_baseline_report(path)
    assert len(baseline.tool_results[0].entries) == 2
