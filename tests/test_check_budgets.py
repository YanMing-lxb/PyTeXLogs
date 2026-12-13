"""C2：``check --max-warnings`` / ``--max-rule`` 的 CI 预算语义。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_LOG = """\
Overfull \\hbox (3.0pt too wide) in paragraph at lines 10--11
LaTeX Warning: Reference `fig:a' on page 1 undefined on input line 5.
"""


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytexlogs", "check", "main.log", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )


def _project(tmp_path: Path) -> Path:
    (tmp_path / "main.log").write_text(_LOG, encoding="utf-8")
    return tmp_path


def test_max_warnings_budget(tmp_path: Path) -> None:
    project = _project(tmp_path)
    assert _run(project).returncode == 0  # 没有 ERROR
    over = _run(project, "--max-warnings", "0")
    assert over.returncode == 1
    assert "超过预算" in over.stderr


def test_max_rule_budget_uses_structural_rule_id(tmp_path: Path) -> None:
    project = _project(tmp_path)
    blocked = _run(project, "--max-rule", "overfull_hbox=0")
    assert blocked.returncode == 1
    assert "overfull_hbox" in blocked.stderr

    allowed = _run(project, "--max-rule", "overfull_hbox=1")
    assert allowed.returncode == 0


def test_max_non_error_budget_counts_every_non_error_entry(tmp_path: Path) -> None:
    project = _project(tmp_path)
    blocked = _run(project, "--severity", "all", "--max-non-error", "0")
    assert blocked.returncode == 1
    assert "非 ERROR 条目" in blocked.stderr

    allowed = _run(project, "--severity", "all", "--max-non-error", "2")
    assert allowed.returncode == 0


def test_max_non_error_can_come_from_config(tmp_path: Path) -> None:
    project = _project(tmp_path)
    (project / "pytexlogs.toml").write_text("max_non_error = 0\n", encoding="utf-8")
    proc = _run(project, "--severity", "all")
    assert proc.returncode == 1
    assert "非 ERROR 条目" in proc.stderr


def test_max_rule_falls_back_when_entry_lacks_rule_id() -> None:
    from types import SimpleNamespace

    from pytexlogs.core.budget import evaluate_budget
    from pytexlogs.core.models import LogEntry

    entry = LogEntry(
        level="warning",
        file="main.log",
        line=1,
        text="Overfull \\hbox (3.0pt too wide) in paragraph at lines 1--2",
    )
    violations = evaluate_budget(
        [SimpleNamespace(entries=[entry], warnings=[])],
        max_rule_specs=["overfull_hbox=0"],
    )
    assert len(violations) == 1
    violation = violations[0]
    assert violation.kind == "rule"
    assert violation.rule == "overfull_hbox"
    assert violation.actual == 1
    assert violation.limit == 0


def test_max_rule_invalid_spec_is_usage_error(tmp_path: Path) -> None:
    project = _project(tmp_path)
    proc = _run(project, "--max-rule", "overfull_hbox")
    assert proc.returncode == 2
    assert "RULE=N" in proc.stderr


def test_budget_messages_follow_lang_en(tmp_path: Path) -> None:
    project = _project(tmp_path)
    proc = _run(project, "--max-warnings", "0", "--lang", "en")
    assert proc.returncode == 1
    assert "exceed the budget" in proc.stderr
    assert not any("\u4e00" <= char <= "\u9fff" for char in proc.stderr)
