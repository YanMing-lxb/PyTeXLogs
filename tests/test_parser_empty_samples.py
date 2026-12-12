"""空样本与畸形日志覆盖：各 parser 对空串、纯空白、乱码不崩溃，返回空结构。"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from pytexlogs.parsers.asymptote import AsymptoteParser
from pytexlogs.parsers.biber import BiberParser
from pytexlogs.parsers.bibtex import BibtexParser
from pytexlogs.parsers.glossaries import GlossariesParser
from pytexlogs.parsers.latex import LatexLogParser
from pytexlogs.parsers.makeindex import MakeindexParser
from pytexlogs.parsers.minted import MintedParser
from pytexlogs.parsers.nomencl import NomenclParser
from pytexlogs.parsers.pythontex import PythontexParser
from pytexlogs.parsers.xindy import XindyParser

PARSERS: list[tuple[str, Any]] = [
    ("latex", LatexLogParser),
    ("bibtex", BibtexParser),
    ("biber", BiberParser),
    ("makeindex", MakeindexParser),
    ("xindy", XindyParser),
    ("asymptote", AsymptoteParser),
    ("minted", MintedParser),
    ("pythontex", PythontexParser),
    ("glossaries", GlossariesParser),
    ("nomencl", NomenclParser),
]

SAMPLES: list[tuple[str, str]] = [
    ("empty", ""),
    ("whitespace", "\n\t   \r\n  \n"),
    ("garbled", "ÿ\xfe\x80? 乱码片段 \xc3\x28 剩余"),
]


@pytest.mark.parametrize("parser_name, parser_cls", PARSERS)
@pytest.mark.parametrize("sample_name, text", SAMPLES)
def test_parser_empty_sample_does_not_crash(
    parser_name: str,
    parser_cls: Any,
    sample_name: str,
    text: str,
) -> None:
    """空串/纯空白/乱码解析后必须返回 ParsedLog，条目与统计为合法空结构。"""
    result = parser_cls().parse(text)

    assert result.entries == []
    assert isinstance(result.stats, dict)
    assert isinstance(result.raw_text, str)


@pytest.mark.parametrize("parser_name, parser_cls", PARSERS)
def test_parser_deep_braces_line_is_linear(parser_name: str, parser_cls: Any) -> None:
    """超长深花括号行不应触发指数回溯；在宽松时限内返回即可。"""
    stress = "{" * 2000 + "! Undefined control sequence." + "}" * 2000
    started = time.perf_counter()
    result = parser_cls().parse(stress)
    elapsed = time.perf_counter() - started

    assert result.entries == [] or isinstance(result.entries, list)
    assert elapsed < 5.0, f"{parser_name} 深花括号行耗时 {elapsed:.2f}s，疑似正则回溯"


def test_latex_repeated_lines_are_linear() -> None:
    """数千行重复警告/引用行线性解析，不累积回溯开销。"""
    line = "Undefined reference `sec:intro' on page 1\n"
    stress = line * 2000
    started = time.perf_counter()
    result = LatexLogParser().parse(stress)
    elapsed = time.perf_counter() - started

    assert len(result.entries) >= 0
    assert elapsed < 5.0, f"重复行解析耗时 {elapsed:.2f}s，疑似正则回溯"


def test_parse_file_garbled_bytes_does_not_crash(tmp_path: Path) -> None:
    """含非法字节的日志文件经多编码兜底读取后，解析不崩溃。"""
    log = tmp_path / "main.log"
    log.write_bytes(b"\xff\xfe bad bytes \xc3\x28 \x80 \x90\n! Undefined control sequence.\n")

    result = LatexLogParser().parse_file(str(log))

    assert isinstance(result.entries, list)
    assert isinstance(result.stats, dict)
