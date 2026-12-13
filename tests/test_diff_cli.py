"""C1：``pytexlogs diff`` 的新增 / 修复 / 持续分类。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from _entry_helpers import make_entry

from pytexlogs.cli.commands.diff import diff_reports, run
from pytexlogs.core.models import LogEntry, ParsedPipelineReport, PipelineMeta, ToolResultReport
from pytexlogs.core.report import write_report


def _entry(level: str, line: int, text: str, rule_id: str = "", file: str = "main.tex") -> LogEntry:
    return make_entry(level, file, line, text, rule_id=rule_id)


def _report(
    path: Path,
    entries: list[LogEntry],
    *,
    outcome: str = "unknown",
    failed_steps: list[str] | None = None,
) -> None:
    report = ParsedPipelineReport(
        jobname="main",
        root_file="main.tex",
        auxdir=".",
        pipeline=PipelineMeta(outcome=outcome, failed_steps=failed_steps or []),
        tool_results=[ToolResultReport(tool_name="latex", category="compile", entries=entries)],
    )
    assert write_report(report, path) is not None


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytexlogs", "diff", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )


def test_diff_classifies_added_fixed_and_persisting(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(
        old,
        [
            _entry("error", 10, "Undefined reference `fig:a`", "undefined_reference"),
            _entry("warning", 20, "Overfull \\hbox (3.0pt too wide)", "overfull_hbox"),
        ],
    )
    _report(
        new,
        [
            # 同一个规则、换行号与文案：应算“持续”，不能算新增。
            _entry("error", 12, "Undefined reference `fig:a` (again)", "undefined_reference"),
            _entry("error", 30, "Undefined citation `ref:b`", "undefined_citation"),
        ],
    )

    proc = _run(tmp_path, str(old), str(new), "--format", "json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["summary"]["added"] == 1
    assert data["summary"]["fixed"] == 1
    assert data["summary"]["persisting"] == 1
    assert data["summary"]["added_errors"] == 1
    assert data["added"][0]["rule_id"] == "undefined_citation"


def test_diff_fail_on_regression_only_for_added_errors(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [])
    _report(new, [_entry("warning", 5, "Underfull \\hbox (badness 10000)", "underfull_hbox")])

    ok = _run(tmp_path, str(old), str(new), "--fail-on-regression")
    assert ok.returncode == 0

    _report(new, [_entry("error", 5, "Undefined control sequence", "undefined_control_sequence")])
    bad = _run(tmp_path, str(old), str(new), "--fail-on-regression")
    assert bad.returncode == 1


def test_diff_missing_report_is_usage_error(tmp_path: Path) -> None:
    proc = _run(tmp_path, "nope.json", "also-nope.json")
    assert proc.returncode == 2
    assert "报告不存在" in proc.stderr


def test_diff_invalid_top_level_array_is_clean_usage_error(tmp_path: Path) -> None:
    """顶层为 JSON 数组（非 object）必须降级为用法错误，不打印堆栈。"""
    array_report = tmp_path / "array.json"
    array_report.write_text('[{"tool_name": "latex", "entries": []}]', encoding="utf-8")
    other = tmp_path / "other.json"
    other.write_text("{}", encoding="utf-8")

    proc = _run(tmp_path, str(array_report), str(other))
    assert proc.returncode == 2
    assert "报告格式不可用" in proc.stderr
    assert "CLI 异常" not in proc.stderr
    assert "Traceback" not in proc.stderr


def test_diff_lang_en_has_no_cjk(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [])
    _report(new, [_entry("error", 5, "Undefined control sequence", "undefined_control_sequence")])

    proc = _run(tmp_path, str(old), str(new), "--lang", "en")
    assert proc.returncode == 0, proc.stderr
    assert "added 1" in proc.stdout
    assert "Added:" in proc.stdout
    assert not any("\u4e00" <= char <= "\u9fff" for char in proc.stdout)


def test_diff_outcome_regression_fails_only_when_worse(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [], outcome="ok")
    _report(new, [], outcome="truncated")

    worse = _run(tmp_path, str(old), str(new), "--fail-on-regression")
    assert worse.returncode == 1
    assert "构建结局：ok → truncated（退化）" in worse.stdout

    better = _run(tmp_path, str(new), str(old), "--fail-on-regression")
    assert better.returncode == 0


def test_diff_unknown_old_outcome_is_not_regression(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [], outcome="unknown")
    _report(new, [], outcome="ok")

    proc = _run(tmp_path, str(old), str(new), "--fail-on-regression")
    assert proc.returncode == 0


def test_diff_level_escalation_is_regression(tmp_path: Path) -> None:
    """同一规则/文案从 warning 升级为 error：不能算持续，必须记为新增 ERROR。"""
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [_entry("warning", 20, "Overfull \\hbox (3.0pt too wide)", "overfull_hbox")])
    _report(new, [_entry("error", 20, "Overfull \\hbox (3.0pt too wide)", "overfull_hbox")])

    proc = _run(tmp_path, str(old), str(new), "--format", "json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["summary"]["added"] == 1
    assert data["summary"]["fixed"] == 1
    assert data["summary"]["persisting"] == 0
    assert data["summary"]["added_errors"] == 1


def test_diff_rule_id_drift_keeps_text_entry_persisting(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [_entry("warning", 10, "Overfull \\hbox (3.0pt too wide)", "old_rule")])
    _report(new, [_entry("warning", 10, "Overfull \\hbox (3.0pt too wide)", "overfull_hbox")])

    proc = _run(tmp_path, str(old), str(new), "--format", "json")
    data = json.loads(proc.stdout)
    assert data["summary"]["added"] == 0
    assert data["summary"]["fixed"] == 0
    assert data["summary"]["persisting"] == 1


def test_diff_failed_steps_added_is_regression(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [], outcome="ok", failed_steps=[])
    _report(new, [], outcome="ok", failed_steps=["pdflatex"])

    proc = _run(tmp_path, str(old), str(new), "--fail-on-regression")
    assert proc.returncode == 1
    assert "新增失败步骤：pdflatex" in proc.stdout


def _args(
    old: Path,
    new: Path,
    *,
    fmt: str = "text",
    output: Path | None = None,
    fail_on_regression: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        old=str(old),
        new=str(new),
        format=fmt,
        output=None if output is None else str(output),
        fail_on_regression=fail_on_regression,
    )


def test_diff_reports_direct_returns_outcomes_and_entries(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [_entry("warning", 10, "Overfull \\hbox (3.0pt too wide)", "overfull_hbox")], outcome="ok")
    _report(
        new,
        [_entry("error", 12, "Undefined control sequence", "undefined_control_sequence")],
        outcome="truncated",
        failed_steps=["pdflatex"],
    )

    result = diff_reports(old, new)
    assert result.old_outcome == "ok"
    assert result.new_outcome == "truncated"
    assert result.outcome_regressed is True
    assert result.failed_steps_added == ["pdflatex"]
    assert result.regressed is True
    assert [e.rule_id for e in result.added] == ["undefined_control_sequence"]
    assert [e.rule_id for e in result.fixed] == ["overfull_hbox"]
    data = result.to_dict()
    assert data["summary"]["added"] == 1
    assert data["summary"]["fixed"] == 1
    assert data["added"][0]["level"] == "error"


def test_diff_run_writes_text_file_with_outcome_change(tmp_path: Path, capsys) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    output = tmp_path / "diff.txt"
    _report(old, [], outcome="ok")
    _report(new, [], outcome="truncated", failed_steps=["pdflatex"])

    code = run(_args(old, new, output=output))
    assert code == 0
    text = output.read_text(encoding="utf-8")
    assert "构建结局：ok → truncated（退化）" in text
    assert "新增失败步骤：pdflatex" in text
    assert capsys.readouterr().out == ""


def test_diff_run_json_to_stdout_and_fail_on_regression(tmp_path: Path, capsys) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [])
    _report(new, [_entry("error", 5, "Undefined control sequence", "undefined_control_sequence")])

    code = run(_args(old, new, fmt="json", fail_on_regression=True))
    assert code == 1
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["added_errors"] == 1


def test_diff_run_missing_and_invalid_are_usage_errors(tmp_path: Path, capsys) -> None:
    missing = run(_args(tmp_path / "nope.json", tmp_path / "also-nope.json"))
    assert missing == 2
    assert "报告不存在" in capsys.readouterr().err

    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    good = tmp_path / "good.json"
    _report(good, [])
    invalid = run(_args(bad, good))
    assert invalid == 2
    assert "报告格式不可用" in capsys.readouterr().err


def test_diff_entry_without_rule_or_text_uses_empty_keys(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    _report(old, [])
    _report(new, [_entry("info", 1, "", "")])

    result = diff_reports(old, new)
    assert len(result.added) == 1
    assert not result.added[0].rule_id
