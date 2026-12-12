"""Biber 解析降级路径的日志回归测试。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from pytexlogs.parsers.biber import BiberParser


def test_parse_bcf_malformed_logs_debug_and_returns_empty(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """损坏的 .bcf 按无 citekey 处理，并留下一条 debug 记录。"""
    bcf = tmp_path / "main.bcf"
    bcf.write_text("<<not valid xml", encoding="utf-8")

    caplog.set_level(logging.DEBUG, logger="pytexlogs.parsers.biber")
    result = BiberParser.parse_bcf(bcf)

    assert result == []
    assert any("bcf parse failed" in record.message for record in caplog.records)


def test_parse_bcf_valid_extracts_citekeys(tmp_path: Path) -> None:
    """正常 .bcf 仍能提取 citekey，回归避免降级改动影响解析。"""
    bcf = tmp_path / "main.bcf"
    bcf.write_text(
        "<bcf><citekey>smith2020</citekey><citekey>doe2019</citekey></bcf>",
        encoding="utf-8",
    )

    result = BiberParser.parse_bcf(bcf)

    assert result == ["smith2020", "doe2019"]
