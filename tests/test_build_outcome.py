"""构建结局（``pipeline.outcome``）与 ``--fail-on-no-output`` 契约。

TeX 正常结束必写 ``Transcript written on ...``；被 kill/超时的日志没有该行，过去只表现为
``pages_output == 0``，与“跑完但确实没有输出页”无法区分，CLI 还会误报“没有新增条目”。
"""

from pathlib import Path

import pytest

from pytexlogs.cli.main import main
from pytexlogs.core.engine import run_pipeline
from pytexlogs.parsers.latex import LatexLogParser

_OK = "Output written on main.pdf (3 pages, 12345 bytes).\nTranscript written on main.log.\n"
_FATAL = "!  ==> Fatal error occurred, no output PDF file produced!\nTranscript written on main.log.\n"
_NO_OUTPUT = "No pages of output.\nTranscript written on main.log.\n"
_TRUNCATED = "This is pdfTeX, Version 3.141592653-2.6-1.40.25\n(./main.tex\n[1"


@pytest.mark.parametrize(
    ("log_text", "expected"),
    [
        (_OK, "ok"),
        (_FATAL, "fatal"),
        (_NO_OUTPUT, "no_output"),
        (_TRUNCATED, "truncated"),
    ],
)
def test_parser_detects_build_outcome(log_text: str, expected: str) -> None:
    parsed = LatexLogParser(root_file="main.tex").parse(log_text)
    assert parsed.stats["build_outcome"] == expected


def test_pipeline_reports_outcome_and_defaults_to_unknown(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text(_TRUNCATED, encoding="utf-8")
    report = run_pipeline(
        jobname="main",
        auxdir=str(tmp_path),
        steps=["pdflatex"],
        print_terminal=False,
    )
    assert report.pipeline.outcome == "truncated"

    empty = tmp_path / "empty"
    empty.mkdir()
    report = run_pipeline(jobname="main", auxdir=str(empty), steps=["pdflatex"], print_terminal=False)
    assert report.pipeline.outcome == "unknown"


def test_check_fail_on_no_output_is_opt_in(tmp_path: Path, capsys) -> None:
    log = tmp_path / "main.log"
    log.write_text(_TRUNCATED, encoding="utf-8")

    assert main(["check", str(log), "--lang", "zh"]) == 0
    out = capsys.readouterr().out
    # 干净的截断日志：提示“解析完成”，且给出构建结局，不再误提 baseline。
    assert "解析完成" in out
    assert "baseline" not in out
    assert "构建结局" in out

    assert main(["check", str(log), "--fail-on-no-output", "--lang", "zh"]) == 1
