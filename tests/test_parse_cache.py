"""解析结果磁盘缓存的契约测试."""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path

import pytest

from pytexlogs.core import parse_cache
from pytexlogs.core.models import ParsedLog
from pytexlogs.easy import parse_log_file
from pytexlogs.parsers.latex import LatexLogParser

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"


@pytest.fixture()
def log_copy(tmp_path: Path) -> Path:
    target = tmp_path / "main.log"
    shutil.copyfile(FIXTURE, target)
    return target


def _cache_files() -> list[Path]:
    return sorted(parse_cache.cache_dir().glob("*.json"))


def test_second_parse_hits_cache_and_matches(log_copy: Path) -> None:
    parse_cache.clear_cache()
    first = parse_log_file(log_copy)
    files = _cache_files()
    assert files, "首次解析应写入缓存"
    second = parse_log_file(log_copy)
    assert first.entries == second.entries
    assert first.stats == second.stats
    assert first.tool_name == second.tool_name
    assert first.source_path == second.source_path == str(log_copy)
    # 缓存不保存 raw_text，命中后仍从文件读取，语义保持一致。
    assert second.raw_text == first.raw_text


def test_cache_preserves_new_structured_entry_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存命中不能丢掉 rule_id / line_end / page / metrics / context。"""
    path = tmp_path / "main.log"
    path.write_text(
        "Overfull \\hbox (12.5pt too wide) in paragraph at lines 10--12\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_cache.clear_cache()

    first = parse_log_file(path)
    second = parse_log_file(path)

    assert first.entries
    assert first.entries == second.entries
    assert second.entries[0].rule_id == "overfull_hbox"
    assert second.entries[0].line_end == 12
    assert second.entries[0].metrics == {"kind": "hbox", "magnitude_pt": 12.5}


def test_cache_hit_keeps_crlf_raw_text_semantics(tmp_path: Path) -> None:
    """缓存命中也要复用 LaTeX 的 BOM/CRLF 归一化，不能只在冷解析时做。"""
    path = tmp_path / "main.log"
    path.write_bytes(b"This is pdfTeX\r\n! Undefined control sequence.\r\nl.3 \\bad\r\n")
    parse_cache.clear_cache()

    first = parse_log_file(path)
    second = parse_log_file(path)

    assert first.raw_text == second.raw_text
    assert [(e.level, e.file, e.line, e.text) for e in first.entries] == [
        (e.level, e.file, e.line, e.text) for e in second.entries
    ]


def test_cache_does_not_store_result_if_log_changes_during_parse(tmp_path: Path) -> None:
    """解析完成后日志被改写时，不能把旧结果写到新缓存键下。

    新旧文本等长、改写后再把 mtime 还原到解析前，刻意制造“size 与 mtime_ns
    都不变”的统计碰撞；此时内容哈希必须能识别变更，不能让旧结果被二次命中。
    """
    path = tmp_path / "main.log"
    path.write_text("This is pdfTeX\n! Old error.\nl.1 \\old\n", encoding="utf-8")
    parse_cache.clear_cache()

    class MutatingParser(LatexLogParser):
        def parse(self, log_text: str, root_file: str | None = None):
            result = super().parse(log_text, root_file)
            target = Path(self._source_path_hint)
            if "! Old" in target.read_text(encoding="utf-8"):
                before = target.stat()
                target.write_text("This is pdfTeX\n! New error.\nl.2 \\new\n", encoding="utf-8")
                # 还原时间戳，模拟文件系统时间戳未推进的同尺寸原地改写。
                os.utime(target, (before.st_atime, before.st_mtime))
            return result

    MutatingParser().parse_file(path)
    second = MutatingParser().parse_file(path)

    assert [entry.text for entry in second.entries] == ["New error."]


def test_mtime_change_invalidates(log_copy: Path) -> None:
    parse_cache.clear_cache()
    parse_log_file(log_copy)
    before = len(_cache_files())
    os.utime(log_copy, (time.time() + 5, time.time() + 5))
    parse_log_file(log_copy)
    assert len(_cache_files()) > before


def test_disable_switch_writes_nothing(log_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parse_cache.clear_cache()
    monkeypatch.setenv("PYTEXLOGS_NO_CACHE", "1")
    result = parse_log_file(log_copy)
    assert result.entries
    assert _cache_files() == []


def test_corrupted_cache_falls_back(log_copy: Path) -> None:
    parse_cache.clear_cache()
    expected = parse_log_file(log_copy)
    target = _cache_files()[0]
    target.write_text("{not json", encoding="utf-8")
    actual = parse_log_file(log_copy)
    assert len(actual.entries) == len(expected.entries)


def test_cache_file_is_compact_json(log_copy: Path) -> None:
    parse_cache.clear_cache()
    parse_log_file(log_copy)
    payload = json.loads(_cache_files()[0].read_text(encoding="utf-8"))
    assert "raw_text" not in payload
    assert payload["signature"]["size"] == log_copy.stat().st_size


def test_clear_cache_removes_files(log_copy: Path) -> None:
    parse_cache.clear_cache()
    parse_log_file(log_copy)
    assert parse_cache.clear_cache() >= 1
    assert _cache_files() == []


def test_non_cacheable_parser_still_works(tmp_path: Path) -> None:
    """非缓存解析器（如 bibtex）仍走原路径，不因缓存改造改变行为。"""
    blg = tmp_path / "main.blg"
    blg.write_text("This is BibTeX, Version 0.99d\n", encoding="utf-8")
    parse_cache.clear_cache()
    result = parse_log_file(blg)
    assert result.tool_name == "bibtex"
    assert _cache_files() == []


def test_small_log_not_written_by_default(log_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """默认 128 KB 阈值下，小日志不写缓存，避免每轮构建白付写入成本。"""
    parse_cache.clear_cache()
    monkeypatch.delenv("PYTEXLOGS_CACHE_MIN_KB", raising=False)
    assert log_copy.stat().st_size < parse_cache.cache_min_bytes()
    parse_log_file(log_copy)
    assert _cache_files() == []


def test_min_size_env_override(log_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """阈值环境变量可双向覆盖：调高后不写，调回 0 后恢复写入。"""
    parse_cache.clear_cache()
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "1024")
    parse_log_file(log_copy)
    assert _cache_files() == []
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_log_file(log_copy)
    assert len(_cache_files()) == 1


def test_invalid_min_size_falls_back(log_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """非法或负阈值回落默认值，而不是让缓存整体失效。"""
    for value in ("abc", "-5", ""):
        parse_cache.clear_cache()
        monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", value)
        assert parse_cache.cache_min_bytes() == 128 * 1024
        parse_log_file(log_copy)
        assert _cache_files() == []


def test_existing_cache_still_hits_below_threshold(log_copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """阈值只限制写入：已有缓存仍可命中，读取始终比重解析便宜。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_cache.clear_cache()
    first = parse_log_file(log_copy)
    files = _cache_files()
    assert len(files) == 1
    cached_mtime = files[0].stat().st_mtime_ns

    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "1024")
    second = parse_log_file(log_copy)
    assert [e.text for e in first.entries] == [e.text for e in second.entries]
    assert len(_cache_files()) == 1
    assert _cache_files()[0].stat().st_mtime_ns == cached_mtime


def test_cache_max_bytes_env_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    """体积上限支持 MB 覆盖、0 表示不限，非法值回落默认 64 MB。"""
    default = 64 * 1024 * 1024
    monkeypatch.delenv("PYTEXLOGS_CACHE_MAX_MB", raising=False)
    assert parse_cache.cache_max_bytes() == default
    monkeypatch.setenv("PYTEXLOGS_CACHE_MAX_MB", "abc")
    assert parse_cache.cache_max_bytes() == default
    monkeypatch.setenv("PYTEXLOGS_CACHE_MAX_MB", "-1")
    assert parse_cache.cache_max_bytes() == default
    monkeypatch.setenv("PYTEXLOGS_CACHE_MAX_MB", "8")
    assert parse_cache.cache_max_bytes() == 8 * 1024 * 1024
    monkeypatch.setenv("PYTEXLOGS_CACHE_MAX_MB", "0")
    assert parse_cache.cache_max_bytes() == 0


def test_same_size_and_mtime_do_not_collide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缓存键必须含绝对路径：同大小、同 mtime 的不同日志不能互相命中。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_cache.clear_cache()
    first = tmp_path / "a.log"
    second = tmp_path / "b.log"
    first.write_text("! LaTeX Error: File `aaa.sty' not found.\n", encoding="utf-8")
    second.write_text("! LaTeX Error: File `bbb.sty' not found.\n", encoding="utf-8")
    assert first.stat().st_size == second.stat().st_size
    stamp = 1_700_000_000
    os.utime(first, (stamp, stamp))
    os.utime(second, (stamp, stamp))

    first_text = " ".join(entry.text for entry in parse_log_file(first).entries)
    second_text = " ".join(entry.text for entry in parse_log_file(second).entries)
    assert "aaa.sty" in first_text
    assert "bbb.sty" in second_text
    assert len(_cache_files()) == 2


def test_prune_respects_byte_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """超出体积预算时按 mtime 从旧到新淘汰，只保留最新的若干份。"""
    for index in range(3):
        target = tmp_path / f"{index}.json"
        target.write_bytes(b"x" * 600)
        stamp = time.time() + index
        os.utime(target, (stamp, stamp))
    monkeypatch.setattr(parse_cache, "_MAX_FILES", 128)
    monkeypatch.setattr(parse_cache, "_DEFAULT_MAX_BYTES", 1000)
    monkeypatch.delenv("PYTEXLOGS_CACHE_MAX_MB", raising=False)
    parse_cache._prune(tmp_path)
    assert sorted(p.name for p in tmp_path.glob("*.json")) == ["2.json"]


def test_prune_respects_file_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """文件数上限仍然生效，与体积预算同时约束。"""
    for index in range(4):
        target = tmp_path / f"{index}.json"
        target.write_bytes(b"x" * 10)
        stamp = time.time() + index
        os.utime(target, (stamp, stamp))
    monkeypatch.setattr(parse_cache, "_MAX_FILES", 2)
    monkeypatch.setattr(parse_cache, "_DEFAULT_MAX_BYTES", 64 * 1024 * 1024)
    monkeypatch.delenv("PYTEXLOGS_CACHE_MAX_MB", raising=False)
    parse_cache._prune(tmp_path)
    assert sorted(p.name for p in tmp_path.glob("*.json")) == ["2.json", "3.json"]


def test_below_threshold_prune_is_not_invoked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """未超文件数/体积上限时，写入不再全目录 glob+stat 触发淘汰。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    monkeypatch.setenv("PYTEXLOGS_CACHE_MAX_MB", "64")
    parse_cache.clear_cache()
    calls: list[Path] = []
    monkeypatch.setattr(parse_cache, "_prune", lambda directory: calls.append(directory))

    for index in range(3):
        log = tmp_path / f"main{index}.log"
        log.write_text(f"! Error {index}\n", encoding="utf-8")
        result = ParsedLog(tool_name="latex", source_path=str(log))
        parse_cache.store(log, root_file="", parser_id="latex", result=result)

    assert calls == []
    assert len(_cache_files()) == 3


def test_overwrite_keeps_ledger_count_and_size(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一签名重复写入覆盖既有缓存，记账数量不重复增加，体积按新文件计。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_cache.clear_cache()
    log = tmp_path / "main.log"
    log.write_text("! First error.\n", encoding="utf-8")
    result = ParsedLog(tool_name="latex", source_path=str(log))
    # 同一文件连续解析两次：签名不变，第二次覆盖既有缓存文件。
    parse_cache.store(log, root_file="", parser_id="latex", result=result)
    parse_cache.store(log, root_file="", parser_id="latex", result=result)

    key = parse_cache._ledger_key(parse_cache.cache_dir())
    count, total = parse_cache._ledger[key]
    cached = list(parse_cache.cache_dir().glob("*.json"))
    assert count == 1
    assert len(cached) == 1
    assert total == cached[0].stat().st_size


def test_over_threshold_invokes_prune(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """超体积预算时记账触发淘汰；淘汰后记账按真实目录重建。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    monkeypatch.setattr(parse_cache, "_MAX_FILES", 128)
    monkeypatch.setattr(parse_cache, "_DEFAULT_MAX_BYTES", 120)
    monkeypatch.delenv("PYTEXLOGS_CACHE_MAX_MB", raising=False)
    parse_cache.clear_cache()
    calls: list[Path] = []
    monkeypatch.setattr(parse_cache, "_prune", lambda directory: calls.append(directory))

    for index in range(3):
        log = tmp_path / f"main{index}.log"
        log.write_bytes(b"x" * 600)
        result = ParsedLog(tool_name="latex", source_path=str(log))
        parse_cache.store(log, root_file="", parser_id="latex", result=result)

    assert calls, "超体积预算应触发淘汰"
    assert all(directory == parse_cache.cache_dir() for directory in calls)
    count, total = parse_cache._ledger[parse_cache._ledger_key(parse_cache.cache_dir())]
    assert count <= 128


def test_cache_failure_logs_debug_and_still_misses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """缓存损坏降级为未命中时，留下一条带异常类型的 debug 记录。"""
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    parse_cache.clear_cache()
    log = tmp_path / "main.log"
    log.write_text("! First error.\n", encoding="utf-8")
    result = ParsedLog(tool_name="latex", source_path=str(log))
    parse_cache.store(log, root_file="", parser_id="latex", result=result)
    target = _cache_files()[0]
    target.write_text("{not json", encoding="utf-8")

    caplog.set_level(logging.DEBUG, logger="pytexlogs.core.parse_cache")
    hit = parse_cache.load(log, root_file="", parser_id="latex", fingerprint="")

    assert hit is None
    assert any("cache load miss" in record.message for record in caplog.records)
