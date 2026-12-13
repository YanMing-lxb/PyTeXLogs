"""0.6.5 engine/parser 一致性硬化：jobname、临时目录、路径消费与文本归一化。"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

from pytexlogs.core.engine import _infer_jobname, run_pipeline
from pytexlogs.core.manager import LogParserManager
from pytexlogs.core.models import BaseLogParser, ParsedLog
from pytexlogs.core.refs import RefChangeTracker
from pytexlogs.core.registry import LogParserRegistry
from pytexlogs.core.state import ProjectStateStore
from pytexlogs.parsers.glossaries import GlossariesParser
from pytexlogs.parsers.latex import LatexLogParser

_LOG = (
    "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"
    "entering extended mode\n"
    "(./main.tex\n"
    "! Undefined control sequence.\n"
    "l.5 \\badcmd\n"
)


def test_infer_jobname_prefers_largest_log(tmp_path: Path) -> None:
    """z.log 比 a.log 大时必须选 z，而不是字母序第一个。"""
    (tmp_path / "a.log").write_text("small\n", encoding="utf-8")
    (tmp_path / "z.log").write_text(_LOG * 20, encoding="utf-8")

    report = run_pipeline(
        auxdir=tmp_path,
        print_terminal=False,
        steps=["pdflatex"],
    )

    assert report.jobname == "z"


def test_infer_jobname_prefers_main_tex(tmp_path: Path) -> None:
    """无 .log 回退扫描 .tex 时，main.tex 比字母序靠前的候选更优先。"""
    (tmp_path / "aaa.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (tmp_path / "main.tex").write_text("\\documentclass{report}\n", encoding="utf-8")

    assert _infer_jobname(tmp_path, None) == "main"


def test_infer_jobname_skips_non_documentclass(tmp_path: Path) -> None:
    """首个候选不含 documentclass 时继续扫描下一个，命中后返回其 stem。"""
    (tmp_path / "aaa.tex").write_text("% 只是注释，没有 documentclass\n", encoding="utf-8")
    (tmp_path / "bbb.tex").write_text("\\documentclass{article}\n", encoding="utf-8")

    assert _infer_jobname(tmp_path, None) == "bbb"


def test_infer_jobname_falls_back_to_first_tex(tmp_path: Path) -> None:
    """所有 .tex 都不含 documentclass 时，兜底字母序第一个的 stem。"""
    (tmp_path / "bbb.tex").write_text("% 注释\n", encoding="utf-8")
    (tmp_path / "aaa.tex").write_text("% 注释\n", encoding="utf-8")

    assert _infer_jobname(tmp_path, None) == "aaa"


def test_no_unused_tempdir_when_auxdir_given(monkeypatch, tmp_path: Path) -> None:
    """auxdir 已给且 jobname 推断失败时，不能创建临时目录替换它。"""
    monkeypatch.setattr("tempfile.mkdtemp", lambda *args, **kwargs: pytest.fail("不应创建临时目录"))

    report = run_pipeline(auxdir=tmp_path, print_terminal=False)

    assert report.auxdir == str(tmp_path)
    assert report.jobname == "pytexlogs_default_job"


class _BrokenParser(BaseLogParser):
    category = "compile"
    importance = "high"

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        raise RuntimeError("parse boom")

    def parse_file(self, log_path: str | Path, root_file: str | None = None) -> ParsedLog:
        raise OSError("read boom")


class _GoodParser(BaseLogParser):
    category = "compile"
    importance = "high"

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        return ParsedLog(raw_text=log_text, entries=[])


class _ErrorParser(BaseLogParser):
    category = "compile"
    importance = "high"

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        raise RuntimeError("parse boom")

    def parse_file(self, log_path: str | Path, root_file: str | None = None) -> ParsedLog:
        raise RuntimeError("read boom")


def test_pipeline_records_errored_steps(tmp_path: Path, monkeypatch) -> None:
    """解析器异常必须进入 PipelineMeta.errored_steps，而不是只留在条目里。"""
    (tmp_path / "main.log").write_text(_LOG, encoding="utf-8")
    registry = LogParserRegistry()
    registry.register("boom", _ErrorParser, log_suffixes=[".log"])
    manager = LogParserManager(registry)
    monkeypatch.setattr(sys.modules["pytexlogs.core.engine"], "LogParserManager", lambda: manager)

    report = run_pipeline(jobname="main", auxdir=tmp_path, steps=["boom"], print_terminal=False)

    assert report.pipeline.errored_steps == ["boom"]
    assert report.tool_results[0].parse_exception
    assert report.tool_results[0].parse_exception["type"] == "RuntimeError"


def test_consumed_path_released_after_failure(tmp_path: Path) -> None:
    """前一个 parser 读失败不能阻止后续 parser 对同一路径的尝试。"""
    (tmp_path / "main.log").write_text(_LOG, encoding="utf-8")
    registry = LogParserRegistry()
    registry.register("broken", _BrokenParser, log_suffixes=[".log"])
    registry.register("good", _GoodParser, log_suffixes=[".log"])
    manager = LogParserManager(registry)

    outcomes = list(
        manager.iter_steps(
            "main",
            tmp_path,
            steps=["broken", "good"],
            dedupe_by_parser=False,
        )
    )

    assert outcomes[0].skipped_reason == "read_error"
    assert outcomes[1].skipped_reason is None
    assert outcomes[1].parsed is not None


def test_directory_named_log_is_not_discovered(tmp_path: Path) -> None:
    """名为 main.log 的目录不能被当成日志文件。"""
    (tmp_path / "main.log").mkdir()
    spec = LogParserRegistry.get_default_registry().lookup("pdflatex")
    assert spec is not None
    assert spec.default_discover("main", tmp_path) is None

    parsed = LatexLogParser().parse_file(tmp_path / "main.log")
    assert parsed.entries == []

    glossary_parsed = GlossariesParser().parse_file(tmp_path / "main.log")
    assert glossary_parsed.entries == []


def test_glossaries_normalizes_crlf_and_bom(tmp_path: Path) -> None:
    """glossaries 的 raw_text 必须与 LaTeX parser 一样去 BOM/CRLF。"""
    raw = "\ufeffWarnings issued: 0\r\n"
    log_path = tmp_path / "main.glg"
    log_path.write_bytes(raw.encode("utf-8"))

    direct = GlossariesParser().parse(raw)
    from_file = GlossariesParser().parse_file(log_path)

    assert direct.raw_text == "Warnings issued: 0\n"
    assert from_file.raw_text == direct.raw_text


def test_glossaries_cr_only_keeps_line_boundaries(tmp_path: Path) -> None:
    """单独 CR 也必须变成换行，不能被删掉后把两条统计粘成一行。"""
    raw = "\ufeffWarnings issued: 0\r## 3 entries accepted, 0 rejected\r"
    log_path = tmp_path / "main.glg"
    log_path.write_bytes(raw.encode("utf-8"))

    direct = GlossariesParser().parse(raw)
    from_file = GlossariesParser().parse_file(log_path)

    assert direct.raw_text == "Warnings issued: 0\n## 3 entries accepted, 0 rejected\n"
    assert from_file.raw_text == direct.raw_text
    assert direct.stats["main_entries"] == 3


def test_state_lock_timeout_returns_false_and_warns(tmp_path: Path, monkeypatch, caplog) -> None:
    """锁超时是降级而不是静默：save_cache 返回 False 且留下 warning。"""
    store = ProjectStateStore(tmp_path, "main", lock_timeout=0.01)
    tracker = RefChangeTracker(tmp_path, "main")
    tracker._store = store
    monkeypatch.setattr(store, "_try_acquire", lambda: False)

    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.state"):
        assert tracker.save_cache(["new-key"]) is False

    assert "跳过本次写入" in caplog.text


def test_unregistered_step_lists_available_steps(tmp_path: Path, caplog) -> None:
    """拼错 step 时 warning 必须列出可用 step，降低第三方 parser 排障成本。"""
    manager = LogParserManager()
    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.manager"):
        list(manager.iter_steps("main", tmp_path, steps=["pdflatexx"]))

    assert "pdflatexx" in caplog.text
    assert "可用 step" in caplog.text
    assert "pdflatex" in caplog.text
