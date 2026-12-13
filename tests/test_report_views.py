"""报告条目标准视图：遍历、按等级筛选、统一排序键的回归测试。"""

from _entry_helpers import make_entry

from pytexlogs import LogLevel, ParsedPipelineReport, ToolResultReport


def _report() -> ParsedPipelineReport:
    latex = ToolResultReport(
        tool_name="pdflatex",
        category="compile",
        entries=[
            make_entry("info", "b.tex", 5, "note"),
            make_entry("error", "a.tex", 9, "err second"),
            make_entry("error", "a.tex", 2, "err first"),
            make_entry("warning", "a.tex", 4, "warn"),
        ],
    )
    bib = ToolResultReport(
        tool_name="bibtex",
        category="bibliography",
        entries=[
            make_entry("warning", "refs.bib", 1, "bib warn"),
        ],
    )
    return ParsedPipelineReport(tool_results=[latex, bib])


def test_sorted_entries_order_severity_file_line() -> None:
    tool = ToolResultReport(
        entries=[
            make_entry("info", "b.tex", 5, "note"),
            make_entry("error", "a.tex", 9, "err second"),
            make_entry("error", "a.tex", 2, "err first"),
            make_entry("warning", "a.tex", 4, "warn"),
        ]
    )
    texts = [e.text for e in tool.sorted_entries()]
    assert texts == ["err first", "err second", "warn", "note"]


def test_entries_by_level_filters() -> None:
    tool = ToolResultReport(
        entries=[
            make_entry("error", "a.tex", 1, "err"),
            make_entry("warning", "a.tex", 2, "warn"),
            make_entry("info", "a.tex", 3, "note"),
        ]
    )
    assert [e.text for e in tool.entries_by_level(LogLevel.ERROR)] == ["err"]
    assert [e.text for e in tool.entries_by_level("warning")] == ["warn"]
    assert tool.by_level(LogLevel.INFO) == tool.entries_by_level("info")


def test_iter_entries_carries_tool_context() -> None:
    report = _report()
    pairs = list(report.iter_entries())
    assert len(pairs) == 5
    tools = {tool.tool_name for tool, _entry in pairs}
    assert tools == {"pdflatex", "bibtex"}
    bib_entries = [entry for tool, entry in pairs if tool.tool_name == "bibtex"]
    assert [e.text for e in bib_entries] == ["bib warn"]


def test_report_sorted_entries_aggregates_across_tools() -> None:
    report = _report()
    texts = [e.text for e in report.sorted_entries()]
    # 两条 error（a.tex 行 2 → 行 9）先于 warning，再于 info
    assert texts == ["err first", "err second", "warn", "bib warn", "note"]


def test_report_entries_by_level_across_tools() -> None:
    report = _report()
    warnings = report.entries_by_level(LogLevel.WARNING)
    assert [e.text for e in warnings] == ["warn", "bib warn"]
    assert report.entries_by_level("font") == []


def test_grouped_by_tool_returns_copy() -> None:
    report = _report()
    grouped = report.grouped_by_tool()
    assert len(grouped) == 2
    grouped.append(ToolResultReport(tool_name="mutated"))
    assert len(report.tool_results) == 2


def test_view_preserves_structured_fields() -> None:
    entry = make_entry(
        "error",
        "a.tex",
        1,
        "err",
        rule_id="missing_package",
        metrics={"magnitude_pt": 12.3},
        context="See the LaTeX manual",
    )
    report = ParsedPipelineReport(tool_results=[ToolResultReport(entries=[entry])])
    viewed = report.sorted_entries()[0]
    assert viewed.rule_id == "missing_package"
    assert viewed.metrics == {"magnitude_pt": 12.3}
    assert viewed.context == "See the LaTeX manual"


def test_empty_report_views_are_empty() -> None:
    report = ParsedPipelineReport()
    assert report.sorted_entries() == []
    assert report.entries_by_level(LogLevel.ERROR) == []
    assert list(report.iter_entries()) == []
    assert report.grouped_by_tool() == []


def test_parsed_logs_full_reports_all_tools() -> None:
    report = _report()
    logs = report.parsed_logs()
    assert [pl.tool_name for pl in logs] == ["pdflatex", "bibtex"]
    assert sum(len(pl.entries) for pl in logs) == 5


def test_parsed_logs_subset_groups_by_owner() -> None:
    report = _report()
    errors = report.entries_by_level(LogLevel.ERROR)
    logs = report.parsed_logs(entries=errors)
    assert [pl.tool_name for pl in logs] == ["pdflatex"]
    assert [e.text for e in logs[0].entries] == ["err second", "err first"]


def test_parsed_logs_subset_skips_foreign_entries() -> None:
    report = _report()
    foreign = make_entry("warning", "x.tex", 1, "foreign")
    logs = report.parsed_logs(entries=[foreign])
    assert logs == []


def test_iter_sorted_entries_keeps_tool_context() -> None:
    report = _report()
    rows = list(report.iter_sorted_entries())
    assert [entry for _tool, entry in rows] == report.sorted_entries()
    assert {tool.tool_name for tool, _entry in rows} == {"pdflatex", "bibtex"}


def test_severity_totals_aggregates_across_tools() -> None:
    report = _report()
    totals = report.severity_totals
    assert totals["error"] == 2
    assert totals["warning"] == 2
    assert totals["info"] == 1
    assert totals["total"] == 5
    assert totals["font"] == 0
    assert set(totals) == {level.value for level in LogLevel} | {"total"}


def test_severity_totals_not_serialized() -> None:
    from pytexlogs.exporters.json import report_to_dict

    report = _report()
    assert "severity_totals" not in report_to_dict(report)
