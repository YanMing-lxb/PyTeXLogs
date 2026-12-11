"""第 12 轮：基线形状退化提示与 ``--strict-baseline``。

``export --format json`` 的列表形状没有 ``rule_id``，导入为基线后 diff 会退化成
纯文本比对。兼容保留，但不再静默：stderr 提示 + 可选严格模式（返回 2）。
"""

from __future__ import annotations

import json

import pytest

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
    "tool_results": [
        {
            "tool_name": "latex",
            "entries": [
                {
                    "level": "warning",
                    "file": "main.tex",
                    "line": 3,
                    "text": "LaTeX Warning: Reference `x' undefined.",
                    "rule_id": "undefined_ref",
                }
            ],
        }
    ]
}


@pytest.fixture()
def export_json(tmp_path):
    path = tmp_path / "export.json"
    path.write_text(json.dumps(_EXPORT), encoding="utf-8")
    return path


@pytest.fixture()
def full_json(tmp_path):
    path = tmp_path / "full.json"
    path.write_text(json.dumps(_FULL), encoding="utf-8")
    return path


# ---------------------------------------------------------------- 库层回调


def test_export_shape_triggers_degraded_callback(export_json):
    seen: list[str] = []
    report = load_baseline_report(export_json, on_degraded=seen.append)
    assert seen == [str(export_json)]
    assert len(report.tool_results[0].entries) == 1


def test_full_report_does_not_trigger_callback(full_json):
    seen: list[str] = []
    load_baseline_report(full_json, on_degraded=seen.append)
    assert seen == []


def test_empty_full_report_is_not_degraded(tmp_path):
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"tool_results": []}), encoding="utf-8")
    seen: list[str] = []
    load_baseline_report(path, on_degraded=seen.append)
    assert seen == []


def test_callback_is_optional(export_json):
    """旧调用方不传回调时行为不变（返回可用报告）。"""
    assert load_baseline_report(export_json).tool_results


# ---------------------------------------------------------------- diff


def test_diff_warns_on_export_shape(export_json, capsys):
    code = main(["diff", str(export_json), str(export_json), "--format", "json", "--lang", "zh"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err.count("export 列表格式") == 2, captured.err
    # stdout 仍是可解析的 JSON，提示只走 stderr。
    assert json.loads(captured.out)["summary"]["added"] == 0


def test_diff_strict_baseline_rejects_export_shape(export_json, capsys):
    code = main(["diff", str(export_json), str(export_json), "--strict-baseline", "--lang", "zh"])
    assert code == 2


def test_diff_full_reports_are_quiet(full_json, capsys):
    code = main(["diff", str(full_json), str(full_json), "--strict-baseline", "--lang", "zh"])
    captured = capsys.readouterr()
    assert code == 0
    assert "export 列表格式" not in captured.err


def test_diff_warning_follows_language(export_json, capsys):
    main(["diff", str(export_json), str(export_json), "--lang", "en"])
    assert "export list without rule_id" in capsys.readouterr().err


# ---------------------------------------------------------------- check --baseline


def _log_with_warning(tmp_path):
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


def test_check_warns_on_export_baseline(tmp_path, export_json, capsys):
    log = _log_with_warning(tmp_path)
    code = main(["check", str(log), "--baseline", str(export_json), "--lang", "zh"])
    captured = capsys.readouterr()
    assert code in (0, 1)
    assert "export 列表格式" in captured.err


def test_check_strict_baseline_returns_2(tmp_path, export_json, capsys):
    log = _log_with_warning(tmp_path)
    code = main(
        [
            "check",
            str(log),
            "--baseline",
            str(export_json),
            "--strict-baseline",
            "--lang",
            "zh",
        ]
    )
    assert code == 2


def test_check_full_baseline_is_quiet(tmp_path, full_json, capsys):
    log = _log_with_warning(tmp_path)
    main(["check", str(log), "--baseline", str(full_json), "--lang", "zh"])
    assert "export 列表格式" not in capsys.readouterr().err


def test_strict_baseline_flag_exists_on_both_commands():
    from pytexlogs.cli.args import build_parser
    from pytexlogs.cli.main import _subparser_for

    parser = build_parser()
    for name in ("check", "diff"):
        sub = _subparser_for(parser, name)
        assert sub is not None
        assert "--strict-baseline" in sub.format_help()
