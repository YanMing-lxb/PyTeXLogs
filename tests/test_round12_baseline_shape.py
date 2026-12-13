"""第 12 轮：baseline 只读完整报告（P3：旧 export 列表形状不再兼容）。

``export --format json`` 的列表形状没有 ``tool_results``，导入为基线后只能退化
成纯文本比对。P3 起该形状在库层直接拒绝，CLI 返回用法错误；``--write-report``
产出的完整报告（含 ``tool_results``）是唯一合法基线。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pytexlogs import ParseError
from pytexlogs.cli.main import main
from pytexlogs.core.report import load_baseline_report

_EXPORT = {
    "results": [
        {
            "tool_name": "latex",
            "entries": [
                {
                    "level": "warning",
                    "file": "main.tex",
                    "line": 3,
                    "text": "LaTeX Warning: Reference `x' undefined.",
                    "rule_id": "",
                }
            ],
        }
    ]
}

_FULL = {
    "schema_version": 4,
    "tool_results": [
        {
            "tool_name": "latex",
            "entries": [
                {
                    "level": "warning",
                    "file": "main.tex",
                    "line": 3,
                    "text": "LaTeX Warning: Reference `x' undefined.",
                    "rule_id": "undefined_reference",
                }
            ],
        }
    ],
}


@pytest.fixture()
def export_json(tmp_path: Path) -> Path:
    path = tmp_path / "export.json"
    path.write_text(json.dumps(_EXPORT), encoding="utf-8")
    return path


@pytest.fixture()
def full_json(tmp_path: Path) -> Path:
    path = tmp_path / "full.json"
    path.write_text(json.dumps(_FULL), encoding="utf-8")
    return path


# ---------------------------------------------------------------- 库层拒绝


def test_full_report_loads(full_json: Path) -> None:
    report = load_baseline_report(full_json)
    assert len(report.tool_results[0].entries) == 1
    assert report.tool_results[0].entries[0].rule_id == "undefined_reference"


def test_export_shape_rejected(export_json: Path) -> None:
    with pytest.raises(ParseError):
        load_baseline_report(export_json)


def test_missing_tool_results_rejected(tmp_path: Path) -> None:
    path = tmp_path / "no-tool-results.json"
    path.write_text(json.dumps({"schema_version": 4}), encoding="utf-8")
    with pytest.raises(ParseError):
        load_baseline_report(path)


def test_empty_full_report_is_valid(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"schema_version": 4, "tool_results": []}), encoding="utf-8")
    report = load_baseline_report(path)
    assert report.tool_results == []


# ---------------------------------------------------------------- CLI 拒绝


def _log_with_warning(tmp_path: Path) -> Path:
    log = tmp_path / "main.log"
    log.write_text(
        "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"
        "(./main.tex\n"
        "LaTeX Warning: Reference `x' undefined on input line 30.\n"
        ")\n"
        "No pages of output.\n"
        "Transcript written on main.log.\n",
        encoding="utf-8",
    )
    return log


def test_check_rejects_export_baseline(tmp_path: Path, export_json: Path, capsys) -> None:
    log = _log_with_warning(tmp_path)
    code = main(["check", str(log), "--baseline", str(export_json), "--lang", "zh"])
    captured = capsys.readouterr()
    assert code == 2
    assert "tool_results" in captured.err


def test_diff_rejects_export_shape(export_json: Path, capsys) -> None:
    code = main(["diff", str(export_json), str(export_json), "--lang", "zh"])
    assert code == 2


def test_check_accepts_full_baseline(tmp_path: Path, full_json: Path, capsys) -> None:
    log = _log_with_warning(tmp_path)
    code = main(["check", str(log), "--baseline", str(full_json), "--lang", "zh"])
    # 完整报告基线不触发用法错误；退出码由条目/结局决定，不要求具体值。
    assert code in (0, 1)
    assert "export 列表格式" not in capsys.readouterr().err
