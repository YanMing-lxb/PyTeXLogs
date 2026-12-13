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
