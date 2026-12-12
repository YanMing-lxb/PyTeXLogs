"""BibTeX ``.blg`` 错误帧与辅助文件分支的正向回归覆盖。

既有测试已覆盖单行/多行警告去重、错误帧去重与 CRLF；这里补齐：
bad cross reference、连续错误帧、``---while reading`` 前缀兜底、``.bib.bib`` 后缀归一。
"""

from pytexlogs.core.models import LogLevel
from pytexlogs.parsers.bibtex import BibtexParser


def test_bad_cross_reference_is_recorded_as_error() -> None:
    text = 'A bad cross reference---entry "foo"\nrefers to entry bar, which doesn\'t exist\n'
    r = BibtexParser(root_file="main.tex").parse(text)

    assert len(r.errors) == 1
    entry = r.errors[0]
    assert entry.level is LogLevel.ERROR
    assert entry.file == "main.tex"
    assert 'entry "foo"' in entry.text
    assert "doesn't exist" in entry.text
    assert r.stats["crossref_errors_count"] == 1


def test_consecutive_error_frames_are_bounded() -> None:
    """两个相邻 ``---line`` 帧各自有界记录，第二帧文本回退上一非空行。"""
    text = (
        "I'm skipping whatever remains of this entry.\n"
        "---line 12 of file refs.bib\n"
        "some body line\n"
        "I'm skipping whatever remains of this command.\n"
        "---line 20 of file other.bib\n"
    )
    r = BibtexParser(root_file="main.tex").parse(text)

    errors = [(e.line, e.file, e.text) for e in r.errors]
    assert errors == [
        (12, "refs.bib", "some body line"),
        (20, "other.bib", "some body line"),
    ]


def test_bare_while_reading_keeps_full_line() -> None:
    """裸 ``---while reading file`` 前缀为空时保留整行作为错误文本。"""
    r = BibtexParser(root_file="main.tex").parse("---while reading file main.aux\n")

    assert len(r.errors) == 1
    entry = r.errors[0]
    assert entry.file == "main.tex"
    assert entry.text == "---while reading file main.aux"


def test_prefixed_while_reading_falls_back_to_prefix() -> None:
    """行内前缀非空时，单行兜底记录前缀文本（文件保留为 .aux）。"""
    r = BibtexParser(root_file="main.tex").parse("Missing comma in entry---while reading file main.aux\n")

    fallback = [e for e in r.errors if e.file == "main.aux"]
    assert len(fallback) == 1
    assert fallback[0].text == "Missing comma in entry"


def test_database_file_bib_bib_suffix_is_normalized() -> None:
    r = BibtexParser(root_file="main.tex").parse("Database file #1: refs.bib.bib\n")
    assert r.stats["database_files"] == ["refs.bib"]
