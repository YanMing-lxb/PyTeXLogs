"""Round 10 回归：默认报告落盘位置与条目转换点恒等语义。"""

import json
from pathlib import Path

import pytest

from pytexlogs import LogEntry, LogLevel, run_pipeline
from pytexlogs.core.engine import _entry_to_report


def test_default_report_written_to_cwd_when_auxdir_is_ephemeral(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不传 auxdir 时 finally 会删掉临时目录，报告必须落在 cwd。"""
    monkeypatch.chdir(tmp_path)

    report = run_pipeline(
        jobname="main",
        print_terminal=False,
        write_report_file=True,
    )

    report_path = Path(report.report_write.path or "")
    try:
        assert report_path.exists()
        assert report_path.parent.resolve() == tmp_path.resolve()
        assert report_path.name == "main.pytexlogs-report.json"
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        assert payload["jobname"] == "main"
    finally:
        # cwd 就是 tmp_path，但显式删除，避免测试依赖 tmp_path 清理。
        report_path.unlink(missing_ok=True)


def test_default_report_written_to_auxdir_when_auxdir_is_real(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("! Undefined control sequence.\nl.5 \\badcmd\n", encoding="utf-8")

    report = run_pipeline(auxdir=tmp_path, print_terminal=False, write_report_file=True)

    report_path = Path(report.report_write.path or "")
    try:
        assert report_path == tmp_path / "main.pytexlogs-report.json"
        assert report_path.exists()
    finally:
        report_path.unlink(missing_ok=True)


def test_report_write_failure_still_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """显式 report_path 写入失败时通过 ``report.report_write`` 暴露原因。"""
    monkeypatch.chdir(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")

    report = run_pipeline(
        jobname="main",
        print_terminal=False,
        write_report_file=True,
        report_path=blocker / "sub" / "report.json",
    )

    assert "_report_path" not in report.custom_fields
    assert report.report_write.error


def test_entry_to_report_returns_same_entry_and_fills_rule_id() -> None:
    entry = LogEntry(
        level=LogLevel.ERROR,
        file="a.tex",
        line=12,
        text="! Undefined control sequence.",
    )
    result = _entry_to_report(entry, tool_name="latex")
    assert result is entry
    assert result.rule_id == "undefined_control"

    existing = LogEntry(level=LogLevel.WARNING, file="a.tex", line=1, text="x", rule_id="keep_me")
    again = _entry_to_report(existing, tool_name="latex")
    assert again is existing
    assert again.rule_id == "keep_me"


def test_pipeline_meta_exposes_stage_timings(tmp_path: Path) -> None:
    """0.6.4：解析/引用/渲染三段可分别读取，``duration_ms`` 仍是解析段。"""
    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        write_report_file=False,
    )
    pipeline = report.pipeline
    assert pipeline.parse_ms == pipeline.duration_ms
    assert pipeline.parse_ms >= 0
    assert pipeline.refs_ms >= 0
    assert pipeline.render_ms == 0  # 未渲染终端时保持默认值
