"""C2：递归目录扫描的性能冒烟门禁。

仅 ``CI_PERF=1`` 时启用。构造 60 个含日志的独立子目录，走完整 CLI
``check --recursive`` 路径，防止目录发现/逐目录 pipeline 出现数量级退化。
阈值 3s：开发机 60 目录实测约 0.35s（2026-12-11，Python 3.15），
约 8× 余量，只拦截秒级以上的异常（如重复全树扫描）。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_DIRS = 60
_BUDGET_S = 3.0
_LOG = "Overfull \\hbox (3.0pt too wide) in paragraph at lines 1--2\n"


@pytest.mark.skipif(os.environ.get("CI_PERF") != "1", reason="only run when CI_PERF=1")
def test_recursive_60_dirs_under_3s(tmp_path: Path) -> None:
    root = tmp_path / "project"
    for index in range(_DIRS):
        directory = root / f"job{index:03d}"
        directory.mkdir(parents=True)
        (directory / "main.log").write_text(_LOG, encoding="utf-8")
        (directory / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")

    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "pytexlogs", "check", str(root), "--recursive", "--format", "json"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    elapsed = time.perf_counter() - t0
    print(f"[perf] dirs={_DIRS} elapsed_s={elapsed:.3f}")
    assert proc.returncode == 0, proc.stderr
    assert elapsed < _BUDGET_S, f"recursive check too slow: {elapsed:.2f}s > {_BUDGET_S}s"
