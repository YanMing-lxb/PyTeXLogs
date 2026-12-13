"""纯渲染器契约：逐行断言 plain / markup、等级计数、归一化与 refs 块。

渲染器不打印、不碰控制台；这里直接对 :class:`RenderSummary` 做快照式断言，
不再依赖捕获 stdout。
"""

from __future__ import annotations

import pytest
from _entry_helpers import make_entry

from pytexlogs.core.models import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ReferencesReport,
    ToolResultReport,
)
from pytexlogs.display.model import LineKind
from pytexlogs.display.renderer import render_summary


def _error_log() -> ParsedLog:
    return ParsedLog(
        category="compile",
        tool_name="pdflatex",
        entries=[
            LogEntry(level=LogLevel.ERROR, file="main.tex", line=3, text="Bad math"),
            LogEntry(level=LogLevel.WARNING, file="main.tex", line=9, text="Overfull hbox"),
        ],
    )


def test_lines_pair_markup_and_plain() -> None:
    summary = render_summary([_error_log()], show_footer=False)

    assert summary.counts == {"error": 1, "warning": 1, "total": 2}
    assert summary.meta is not None
    assert summary.meta.width == 74
    assert summary.meta.cwd

    for line in summary.lines:
        # plain 侧不得携带 ANSI 转义；非分隔行的 markup 必须非空。
        assert "\x1b[" not in line.plain
        if line.kind is not LineKind.SEPARATOR:
            assert line.markup
        assert line.kind in LineKind

    titles = [line for line in summary.lines if line.kind is LineKind.TITLE]
    assert [t.level for t in titles] == ["error", "warning"]
    assert "错误汇总 · 1" in titles[0].plain
    assert "警告汇总 · 1" in titles[1].plain

    entries = [line for line in summary.lines if line.kind is LineKind.ENTRY]
    assert entries[0].level == "error"
    assert "main.tex:3 --> Bad math" in entries[0].plain
    assert entries[1].level == "warning"
    assert "main.tex:9 --> Overfull hbox" in entries[1].plain


@pytest.mark.parametrize("width", [40, 48, 74])
def test_width_matrix_renders_symbols_preserved(width: int) -> None:
    """40/48/74 列宽度矩阵：宽度落到 meta，等级符号在各档都保留。"""
    summary = render_summary([_error_log()], width=width, show_footer=False)
    assert summary.meta is not None
    assert summary.meta.width == width
    plains = [line.plain for line in summary.lines]
    assert any("[E]" in p for p in plains)
    assert any("[W]" in p for p in plains)


def test_empty_records_only_footer() -> None:
    summary = render_summary([])
    assert summary.counts["total"] == 0
    assert not [line for line in summary.lines if line.kind in (LineKind.TITLE, LineKind.ENTRY)]
    assert any(line.kind is LineKind.FOOTER for line in summary.lines)


def test_max_entries_fold() -> None:
    plog = ParsedLog(
        category="compile",
        entries=[
            LogEntry(level=LogLevel.WARNING, file="a.tex", line=1, text="w1"),
            LogEntry(level=LogLevel.WARNING, file="a.tex", line=2, text="w2"),
            LogEntry(level=LogLevel.WARNING, file="a.tex", line=3, text="w3"),
        ],
    )
    summary = render_summary([plog], max_entries=1, show_footer=False)
    entries = [line for line in summary.lines if line.kind is LineKind.ENTRY]
    assert len(entries) == 2
    assert "还有 2 条" in entries[1].plain


def test_english_summary_title() -> None:
    summary = render_summary([_error_log()], language="en", show_footer=False)
    titles = [line.plain for line in summary.lines if line.kind is LineKind.TITLE]
    assert any("Error Summary · 1" in title for title in titles)
    assert not any("错误汇总" in title for title in titles)


def test_normalizes_log_entry_and_report() -> None:
    entry = make_entry("error", "main.tex", 5, "Undefined control sequence")
    report = ToolResultReport(
        tool_name="bibtex",
        category="bibliography",
        entries=[make_entry("warning", "main.bib", 2, "Missing field")],
    )

    single = render_summary(entry, show_footer=False)
    assert any(line.kind is LineKind.ENTRY and line.level == "error" for line in single.lines)

    from_report = render_summary(report, show_footer=False)
    assert any(line.kind is LineKind.ENTRY and line.level == "warning" for line in from_report.lines)

    mixed = render_summary([_error_log(), entry, report], show_footer=False)
    assert mixed.counts["total"] == 4


def test_refs_block_renders_count_summary() -> None:
    refs = ReferencesReport(
        tracked=True,
        mode="bibtex",
        total=2,
        added_count=1,
        removed_count=1,
        unchanged_count=1,
    )
    summary = render_summary(
        [_error_log()],
        refs=refs,
        show_footer=False,
    )
    ref_lines = [line.plain for line in summary.lines if line.kind is LineKind.REFS]
    assert any("共 2 篇" in line for line in ref_lines)
    assert any("新增 1" in line for line in ref_lines)
    assert any("移除 1" in line for line in ref_lines)
    assert any("未变动 1 篇" in line for line in ref_lines)


def test_info_hidden_without_show_info() -> None:
    plog = ParsedLog(
        category="compile",
        entries=[LogEntry(level=LogLevel.INFO, file="main.tex", line=1, text="Using dot separator")],
    )
    quiet = render_summary([plog], show_footer=False)
    assert not [line for line in quiet.lines if line.kind is LineKind.ENTRY]

    verbose = render_summary([plog], show_info=True, show_footer=False)
    assert any(line.kind is LineKind.ENTRY and line.level == "info" for line in verbose.lines)
