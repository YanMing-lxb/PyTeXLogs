"""0.6.5 F-21：索引/符号表解析器的缓存扩展与 parity。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs.core import parse_cache
from pytexlogs.parsers.bibtex import BibtexParser
from pytexlogs.parsers.makeindex import MakeindexParser
from pytexlogs.parsers.nomencl import NomenclParser

MAKEINDEX_TEXT = """\
## 12 lines read
## 3 entries accepted, 0 rejected
## 1 warnings issued
Warning line 7: duplicate ignored
** Input style error (file = main.ist, line = 36):
   -- Unknown specifier lethead_prefix.
done (12 lines written, 0 warnings)
"""

NOMENCL_TEXT = """\
## 4 entries accepted, 1 rejected
** Input style error (file = main.nlo, line = 12):
   -- Unknown specifier lethead_prefix.
Warning line 4: bad sort key
!! missing sort key
"""


@pytest.mark.parametrize(
    ("parser_cls", "text"),
    [(MakeindexParser, MAKEINDEX_TEXT), (NomenclParser, NOMENCL_TEXT)],
)
def test_cache_parity(parser_cls: type, text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存开/关的条目与统计完全一致，且第二次调用确实命中缓存。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    log_path = tmp_path / "main.log"
    log_path.write_text(text, encoding="utf-8")

    monkeypatch.setenv("PYTEXLOGS_NO_CACHE", "1")
    cold = parser_cls("main.tex").parse_file(log_path)

    monkeypatch.delenv("PYTEXLOGS_NO_CACHE")
    warm = parser_cls("main.tex").parse_file(log_path)
    assert list(parse_cache.cache_dir().glob("*.json")), "首次解析应写入缓存"

    def _miss(*args: object, **kwargs: object) -> None:
        pytest.fail("缓存未命中：parse() 不应被再次调用")

    monkeypatch.setattr(parser_cls, "parse", _miss)
    hit = parser_cls("main.tex").parse_file(log_path)

    assert hit.entries == cold.entries
    assert hit.stats == cold.stats
    assert hit.raw_text == cold.raw_text
    assert hit.tool_name == cold.tool_name
    assert hit.category == cold.category
    assert hit.importance == cold.importance
    assert warm.entries == cold.entries


@pytest.mark.parametrize("parser_cls", [MakeindexParser, NomenclParser])
def test_cache_preserves_line_zero(parser_cls: type, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """line=0 是合法行号，缓存命中不能把它改写成 1。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    log_path = tmp_path / "main.log"
    log_path.write_text("Warning line 0: line-zero warning\n", encoding="utf-8")

    monkeypatch.setenv("PYTEXLOGS_NO_CACHE", "1")
    cold = parser_cls("main.tex").parse_file(log_path)
    monkeypatch.delenv("PYTEXLOGS_NO_CACHE")
    warm = parser_cls("main.tex").parse_file(log_path)

    assert cold.entries[0].line == 0
    assert warm.entries == cold.entries


def test_bibtex_stays_uncached_due_to_sibling_path_probe() -> None:
    """BibTeX 输出依赖同目录候选文件是否存在，不能只按日志指纹缓存。"""
    assert BibtexParser.cacheable is False
