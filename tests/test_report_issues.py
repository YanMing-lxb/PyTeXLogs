"""issue 序列化视图：固定字段、单行归一、排序/截断/过滤的回归测试。"""

from _entry_helpers import make_entry

from pytexlogs import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ParsedPipelineReport,
    ToolResultReport,
    report_to_issues,
)


def test_to_issue_fixed_fields_and_normalization() -> None:
    entry = make_entry(
        "warning",
        "chapters/intro.tex",
        12,
        "  Overfull \\hbox  (12.3 pt)   ",
        rule_id="overfull_hbox",
        error_pos_text="should not appear",
        metrics={"magnitude_pt": 12.3},
    )
    assert report_to_issues([entry])[0] == {
        "level": "warning",
        "file": "chapters/intro.tex",
        "line": 12,
        "text": "Overfull \\hbox (12.3 pt)",
        "rule_id": "overfull_hbox",
    }


def test_to_issue_missing_rule_id_is_omitted() -> None:
    entry = make_entry("info", None, None, "note")
    assert report_to_issues([entry])[0] == {"level": "info", "file": "", "line": 0, "text": "note"}


def test_to_issue_unknown_level_falls_back_to_info() -> None:
    entry = make_entry("weird", "a.tex", 1, "x")
    assert report_to_issues([entry])[0]["level"] == "info"


def test_report_to_issues_sorted_and_truncated() -> None:
    report = ParsedPipelineReport(
        tool_results=[
            ToolResultReport(
                tool_name="latex",
                entries=[
                    make_entry("info", "b.tex", 5, "note"),
                    make_entry("error", "a.tex", 9, "err second"),
                    make_entry("error", "a.tex", 2, "err first"),
                    make_entry("warning", "a.tex", 4, "warn"),
                ],
            )
        ]
    )
    issues = report_to_issues(report, max_entries=2)
    assert [issue["text"] for issue in issues] == ["err first", "err second"]


def test_report_to_issues_min_level_filter() -> None:
    report = ParsedPipelineReport(
        tool_results=[
            ToolResultReport(
                entries=[
                    make_entry("error", "a.tex", 1, "err"),
                    make_entry("warning", "a.tex", 2, "warn"),
                    make_entry("info", "a.tex", 3, "note"),
                ]
            )
        ]
    )
    issues = report_to_issues(report, min_level=LogLevel.WARNING)
    assert [issue["level"] for issue in issues] == ["error", "warning"]


def test_report_to_issues_supports_many_inputs() -> None:
    log_entry = LogEntry(level=LogLevel.WARNING, file="w.tex", line=7, text="wrapped\nline")
    parsed = ParsedLog(tool_name="bibtex", entries=[log_entry])
    report = ParsedPipelineReport(tool_results=[ToolResultReport(entries=[make_entry("error", "e.tex", 1, "e")])])
    issues = report_to_issues([report, parsed, make_entry("info", "i.tex", 1, "i")])
    assert [issue["text"] for issue in issues] == ["e", "wrapped line", "i"]


def test_report_to_issues_empty() -> None:
    assert report_to_issues(ParsedPipelineReport()) == []
    assert report_to_issues([]) == []


def test_report_to_issues_rejects_unsupported_type() -> None:
    import pytest

    with pytest.raises(TypeError, match="不支持的输入类型"):
        report_to_issues(42)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="不支持的输入类型"):
        report_to_issues([{"level": "info"}])  # type: ignore[list-item]


def test_parsed_logs_groups_per_tool() -> None:
    report = ParsedPipelineReport(
        tool_results=[
            ToolResultReport(
                tool_name="latex",
                category="tex",
                entries=[make_entry("error", "a.tex", 1, "e")],
            ),
            ToolResultReport(
                tool_name="bibtex",
                category="bib",
                entries=[make_entry("warning", "b.bib", 2, "w")],
            ),
        ]
    )
    logs = report.parsed_logs()
    assert [log.tool_name for log in logs] == ["latex", "bibtex"]
    assert [log.category for log in logs] == ["tex", "bib"]
    assert [len(log.entries) for log in logs] == [1, 1]
    assert isinstance(logs[0], ParsedLog)
