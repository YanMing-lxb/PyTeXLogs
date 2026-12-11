"""诊断完整性契约：解析失败、日志缺失和构建结局证据都必须可被消费方识别。"""

from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import patch

from pytexlogs.core.engine import run_pipeline
from pytexlogs.core.report import dict_to_report
from pytexlogs.exporters.json_exporter import report_to_dict
from pytexlogs.parsers.latex import LatexLogParser

FIXTURE = Path(__file__).parent / "fixtures" / "latex_real" / "overfull_undefined.log"


def test_parser_failure_is_not_reported_as_clean(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (1.0pt too wide)\n", encoding="utf-8")
    with patch.object(LatexLogParser, "parse", side_effect=RuntimeError("boom")):
        report = run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=False)

    assert report.pipeline.log_available is True
    assert report.pipeline.diagnostics_complete is False
    assert report.pipeline.parse_failures
    failure = report.pipeline.parse_failures[0]
    assert failure.step == "pdflatex"
    assert failure.error_type == "RuntimeError"
    assert "boom" in failure.message


def test_missing_log_is_marked_incomplete(tmp_path: Path) -> None:
    report = run_pipeline(jobname="main", auxdir=tmp_path, steps=[], print_terminal=False)
    assert report.pipeline.log_available is False
    assert report.pipeline.diagnostics_complete is False
    assert report.pipeline.log_file == ""


def test_real_log_has_outcome_evidence(tmp_path: Path) -> None:
    shutil.copyfile(FIXTURE, tmp_path / "main.log")
    report = run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=False)
    assert report.pipeline.log_available is True
    assert report.pipeline.diagnostics_complete is True
    assert report.pipeline.outcome == "ok"
    assert "Output written on main.pdf" in report.pipeline.outcome_detail


def test_diagnostics_fields_round_trip(tmp_path: Path) -> None:
    report = run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=False)
    restored = dict_to_report(report_to_dict(report))
    assert restored.pipeline.log_available is False
    assert restored.pipeline.diagnostics_complete is False
    assert restored.pipeline.parse_failures == []
