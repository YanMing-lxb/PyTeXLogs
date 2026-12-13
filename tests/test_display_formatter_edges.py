"""终端摘要版式的宽度/折行/上下文边界回归。"""

from __future__ import annotations

import sys

import pytest

from pytexlogs import LogEntry, LogLevel
from pytexlogs.display import formatter


def test_char_cells_handles_tab_combining_and_wide_chars() -> None:
    """tab 固定 4 列、组合字符 0 列、全角 2 列。"""
    assert formatter._char_cells("\t") == 4
    assert formatter._char_cells("\u0301") == 0
    assert formatter._char_cells("中") == 2
    assert formatter._char_cells("a") == 1


def test_resolve_summary_width_falls_back_for_invalid_values() -> None:
    """非法宽度回到 74，过小宽度收敛到 40 的下限。"""
    assert formatter.resolve_summary_width("not-an-int") == formatter.SUMMARY_TOTAL_LEN  # type: ignore[arg-type]
    assert formatter.resolve_summary_width(10) == formatter.MIN_SUMMARY_WIDTH
    assert formatter.resolve_summary_width(None) == formatter.SUMMARY_TOTAL_LEN


def test_truncate_and_shorten_zero_width() -> None:
    """零/负宽度必须返回空串，不能让负数切片反向取字符。"""
    assert formatter._truncate_to("abc", 0) == ""
    assert formatter._shorten_middle("abc", 0) == ""


def test_wrap_text_zero_width_and_forced_break() -> None:
    """width<=0 原样返回；无断点的长拉丁 token 强制按宽度断开。"""
    assert formatter._wrap_text("abc", 0) == ["abc"]
    assert formatter._wrap_text("", 0) == [""]
    assert formatter._wrap_text("abcdefghij", 4) == ["abcd", "efgh", "ij"]


def test_format_entry_context_skips_blank_lines() -> None:
    """context 里的空行不能生成只含缩进/箭头的空行。"""
    entry = LogEntry(
        level=LogLevel.ERROR,
        file="main.tex",
        line=7,
        text="boom",
        context="first line\n\nsecond line",
    )

    lines = formatter._format_entry_lines(entry, "", 74, show_context=True)
    plain = [plain for _markup, plain in lines]

    assert any("first line" in line for line in plain)
    assert any("second line" in line for line in plain)
    assert not any(line.strip() == "↳" for line in plain)


def test_format_hint_lines_empty_and_command_continuation() -> None:
    """空 hint 返回空列表；长命令的续行必须保留 8 列命令缩进。"""
    assert formatter._format_hint_lines("", 74) == []

    hint = "说明\n\n$ " + "x" * 80
    lines = formatter._format_hint_lines(hint, 24)
    plain = [plain for _markup, plain in lines]

    assert not any(line == "" for line in plain)
    assert plain[0].strip().startswith("↳")
    assert plain[-1].startswith(" " * formatter.COMMAND_INDENT)


def test_format_top_boxes_zero_and_location_ranges() -> None:
    """top_n<=0 返回空；line_end 优先于单行号。"""
    assert formatter._format_top_boxes([], top_n=0) == []

    ended = LogEntry(
        level=LogLevel.WARNING,
        file="main.tex",
        line=3,
        line_end=6,
        text="overfull",
        metrics={"magnitude_pt": 12.5},
    )
    single = LogEntry(
        level=LogLevel.WARNING,
        file="main.tex",
        line=8,
        text="overfull",
        metrics={"magnitude_pt": 9.0},
    )
    lines = formatter._format_top_boxes([ended, single], top_n=2, width=74)
    plain = [plain for _markup, plain in lines]

    assert "main.tex:3-6" in plain[1]
    assert "main.tex:8" in plain[2]


def test_display_path_empty_file() -> None:
    """空文件字段不能生成 ":0" 之类的位置。"""
    assert formatter._display_path("", "/tmp") == ""


def test_markup_escape_falls_back_when_rich_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """rich 可选依赖缺失时保持原文本，不抛 ImportError。"""
    monkeypatch.setattr(formatter, "_ESCAPE_FN", None)
    monkeypatch.setitem(sys.modules, "rich.markup", None)  # type: ignore[arg-type]

    assert formatter._markup_escape("[bold]x[/]") == "[bold]x[/]"
