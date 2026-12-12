"""索引 / 术语表解析器剩余分支的回归覆盖。

既有测试已覆盖 MiKTeX ``** Input style error`` 两行续行与 ``done (...)`` 统计；
这里补齐：
  - GlossariesParser 的 xindy 分支（scan_xindy 全部观测 → LogEntry）；
  - GlossariesParser makeindex 侧的 entries / warnings / warning line / dash / error / brief；
  - GlossariesParser 按日志后缀把条目数归到 acronym/symbol 字段；
  - MakeindexParser / NomenclParser 的 ``##`` 统计、warning line / dash、``!!`` 错误与简写 style error。

这些用例只锁定既有解析口径与统计，不改变 parser 输出契约。
"""

from pathlib import Path

from pytexlogs.core.models import LogLevel
from pytexlogs.parsers.glossaries import GlossariesParser
from pytexlogs.parsers.makeindex import MakeindexParser
from pytexlogs.parsers.nomencl import NomenclParser

# ------------------------------------------------------------------ glossaries


GLOSSARIES_XINDY = (
    'Loading module "texindy"...\n'
    "Added 3 letter groups\n"
    "Markup rules: 12 rules\n"
    "Total entries: 7\n"
    "ERROR: unresolved location reference\n"
    "WARNING: unknown attribute\n"
)


def test_glossaries_xindy_branch_records_all_observations() -> None:
    r = GlossariesParser(root_file="main.tex").parse(GLOSSARIES_XINDY)

    assert r.tool_name == "glossaries"
    assert r.category == "glossary"
    assert r.importance == "medium"
    # xindy 分支的条目数统计落在 main_entries；警告数取自 scan.warnings。
    assert r.stats["main_entries"] == 7
    assert r.stats["warnings_count"] == 1

    errors = [e.text for e in r.errors]
    warnings = [e.text for e in r.warnings]
    assert errors == ["unresolved location reference"]
    assert warnings == ["unknown attribute"]

    infos = [(e.level.value, e.text) for e in r.entries if e.level is LogLevel.INFO]
    assert infos == [
        ("info", 'Loading module "texindy"...'),
        ("info", "Added 3 letter groups"),
        ("info", "Markup rules processed"),
    ]


GLOSSARIES_MAKEINDEX = (
    "## 42 entries accepted, 1 rejected\n"
    "## 3 warnings issued\n"
    "Warning line 7: orphan glossary entry\n"
    "Warning--duplicate glossary term\n"
    "!! glossary build aborted\n"
    "** Input style error: legacy glossary option\n"
)


def test_glossaries_makeindex_branch_stats_and_entries() -> None:
    r = GlossariesParser(root_file="main.tex").parse(GLOSSARIES_MAKEINDEX)

    assert r.stats["main_entries"] == 42
    assert r.stats["warnings_count"] == 3

    warnings = [(e.line, e.text) for e in r.warnings]
    assert warnings == [(7, "orphan glossary entry"), (1, "duplicate glossary term")]

    errors = [e.text for e in r.errors]
    assert errors == ["glossary build aborted", "Input style error: legacy glossary option"]


def test_glossaries_suffix_routes_entries_to_field(tmp_path: Path) -> None:
    """``.alg`` 归 acronym_entries、``.slg`` 归 symbol_entries（按日志后缀区分）。"""
    alg = tmp_path / "main.alg"
    alg.write_text("## 11 entries accepted, 2 rejected\n", encoding="utf-8")
    r_alg = GlossariesParser(root_file="main.tex").parse_file(alg)
    assert r_alg.stats["acronym_entries"] == 11
    assert r_alg.stats["main_entries"] == 0

    slg = tmp_path / "main.slg"
    slg.write_text("## 7 entries accepted, 0 rejected\n", encoding="utf-8")
    r_slg = GlossariesParser(root_file="main.tex").parse_file(slg)
    assert r_slg.stats["symbol_entries"] == 7
    assert r_slg.stats["main_entries"] == 0


def test_glossaries_style_error_without_continuation() -> None:
    """标题后紧跟下一个标题（无 ``--`` 续行）时不能吞掉后一条。"""
    text = "** Input style error (file = a.ist, line = 10):\n** Input style error (file = a.ist, line = 11):\n"
    r = GlossariesParser(root_file="main.tex").parse(text)
    assert [e.line for e in r.errors] == [10, 11]


# ------------------------------------------------------------------ makeindex


MAKEINDEX_TEXT = (
    "## 12 lines read\n"
    "## 95 entries accepted, 0 rejected\n"
    "## 2 warnings issued\n"
    "Processing time: 1.35 sec\n"
    "Warning line 5: missing cross-reference\n"
    "Warning--stray entry in index\n"
    "!! fatal style failure\n"
    "** Input style error: bad option\n"
)


def test_makeindex_branch_stats_and_entries() -> None:
    r = MakeindexParser(root_file="main.tex").parse(MAKEINDEX_TEXT)

    assert r.stats["lines_read"] == 12
    assert r.stats["entries_accepted"] == 95
    assert r.stats["entries_rejected"] == 0
    assert r.stats["warnings_issued"] == 2
    assert r.stats["processing_time_ms"] == 1350.0
    assert r.stats["style_errors_count"] == 1

    warnings = [(e.line, e.text) for e in r.warnings]
    assert warnings == [(5, "missing cross-reference"), (1, "stray entry in index")]

    errors = [e.text for e in r.errors]
    # 简写 ``**`` 标题不含 ``Unknown specifier``，按 ERROR 保留。
    assert errors == ["fatal style failure", "Input style error: bad option"]


def test_makeindex_miktex_written_and_reduced_stats() -> None:
    text = "....done (103 lines written, 0 warnings).\n....done (12 attributes redefined, 3 ignored).\n"
    r = MakeindexParser(root_file="main.tex").parse(text)
    # ``done (103 lines written, 0 warnings)`` 把 warnings 回填到 warnings_issued。
    assert r.stats["warnings_issued"] == 0
    assert r.stats["redefined_count"] == 12
    assert r.stats["ignored_count"] == 3


# ------------------------------------------------------------------- nomencl


NOMENCL_TEXT = (
    "## 42 entries accepted, 1 rejected\n"
    "Warning line 9: duplicate symbol\n"
    "Warning--unrecognized symbol\n"
    "!! missing .nlo file\n"
    "** Input style error: legacy option\n"
)


def test_nomencl_branch_stats_and_entries() -> None:
    r = NomenclParser(root_file="main.tex").parse(NOMENCL_TEXT)

    assert r.stats["nomenclature_entries"] == 42
    assert r.stats["style_errors_count"] == 1

    warnings = [(e.line, e.text) for e in r.warnings]
    assert warnings == [(9, "duplicate symbol"), (1, "unrecognized symbol")]

    errors = [e.text for e in r.errors]
    assert errors == ["missing .nlo file", "Input style error: legacy option"]


def test_nomencl_style_error_without_continuation() -> None:
    """标题后紧跟下一个标题（无 ``--`` 续行）时不能吞掉后一条。"""
    text = "** Input style error (file = a.ist, line = 20):\n** Input style error (file = a.ist, line = 21):\n"
    r = NomenclParser(root_file="main.tex").parse(text)
    assert [e.line for e in r.errors] == [20, 21]
