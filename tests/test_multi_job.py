"""C5：递归模式下每个 ToolResultReport 自带 jobname / auxdir 归属。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_LOG = "Overfull \\hbox (3.0pt too wide) in paragraph at lines 10--11\n"


def test_recursive_results_keep_job_identity(tmp_path: Path) -> None:
    root = tmp_path / "project"
    for name in ("alpha", "beta"):
        directory = root / name
        directory.mkdir(parents=True)
        (directory / f"{name}.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
        (directory / f"{name}.log").write_text(_LOG, encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "pytexlogs", "check", str(root), "--recursive", "--severity", "all", "--format", "json"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    results = data["tool_results"] if "tool_results" in data else data.get("results", [])

    identities = {(item.get("jobname"), item.get("auxdir")) for item in results}
    assert ("alpha", str(root / "alpha")) in identities
    assert ("beta", str(root / "beta")) in identities
    assert {item.get("outcome") for item in results} == {"truncated"}


def test_recursive_summary_groups_by_job(tmp_path: Path) -> None:
    root = tmp_path / "project"
    for name in ("alpha", "beta"):
        directory = root / name
        directory.mkdir(parents=True)
        (directory / f"{name}.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
        (directory / f"{name}.log").write_text(_LOG, encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytexlogs",
            "check",
            str(root),
            "--recursive",
            "--severity",
            "all",
            "--lang",
            "zh",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert "任务 alpha" in proc.stdout
    assert "任务 beta" in proc.stdout
    assert proc.stdout.count("构建结局") >= 2
