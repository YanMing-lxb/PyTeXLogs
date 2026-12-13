"""第 4 轮聚合口径回归（任务 19）。

``core.stats.aggregate_stats`` 口径：
- category / parser 按**条目数**聚合（不是工具结果 +1）；
- level 动态包含 font / graphic / page 等全部等级，不写死四档。
"""

from _entry_helpers import make_entry

from pytexlogs import ToolResultReport
from pytexlogs.core.stats import aggregate_stats


def _results() -> list[ToolResultReport]:
    return [
        ToolResultReport(
            tool_name="pdflatex",
            category="compile",
            entries=[
                make_entry("error", "a.tex", 1, "e1"),
                make_entry("error", "a.tex", 2, "e2"),
                make_entry("font", "a.tex", 3, "f1"),
            ],
            stats={"entries_count": 3, "error": 2, "font": 1},
        ),
        ToolResultReport(
            tool_name="bibtex",
            category="bibliography",
            entries=[
                make_entry("warning", "refs.bib", 10, "w1"),
                make_entry("graphic", "refs.bib", 20, "g1"),
            ],
            stats={"entries_count": 2, "warning": 1, "graphic": 1},
        ),
    ]


def test_category_matches_entry_count() -> None:
    """category 按条目数：compile=3、bibliography=2（不是两个工具各 +1）。"""
    stats = aggregate_stats(_results(), group_by="category")
    assert stats == {"compile": 3, "bibliography": 2}


def test_parser_matches_entry_count() -> None:
    """parser 按条目数：pdflatex=3、bibtex=2。"""
    stats = aggregate_stats(_results(), group_by="parser")
    assert stats == {"pdflatex": 3, "bibtex": 2}


def test_level_includes_font_graphic_and_matches_easy() -> None:
    """level 动态覆盖 font/graphic；口径数字稳定。"""
    stats = aggregate_stats(_results(), group_by="level")
    assert stats == {"error": 2, "font": 1, "warning": 1, "graphic": 1}
