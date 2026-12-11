"""C4：``.fls`` 索引的解析与过期判定。"""

from __future__ import annotations

import os
from pathlib import Path

from pytexlogs.core.engine import run_pipeline
from pytexlogs.core.fls import find_usable_fls, inspect_fls, parse_fls


def test_parse_fls_resolves_relative_paths(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    build = tmp_path / "build"
    build.mkdir()
    fls = build / "main.fls"
    fls.write_text(
        f"PWD {work}\nINPUT main.tex\nINPUT chapters/ch1.tex\nOUTPUT main.pdf\nINPUT main.tex\n",
        encoding="utf-8",
    )
    parsed = parse_fls(fls)
    assert parsed["inputs"] == [str(work / "main.tex"), str(work / "chapters/ch1.tex")]
    assert parsed["outputs"] == [str(work / "main.pdf")]


def test_inspect_fls_uses_pwd_for_missing_inputs(tmp_path: Path) -> None:
    """-output-directory 构建中，PWD 在项目根、.fls 在 build/；存在的输入不能误报。"""
    work = tmp_path / "work"
    work.mkdir()
    (work / "main.tex").write_text("", encoding="utf-8")
    build = tmp_path / "build"
    build.mkdir()
    fls = build / "main.fls"
    fls.write_text(
        f"PWD {work}\nINPUT main.tex\nINPUT gone.sty\nOUTPUT main.pdf\n",
        encoding="utf-8",
    )
    report = inspect_fls(fls)
    assert report.missing_inputs == [str(work / "gone.sty")]
    assert report.missing_outputs == [str(work / "main.pdf")]


def test_fls_older_than_log_is_rejected(tmp_path: Path) -> None:
    fls = tmp_path / "main.fls"
    log = tmp_path / "main.log"
    fls.write_text("INPUT main.tex\n", encoding="utf-8")
    log.write_text("", encoding="utf-8")
    old = log.stat().st_mtime - 60
    os.utime(fls, (old, old))
    assert find_usable_fls(tmp_path, "main") is None


def test_pipeline_records_fls_file_when_fresh(tmp_path: Path) -> None:
    (tmp_path / "main.fls").write_text("INPUT main.tex\nOUTPUT main.pdf\n", encoding="utf-8")
    report = run_pipeline(jobname="main", auxdir=tmp_path, steps=[], print_terminal=False)
    assert report.pipeline.fls_file.endswith("main.fls")
    assert report.pipeline.fls_missing_inputs == [str(tmp_path / "main.tex")]
    assert report.pipeline.fls_missing_outputs == [str(tmp_path / "main.pdf")]


def test_inspect_fls_reports_missing_inputs_and_outputs(tmp_path: Path) -> None:
    (tmp_path / "main.tex").write_text("", encoding="utf-8")
    fls = tmp_path / "main.fls"
    fls.write_text("INPUT main.tex\nINPUT gone.sty\nOUTPUT main.pdf\n", encoding="utf-8")
    report = inspect_fls(fls)
    assert report.missing_inputs == [str(tmp_path / "gone.sty")]
    assert report.missing_outputs == [str(tmp_path / "main.pdf")]


def test_check_fail_on_fls_missing_is_opt_in(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (3.0pt too wide)\n", encoding="utf-8")
    (tmp_path / "main.fls").write_text("INPUT main.tex\nOUTPUT main.pdf\n", encoding="utf-8")

    import subprocess
    import sys

    def _run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "pytexlogs", "check", str(tmp_path), *args],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            encoding="utf-8",
        )

    default = _run()
    assert default.returncode == 0
    assert ".fls 缺失" in default.stdout

    strict = _run("--fail-on-fls-missing")
    assert strict.returncode == 1
