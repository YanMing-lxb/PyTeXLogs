"""A2：输入路径缺失时的退出码与提示。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytexlogs", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )


def test_missing_input_warns_but_exits_zero_by_default(tmp_path: Path) -> None:
    proc = _run(tmp_path, "check", "missing.log")
    assert proc.returncode == 0
    assert "不是文件也不是目录" in proc.stderr
    assert "缺失输入 1 个" in proc.stdout


def test_fail_on_missing_input_returns_one(tmp_path: Path) -> None:
    proc = _run(tmp_path, "check", "missing.log", "--fail-on-missing-input")
    assert proc.returncode == 1


def test_fail_on_missing_input_counts_only_missing_paths(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (3.0pt too wide)\n", encoding="utf-8")
    proc = _run(tmp_path, "check", "main.log", "missing.log", "--fail-on-missing-input")
    assert proc.returncode == 1
    assert "缺失输入 1 个" in proc.stdout
    assert "main.log" not in proc.stdout.split("缺失输入", 1)[1]


def test_export_missing_input_does_not_fail(tmp_path: Path) -> None:
    proc = _run(tmp_path, "export", "missing.log", "--format", "json")
    assert proc.returncode == 0
    assert "results" in proc.stdout


def test_missing_input_message_is_english(tmp_path: Path) -> None:
    proc = _run(tmp_path, "check", "missing.log", "--lang", "en")
    assert proc.returncode == 0
    assert "neither a file nor a directory" in proc.stderr
    assert "missing inputs: 1" in proc.stdout
    assert not any("\u4e00" <= char <= "\u9fff" for char in proc.stdout + proc.stderr)
