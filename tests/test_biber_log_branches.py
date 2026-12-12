"""Biber ``.blg`` 日志解析分支的正向回归覆盖。

既有测试已覆盖缺条目告警、通用 WARN、``.bcf`` citekey 去重与损坏降级；
这里补齐 BibTeX subsystem 错误、entry 键告警、通用 ERROR 与 bib 文件解析缓存命中。
"""

from pytexlogs.core.models import LogLevel
from pytexlogs.parsers.biber import BiberParser


def test_biber_subsystem_error_carries_line_number() -> None:
    text = (
        "INFO - Found BibTeX data source 'refs.bib'\n"
        "ERROR - BibTeX subsystem refs.bib, line 12, Duplicate field 'author'\n"
    )
    r = BiberParser(root_file="main.tex").parse(text)

    assert len(r.errors) == 1
    entry = r.errors[0]
    assert entry.level is LogLevel.ERROR
    assert entry.line == 12
    assert entry.file == "refs.bib"
    assert entry.text == "Duplicate field 'author'"


def test_biber_entry_key_warning_branch() -> None:
    # 命中 ``biber_line_warning_re``：``WARN - <前缀> entry `<键>' <其余>``。
    text = "INFO - Found BibTeX data source 'refs.bib'\nWARN - Undefined entry `doe2019' in bibliography\n"
    r = BiberParser(root_file="main.tex").parse(text)

    assert len(r.warnings) == 1
    entry = r.warnings[0]
    assert entry.level is LogLevel.WARNING
    assert entry.line == 1
    assert entry.file == "refs.bib"
    assert entry.text == "Undefined entry `doe2019' in bibliography"


def test_biber_generic_error_branch() -> None:
    text = "ERROR - Something fatal in the bibliography\n"
    r = BiberParser(root_file="main.tex").parse(text)

    assert len(r.errors) == 1
    entry = r.errors[0]
    assert entry.level is LogLevel.ERROR
    assert entry.line == 1
    assert entry.file == "main.tex"
    assert entry.text == "Something fatal in the bibliography"


def test_biber_bib_source_resolve_cache_is_hit() -> None:
    """同一 bib 源二次出现时走解析缓存，不同源按顺序登记。"""
    text = (
        "INFO - Found BibTeX data source 'refs.bib'\n"
        "INFO - Found BibTeX data source 'refs.bib'\n"
        "INFO - Found BibTeX data source 'other.bib'\n"
    )
    r = BiberParser(root_file="main.tex").parse(text)

    assert r.stats["database_files"] == ["refs.bib", "other.bib"]


def test_biber_citekey_count_accumulates() -> None:
    text = "INFO - Found 3 citekeys in bib section 0\nINFO - Found 2 citekeys in bib section 1\n"
    r = BiberParser(root_file="main.tex").parse(text)

    assert r.stats["total_citations"] == 5
