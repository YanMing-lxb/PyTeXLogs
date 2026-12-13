"""报告写盘公开契约：只通过 report.report_write 读取结果。"""

from __future__ import annotations

import json
from pathlib import Path

from pytexlogs import run_persisted_report, run_pipeline
from pytexlogs.core.report import dict_to_report
from pytexlogs.exporters.json import report_to_dict


def test_report_write_success_is_public(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (1.0pt too wide)\n", encoding="utf-8")
    report = run_pipeline(auxdir=tmp_path, print_terminal=False, write_report_file=True)
    assert report.report_write.attempted is True
    assert report.report_write.ok is True
    assert report.report_write.path is not None
    assert Path(report.report_write.path).is_file()
    assert "_report_path" not in report.custom_fields


def test_report_write_failure_is_public(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    report = run_pipeline(
        auxdir=tmp_path,
        print_terminal=False,
        write_report_file=True,
        report_path=blocker / "sub" / "report.json",
    )
    assert report.report_write.attempted is True
    assert report.report_write.ok is False
    assert report.report_write.path is None
    assert report.report_write.error
    assert "_report_write_error" not in report.custom_fields


def test_report_write_not_requested(tmp_path: Path) -> None:
    report = run_pipeline(auxdir=tmp_path, print_terminal=False)
    assert report.report_write.attempted is False
    assert report.report_write.ok is False


def test_report_write_round_trips_through_json(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("clean\n", encoding="utf-8")
    report = run_pipeline(auxdir=tmp_path, print_terminal=False, write_report_file=True)
    payload = json.loads(json.dumps(report_to_dict(report), ensure_ascii=False))
    restored = dict_to_report(payload)
    assert restored.report_write == report.report_write


def test_persisted_report_skips_when_unavailable_and_preserves(tmp_path: Path) -> None:
    report = run_persisted_report(auxdir=tmp_path, print_terminal=False, write_report_file=True)
    assert report.is_available is False
    assert report.report_write.attempted is False
    assert report.report_write.ok is False
    assert not list(tmp_path.glob("*.pytexlogs-report.json"))


def test_persisted_report_overrides_when_unavailable_and_not_preserving(tmp_path: Path) -> None:
    report = run_persisted_report(
        auxdir=tmp_path,
        print_terminal=False,
        write_report_file=True,
        preserve_on_unavailable=False,
    )
    assert report.is_available is False
    assert report.report_write.ok is True
    assert report.report_write.path is not None
    assert Path(report.report_write.path).is_file()


def test_persisted_report_writes_when_available(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (1.0pt too wide)\n", encoding="utf-8")
    report = run_persisted_report(auxdir=tmp_path, print_terminal=False, write_report_file=True)
    assert report.is_available is True
    assert report.report_write.ok is True
    assert Path(report.report_write.path).is_file()


def test_persisted_report_keeps_old_report_when_unavailable(tmp_path: Path) -> None:
    old = tmp_path / "main.pytexlogs-report.json"
    old.write_text('{"old": true}', encoding="utf-8")
    report = run_persisted_report(
        auxdir=tmp_path,
        jobname="main",
        print_terminal=False,
        write_report_file=True,
    )
    assert report.report_write.attempted is False
    assert old.read_text(encoding="utf-8") == '{"old": true}'


def test_persisted_report_not_requested(tmp_path: Path) -> None:
    report = run_persisted_report(auxdir=tmp_path, print_terminal=False)
    assert report.report_write.attempted is False
    assert report.report_write.ok is False
