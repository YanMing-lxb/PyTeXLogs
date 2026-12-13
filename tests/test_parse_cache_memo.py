"""进程内 memo：同一次构建内重复解析未改动日志时命中内存缓存。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs.core import cache
from pytexlogs.core.models import BaseLogParser, LogEntry, LogLevel, ParsedLog
from pytexlogs.parsers.biber import BiberParser
from pytexlogs.parsers.bibtex import BibtexParser
from pytexlogs.parsers.latex import LatexLogParser


class _SpyParser(BaseLogParser):
    """计数型纯文本解析器；``cacheable=True`` 走 memo 路径。"""

    cacheable = True

    def __init__(self, root_file: str | None = None) -> None:
        super().__init__(root_file)
        self.parse_calls = 0

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        self.parse_calls += 1
        return ParsedLog(
            entries=[LogEntry(level=LogLevel.ERROR, file="x.tex", line=1, text=log_text.strip())],
            raw_text=log_text,
            tool_name="spy",
        )


def test_second_parse_hits_memo_without_reparse(tmp_path: Path) -> None:
    cache.clear_cache()
    path = tmp_path / "main.log"
    path.write_text("! Spy error.\n", encoding="utf-8")

    parser = _SpyParser()
    first = parser.parse_file(path)
    second = parser.parse_file(path)

    assert parser.parse_calls == 1
    assert first.entries == second.entries
    assert second.raw_text == first.raw_text


def test_memo_misses_when_content_changes(tmp_path: Path) -> None:
    cache.clear_cache()
    path = tmp_path / "main.log"
    path.write_text("! Old error.\n", encoding="utf-8")

    parser = _SpyParser()
    parser.parse_file(path)
    path.write_text("! New error, different body.\n", encoding="utf-8")
    parser.parse_file(path)

    assert parser.parse_calls == 2


def test_memo_disabled_by_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache.clear_cache()
    monkeypatch.setenv("PYTEXLOGS_NO_CACHE", "1")
    path = tmp_path / "main.log"
    path.write_text("! Spy error.\n", encoding="utf-8")

    parser = _SpyParser()
    parser.parse_file(path)
    parser.parse_file(path)

    assert parser.parse_calls == 2


def test_sibling_dependent_parsers_stay_uncacheable() -> None:
    assert BibtexParser().cacheable is False
    assert BiberParser().cacheable is False
    assert LatexLogParser().cacheable is True
