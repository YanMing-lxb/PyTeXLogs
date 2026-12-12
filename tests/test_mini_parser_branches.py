"""轻量解析器（minted / pythontex / xindy）剩余分支的单元回归。

既有解析样本测试见 ``test_log_parsers.py``；这里补齐高亮计数、``parse(root_file=...)``
显式赋值与 ``parse_file`` 缺失路径的默认统计分支。
"""

from pathlib import Path

from pytexlogs.parsers.asymptote import AsymptoteParser
from pytexlogs.parsers.minted import MintedParser
from pytexlogs.parsers.pythontex import PythontexParser
from pytexlogs.parsers.xindy import XindyParser
from pytexlogs.parsers.xindy_patterns import scan_xindy


def test_minted_highlight_counter_increments() -> None:
    text = "Processing 2 code blocks\nHighlighting main.pygments...\n"
    r = MintedParser(root_file="main.tex").parse(text, root_file="main.tex")
    assert r.stats["code_highlighted"] == 2


def test_pythontex_parse_root_file_overrides_entry_file() -> None:
    r = PythontexParser().parse("Warning (pythontex): old format file\n", root_file="main.tex")
    assert len(r.warnings) == 1
    assert r.warnings[0].file == "main.tex"


def test_xindy_parse_root_file_overrides_entry_file() -> None:
    r = XindyParser(root_file="x.tex").parse("Loading module x\n", root_file="main.tex")
    assert r.stats["modules_loaded"] == 1
    assert r.entries[0].file == "main.tex"


def test_xindy_parse_file_missing_path_returns_default_stats(tmp_path: Path) -> None:
    missing = tmp_path / "main.alg"
    r = XindyParser().parse_file(missing)
    assert r.stats["letter_groups_added"] == 0
    assert r.stats["modules_loaded"] == 0
    assert r.stats["markup_rules"] == 0
    assert r.stats["total_entries"] == 0
    assert r.source_path == str(missing)


def test_asymptote_parse_root_file_overrides_entry_file() -> None:
    r = AsymptoteParser(root_file="x.asy").parse("Error: division by zero\n", root_file="main.tex")
    assert len(r.entries) == 1
    assert r.entries[0].file == "main.tex"


def test_xindy_fallback_entries_count() -> None:
    scan = scan_xindy("processed 24 entries\n")
    assert scan.total_entries == 24
