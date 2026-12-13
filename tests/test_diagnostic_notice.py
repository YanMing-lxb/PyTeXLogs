"""诊断不完整/不可用 notice：状态口径、失败步骤、中英切换与渲染模型回归。"""

from pytexlogs import (
    ParsedPipelineReport,
    ParseFailure,
    PipelineMeta,
    format_diagnostic_notice,
    render_diagnostic_notice,
    set_summary_language,
)
from pytexlogs.display.model import LineKind


def _report(**meta: object) -> ParsedPipelineReport:
    return ParsedPipelineReport(pipeline=PipelineMeta(**meta))  # type: ignore[arg-type]


def test_complete_available_report_has_no_notice() -> None:
    report = _report(log_available=True, diagnostics_complete=True)
    assert format_diagnostic_notice(report) == []
    assert render_diagnostic_notice(report) == []


def test_unavailable_report_notice_without_failures() -> None:
    report = _report(log_available=False, diagnostics_complete=False, outcome_detail="Fatal error occurred")
    lines = format_diagnostic_notice(report)
    assert lines[0].startswith("诊断不完整或不可用")
    assert lines[-1] == "构建结局：Fatal error occurred"
    assert not any("解析失败" in line for line in lines)


def test_notice_lists_failure_count_and_steps_deduped() -> None:
    report = _report(
        log_available=True,
        diagnostics_complete=False,
        parse_failures=[
            ParseFailure(step="biber", error_type="read_error", message="missing .bcf"),
            ParseFailure(step="latex", error_type="no_result", message="no log"),
            ParseFailure(step="biber", error_type="read_error", message="again"),
        ],
    )
    lines = format_diagnostic_notice(report)
    assert "其中 3 处日志片段解析失败。" in lines
    assert "解析失败步骤：biber、latex" in lines


def test_render_notice_lines_are_notice_kind() -> None:
    report = _report(log_available=None, diagnostics_complete=False, outcome_detail="truncated")
    lines = render_diagnostic_notice(report)
    assert lines
    assert all(line.kind is LineKind.NOTICE for line in lines)
    assert all(line.markup == line.plain for line in lines)


def test_notice_language_english() -> None:
    report = _report(log_available=False, diagnostics_complete=False)
    try:
        set_summary_language("en")
        lines = format_diagnostic_notice(report)
    finally:
        set_summary_language("zh")
    assert lines[0].startswith("Diagnostics incomplete or unavailable")


def test_notice_language_override_per_call() -> None:
    report = _report(log_available=False, diagnostics_complete=False)
    en = format_diagnostic_notice(report, language="en")
    zh = format_diagnostic_notice(report, language="zh")
    assert en[0].startswith("Diagnostics")
    assert zh[0].startswith("诊断")
