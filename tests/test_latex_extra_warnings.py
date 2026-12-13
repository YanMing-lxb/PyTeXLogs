"""LaTeX 专用警告分支的解析契约回归。"""

from __future__ import annotations

from pytexlogs import LatexLogParser, LogLevel


def _parse(text: str):
    return LatexLogParser().parse(text)


def test_font_warning_keeps_line_number_and_level() -> None:
    """LaTeX Font Warning 不能落进通用 LaTeX Warning 分支丢掉行号。"""
    parsed = _parse("LaTeX Font Warning: Font shape `T1/cmr/m/n' undefined on input line 12.\n")

    entry = next(e for e in parsed.entries if "Font shape" in e.text)
    assert entry.level == LogLevel.WARNING
    assert entry.line == 12
    assert parsed.stats["warnings_count"] == 1


def test_hyphenation_warning_rewrites_text_and_counts_underfull_box() -> None:
    """hyphenation 专用分支要把 badness 保留进正文并计入 underfull_boxes。"""
    parsed = _parse("Underfull \\hbox (badness 10000) has occurred while \\hyphenation is active\n")

    entry = parsed.entries[0]
    assert entry.level == LogLevel.WARNING
    assert entry.text == "Underfull \\hbox (badness 10000) has occurred while \\hyphenation is active"
    assert parsed.stats["underfull_boxes"] == 1


def test_makeindex_warning_prefixes_body() -> None:
    """MakeIndex 的 ``## Warning`` 行要转换成可读的 MakeIndex Warning。"""
    parsed = _parse("## Warning (input) = malformed entry, ignored\n")

    entry = parsed.entries[0]
    assert entry.level == LogLevel.WARNING
    assert entry.text == "MakeIndex Warning: malformed entry, ignored"


def test_consolidated_undefined_references_warning() -> None:
    """“There were N undefined references.” 是合并式警告，不能被通用分支吞掉。"""
    parsed = _parse("LaTeX Warning: There were 3 undefined references.\n")

    entry = parsed.entries[0]
    assert entry.level == LogLevel.WARNING
    assert entry.text == "LaTeX Warning: There were 3 undefined references."


def test_consolidated_multiply_defined_labels_warning() -> None:
    """multiply-defined labels 没有数量，正文必须保持固定文案。"""
    parsed = _parse("LaTeX Warning: There were multiply-defined labels.\n")

    entry = parsed.entries[0]
    assert entry.level == LogLevel.WARNING
    assert entry.text == "LaTeX Warning: There were multiply-defined labels."
