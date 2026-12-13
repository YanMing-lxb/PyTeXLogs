"""报告回读、状态锁与解析缓存的降级路径回归。"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from pytexlogs import (
    LogEntry,
    LogLevel,
    ParsedLog,
    ParsedPipelineReport,
    ProjectStateStore,
    ToolResult,
    ToolResultReport,
    ToolResultStats,
)
from pytexlogs.core import cache, report
from pytexlogs.core.models import REPORT_SCHEMA_VERSION, report_to_issues


def _entry(text: str = "boom", level: LogLevel = LogLevel.ERROR) -> LogEntry:
    return LogEntry(level=level, file="main.tex", line=1, text=text)


def test_entry_key_rule_branch() -> None:
    """rule_id 存在时返回规则键 + 旧文本键两项，供任一命中判定。"""
    keys = report.entry_key("error", "main.tex", 1, "msg", rule_id="undefined_control_sequence")

    assert keys[0] == "rule|error|main.tex|undefined_control_sequence"
    assert keys[1] == "text|error|main.tex|msg"


def test_dict_to_report_unknown_level_and_unknown_field(caplog: pytest.LogCaptureFixture) -> None:
    """未知等级降级 info；未知字段收进 custom_fields 而不是丢失。"""
    payload = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "unknown_top_field": {"keep": True},
        "tool_results": [
            {
                "tool_name": "x",
                "category": "compile",
                "entries": [{"level": "not-a-level", "file": "a.tex", "line": 1, "text": "bad level"}],
            }
        ],
    }

    with caplog.at_level("WARNING", logger="pytexlogs.core.report"):
        parsed = report.dict_to_report(payload)

    assert parsed.tool_results[0].entries[0].level == LogLevel.INFO
    assert parsed.custom_fields["unknown_top_field"] == {"keep": True}
    assert "未知等级" in caplog.text


def test_load_report_accepts_future_schema_with_warning(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """高于当前版本的报告只告警，不拒绝。"""
    path = tmp_path / "future.json"
    path.write_text(json.dumps({"schema_version": REPORT_SCHEMA_VERSION + 1}), encoding="utf-8")

    with caplog.at_level("WARNING", logger="pytexlogs.core.report"):
        parsed = report.load_report(path)

    assert isinstance(parsed, ParsedPipelineReport)
    assert "高于当前" in caplog.text


def test_write_report_cleans_tmp_after_serialization_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """序列化失败要返回 None 并删除半截临时文件。"""
    from pytexlogs.exporters import json as exporter

    def _boom(_report: ParsedPipelineReport) -> dict[str, object]:
        raise RuntimeError("serialize failed")

    monkeypatch.setattr(exporter, "report_to_dict", _boom)
    out = tmp_path / "reports" / "main.json"

    assert report.write_report(ParsedPipelineReport(), out) is None
    assert not list(out.parent.glob(".*.tmp"))


def test_stale_lock_is_broken_and_reacquired(tmp_path: Path) -> None:
    """超过 30 秒的锁视为进程遗留，必须清理后重新获取。"""
    store = ProjectStateStore(tmp_path, "main", lock_timeout=0.05)
    store.lock_path.write_text("held", encoding="utf-8")
    old = time.time() - 60
    os.utime(store.lock_path, (old, old))

    assert store._try_acquire() is True
    assert store.lock_path.exists()
    store.lock_path.unlink(missing_ok=True)


def test_break_stale_lock_missing_file_is_noop(tmp_path: Path) -> None:
    """锁文件不存在时 _break_stale_lock 直接返回。"""
    store = ProjectStateStore(tmp_path, "main")

    store._break_stale_lock()

    assert not store.lock_path.exists()


def test_atomic_write_failure_cleans_temp_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """fsync 失败时 update_namespace 返回 False，且不留下临时文件。"""
    store = ProjectStateStore(tmp_path, "main")

    def _boom(_fd: int) -> None:
        raise OSError("fsync failed")

    monkeypatch.setattr(os, "fsync", _boom)

    assert store.update_namespace("caller", value=1) is False
    assert not list(tmp_path.glob(".*.tmp"))


def test_lock_timeout_returns_false_without_writing(tmp_path: Path) -> None:
    """锁被占用且超时为 0 时放弃写入，状态文件保持原样。"""
    store = ProjectStateStore(tmp_path, "main", lock_timeout=0)
    store.lock_path.write_text("held", encoding="utf-8")

    try:
        assert store.update_namespace("caller", value=1) is False
        assert not store.path.exists()
    finally:
        store.lock_path.unlink(missing_ok=True)


def test_cached_int_helpers_tolerate_missing_and_garbage() -> None:
    """缓存字段缺失/非法时回落 1 / None，0 是合法行号不能被 or 吞掉。"""
    assert cache._cached_line(None) == 1
    assert cache._cached_line("garbage") == 1
    assert cache._cached_line("0") == 0
    assert cache._cached_optional_int(None) is None
    assert cache._cached_optional_int("garbage") is None
    assert cache._cached_optional_int("0") == 0


def test_memo_store_evicts_oldest_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """memo 达到上限后按插入顺序淘汰最旧一条。"""
    monkeypatch.setattr(cache, "_MEMO_MAX", 2)
    cache._MEMO.clear()

    try:
        for index in range(3):
            log = tmp_path / f"log{index}.log"
            log.write_text("x" * (index + 1), encoding="utf-8")
            cache.memo_store(
                log,
                root_file="main.tex",
                parser_id="p",
                result=ParsedLog(),
                stat_result=log.stat(),
                fingerprint=f"fp{index}",
            )

        assert len(cache._MEMO) == 2
        assert all(Path(key[0]).name != "log0.log" for key in cache._MEMO)
    finally:
        cache._MEMO.clear()


def test_cache_load_rejects_changed_stat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """文件在读取后发生变化时，旧缓存必须视为未命中。"""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    cache.clear_cache()

    log = tmp_path / "main.log"
    log.write_text("a" * 64, encoding="utf-8")
    before = log.stat()
    result = ParsedLog(entries=[], raw_text="a" * 64, tool_name="latex", category="compile", importance="high")
    cache.store(log, root_file="main.tex", parser_id="p", result=result, stat_result=before, fingerprint="fp")

    log.write_text("b" * 64, encoding="utf-8")
    os.utime(log, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))

    assert cache.load(log, root_file="main.tex", parser_id="p", stat_result=before, fingerprint="fp") is None


def test_cache_store_rejects_changed_stat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """解析完成后文件已变化时不得写缓存，避免旧结果挂到新 stat。"""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("PYTEXLOGS_CACHE_MIN_KB", "0")
    cache.clear_cache()

    log = tmp_path / "main.log"
    log.write_text("a" * 64, encoding="utf-8")
    before = log.stat()
    log.write_text("b" * 80, encoding="utf-8")
    result = ParsedLog(entries=[], raw_text="a" * 64, tool_name="latex", category="compile", importance="high")

    cache.store(log, root_file="main.tex", parser_id="p", result=result, stat_result=before, fingerprint="fp")

    assert not list(cache_dir.glob("*.json"))


def test_prune_below_limits_returns_early(tmp_path: Path) -> None:
    """目录未超文件数/体积上限时 prune 直接返回。"""
    empty = tmp_path / "cache"
    empty.mkdir()

    cache._prune(empty)

    assert list(empty.iterdir()) == []


def test_cache_dir_defaults_to_localappdata_for_win32(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """未显式覆盖目录时，win32 分支读取 LOCALAPPDATA。"""
    monkeypatch.delenv("PYTEXLOGS_CACHE_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(cache.sys, "platform", "win32")

    assert cache.cache_dir() == tmp_path / "pytexlogs" / "parse"


def test_model_is_empty_properties_and_dunder_lt() -> None:
    """ParsedLog/ToolResult 的 is_empty 与 LogLevel 的非同类比较契约。"""
    assert ParsedLog().is_empty is True
    assert ParsedLog(entries=[_entry()]).is_empty is False
    assert ToolResult().is_empty is True
    assert ToolResult(raw_text="x").is_empty is False
    assert LogLevel.INFO.__lt__(3) is NotImplemented  # type: ignore[arg-type]


def test_report_to_issues_accepts_tool_result_and_report() -> None:
    """公共 report_to_issues 必须支持 ToolResult 与 ToolResultReport 两种容器。"""
    tool = ToolResult(
        tool_name="pdflatex",
        category="compile",
        entries=[_entry()],
        stats=ToolResultStats(entries_count=1, stats={}),
    )
    tool_report = ToolResultReport(tool_name="pdflatex", category="compile", entries=[_entry()])

    assert report_to_issues(tool)[0]["text"] == "boom"
    assert report_to_issues(tool_report)[0]["text"] == "boom"
