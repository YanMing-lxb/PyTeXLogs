"""C3：step_status 区分工具失败（即使没有可解析日志）。"""

from __future__ import annotations

from pathlib import Path

from pytexlogs import LogLevel
from pytexlogs.core.engine import run_pipeline


def test_failed_step_without_log_becomes_tool_failed_entry(tmp_path: Path) -> None:
    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        steps=["pdflatex"],
        step_status={"pdflatex": "failed", "biber": "ok"},
        print_terminal=False,
    )
    assert report.pipeline.failed_steps == ["pdflatex"]
    assert report.pipeline.step_status == {"pdflatex": "failed", "biber": "ok"}
    entries = [entry for result in report.tool_results for entry in result.entries]
    assert any(entry.rule_id == "tool_failed" and entry.level == LogLevel.ERROR for entry in entries)


def test_ok_steps_do_not_synthesize_entries(tmp_path: Path) -> None:
    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        steps=["pdflatex"],
        step_status={"pdflatex": "ok"},
        print_terminal=False,
    )
    assert report.pipeline.failed_steps == []
    entries = [entry for result in report.tool_results for entry in result.entries]
    assert not any(entry.rule_id == "tool_failed" for entry in entries)
