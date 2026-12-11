"""CLI ``--write-report`` 的 PipelineMeta 元数据契约。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CLEAN_LOG = _PROJECT_ROOT / "tests" / "fixtures" / "latex_real" / "overfull_undefined.log"
_FATAL_LOG = _PROJECT_ROOT / "tests" / "fixtures" / "sample.log"


def _run(args: list[str], cwd: Path, *, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytexlogs", *args],
        cwd=cwd,
        input=stdin,
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def test_write_report_uses_worst_outcome_detail(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    proc = _run(
        [
            "check",
            str(_CLEAN_LOG),
            str(_FATAL_LOG),
            "--write-report",
            str(report_path),
            "--format",
            "json",
        ],
        tmp_path,
    )
    assert proc.returncode == 1, proc.stderr
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["pipeline"]["outcome"] == "fatal"
    assert "Fatal error occurred" in payload["pipeline"]["outcome_detail"]


def test_write_report_marks_references_as_not_tracked(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    proc = _run(
        [
            "check",
            str(_CLEAN_LOG),
            "--write-report",
            str(report_path),
            "--format",
            "json",
        ],
        tmp_path,
    )
    assert proc.returncode in (0, 1), proc.stderr
    pipeline = json.loads(report_path.read_text(encoding="utf-8"))["pipeline"]
    assert pipeline["references_tracked"] is False
    assert pipeline["log_available"] is True
    assert pipeline["log_file"] == str(_CLEAN_LOG)


def test_write_report_does_not_treat_stdin_as_log_file(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    proc = _run(
        [
            "check",
            "-",
            "--write-report",
            str(report_path),
            "--format",
            "json",
        ],
        tmp_path,
        stdin=_CLEAN_LOG.read_text(encoding="utf-8"),
    )
    assert proc.returncode in (0, 1), proc.stderr
    pipeline = json.loads(report_path.read_text(encoding="utf-8"))["pipeline"]
    assert pipeline["log_available"] is False
    assert pipeline["log_file"] == ""
    assert pipeline["diagnostics_complete"] is False
    assert pipeline["references_tracked"] is False
