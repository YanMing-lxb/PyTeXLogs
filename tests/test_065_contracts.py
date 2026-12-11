"""0.6.5 契约护栏：锁定 CLI 与流水线的对外形状。

这些测试不追求逐字快照，而是锁定后续重构不得改变的结构与关键文案；
涉及绝对路径、时间戳、版本号的字段只做类型/存在性断言。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from pytexlogs.cli.main import main
from pytexlogs.config import Config, IgnoreSpec
from pytexlogs.core.engine import PipelineOptions, run_pipeline
from pytexlogs.core.manager import LogParserManager
from pytexlogs.core.models import (
    REPORT_SCHEMA_VERSION,
    LogEntry,
    LogLevel,
    ReportEntry,
    ToolResult,
    ToolResultReport,
    ToolResultStats,
)
from pytexlogs.core.report import load_report

_LOG = (
    "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"
    "entering extended mode\n"
    "(./main.tex\n"
    "LaTeX2e <2024/02/28> patch level 1\n"
    "(./main.aux)\n"
    "! Undefined control sequence.\n"
    "l.5 \\foobar\n"
    "!  ==> Fatal error occurred, no output PDF file produced!\n"
)


def _run(argv: list[str], capsys) -> tuple[int, str, str]:
    rc = main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _make_log(tmp_path: Path) -> Path:
    log = tmp_path / "main.log"
    log.write_text(_LOG, encoding="utf-8")
    return log


def test_check_json_contract(tmp_path: Path, capsys) -> None:
    log = _make_log(tmp_path)
    rc, out, _err = _run(["check", str(log), "--format", "json", "--lang", "zh"], capsys)

    payload = json.loads(out)
    assert rc == 1
    assert payload["__format__"] == "pytexlogs-json-v1"
    assert isinstance(payload["results"], list) and payload["results"]
    first = payload["results"][0]
    assert first["tool_name"] == "latex"
    assert first["entries"]
    entry = first["entries"][0]
    for key in ("level", "file", "line", "text"):
        assert key in entry
    assert any("Undefined control sequence" in e["text"] for e in first["entries"])


def test_check_text_contract(tmp_path: Path, capsys) -> None:
    log = _make_log(tmp_path)
    rc, out, _err = _run(["check", str(log), "--lang", "zh"], capsys)

    assert rc == 1
    assert "PyTeXLogs 摘要" in out
    assert "错误汇总" in out
    assert "Undefined control sequence" in out


def test_export_formats_contract(tmp_path: Path, capsys) -> None:
    log = _make_log(tmp_path)

    rc, csv_out, _err = _run(["export", str(log), "--format", "csv"], capsys)
    assert rc == 0
    assert csv_out.lstrip("\ufeff").startswith("file,line,level,category,tool,text,hint,source_path")

    rc, sarif_out, _err = _run(["export", str(log), "--format", "sarif"], capsys)
    assert rc == 0
    sarif = json.loads(sarif_out)
    assert sarif["$schema"].endswith("sarif-schema-2.1.0.json")
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "pytexlogs"
    assert sarif["runs"][0]["results"]

    rc, json_out, _err = _run(["export", str(log), "--format", "json"], capsys)
    assert rc == 0
    assert json.loads(json_out)["results"]


def test_run_pipeline_report_contract(tmp_path: Path) -> None:
    aux = tmp_path / "build"
    aux.mkdir()
    (aux / "main.aux").write_text("\\citation{foo}\n\\bibdata{refs}\n", encoding="utf-8")
    (aux / "main.log").write_text(_LOG, encoding="utf-8")

    report = run_pipeline(
        jobname="main",
        auxdir=str(aux),
        print_terminal=False,
        write_report_file=True,
    )

    assert report.schema_version == REPORT_SCHEMA_VERSION
    assert report.jobname == "main"
    assert report.pipeline.total_steps >= 1
    assert report.tool_results
    assert report.references.current_keys == ["foo"]
    report_path = Path(report.report_write.path or "")
    assert report_path.is_file()
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    for key in ("schema_version", "jobname", "pipeline", "tool_results", "references"):
        assert key in payload


def test_summary_contract(tmp_path: Path, capsys) -> None:
    log = _make_log(tmp_path)
    rc, out, _err = _run(["summary", str(log), "--lang", "zh"], capsys)

    assert rc == 0
    assert "PyTeXLogs 摘要" in out
    assert "Undefined control sequence" in out


def test_check_parse_exception_exit_code_is_opt_in(monkeypatch, capsys) -> None:
    """解析器崩溃默认 rc=0；--fail-on-parse-error 才把它升级成 1。"""
    broken = ToolResultReport(
        tool_name="latex",
        category="compile",
        parse_exception={"type": "RuntimeError", "message": "parser boom"},
    )
    monkeypatch.setattr(sys.modules["pytexlogs.cli.main"], "_collect_from_paths", lambda paths, args: [broken])

    rc, out, err = _run(["check", "broken.log", "--lang", "zh"], capsys)
    assert rc == 0
    assert "parser boom" in out
    assert "解析失败" in out
    assert err == ""

    rc, _out, _err = _run(["check", "broken.log", "--fail-on-parse-error", "--lang", "zh"], capsys)
    assert rc == 1


def test_baseline_accepts_export_json_shape(tmp_path: Path, capsys) -> None:
    """--baseline 必须同时吃完整报告和 export --format json 的 results 列表。"""
    log = _make_log(tmp_path)
    baseline = tmp_path / "baseline.json"

    rc, _out, _err = _run(
        ["export", str(log), "--format", "json", "--output", str(baseline), "--lang", "zh"],
        capsys,
    )
    assert rc == 0
    assert json.loads(baseline.read_text(encoding="utf-8"))["results"]

    rc, out, _err = _run(["check", str(log), "--baseline", str(baseline), "--lang", "zh"], capsys)
    assert rc == 0
    assert "没有新增条目" in out


def test_write_report_roundtrip_as_baseline(tmp_path: Path, capsys) -> None:
    """--write-report 产出的完整报告可直接作为下一次 --baseline。"""
    log = _make_log(tmp_path)
    baseline = tmp_path / "full-report.json"

    rc, _out, _err = _run(["check", str(log), "--write-report", str(baseline), "--lang", "zh"], capsys)
    assert rc == 1
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["tool_results"]
    assert payload["tool_results"][0]["entries"]

    rc, out, _err = _run(["check", str(log), "--baseline", str(baseline), "--lang", "zh"], capsys)
    assert rc == 0
    assert "没有新增条目" in out


def test_severity_does_not_change_check_exit_code(monkeypatch, capsys) -> None:
    """--severity 只裁剪展示；check 的 0/1 仍按原始条目与 --fail-on 决定。"""
    warning_only = ToolResultReport(
        tool_name="latex",
        category="compile",
        entries=[ReportEntry(level="warning", file="main.tex", line=3, text="Font warning")],
    )
    monkeypatch.setattr(sys.modules["pytexlogs.cli.main"], "_collect_from_paths", lambda paths, args: [warning_only])

    rc, _out, _err = _run(["check", "warn.log", "--severity", "error", "--lang", "zh"], capsys)
    assert rc == 0

    rc, _out, _err = _run(["check", "warn.log", "--severity", "error", "--fail-on", "warning", "--lang", "zh"], capsys)
    assert rc == 1


def test_help_documents_severity_and_export_default(capsys) -> None:
    rc, out, _err = _run(["check", "--help"], capsys)
    assert rc == 0
    assert "不影响 check 退出码" in out

    rc, out, _err = _run(["export", "--help"], capsys)
    assert rc == 0
    assert "默认 text" in out


def test_bad_command_prints_top_level_help(capsys) -> None:
    rc, out, err = _run(["badcmd"], capsys)

    assert rc == 2
    assert out == ""
    assert "invalid choice" in err
    assert "usage: pytexlogs" in err


def test_bad_subcommand_flag_prints_subcommand_help(capsys) -> None:
    rc, out, err = _run(["check", "--bad-flag"], capsys)

    assert rc == 2
    assert out == ""
    assert "usage: pytexlogs check" in err


def test_bad_cache_action_prints_cache_help(capsys) -> None:
    rc, out, err = _run(["cache", "bad"], capsys)

    assert rc == 2
    assert out == ""
    assert "usage: pytexlogs cache" in err


def test_write_report_before_subcommand(tmp_path: Path, capsys) -> None:
    """顶层 --write-report 在子命令前时必须连同路径一起跳过，不能被当成位置参数。"""
    log = _make_log(tmp_path)
    report_path = tmp_path / "reports" / "last.json"

    rc, _out, err = _run(
        ["--write-report", str(report_path), "check", str(log), "--lang", "zh"],
        capsys,
    )

    assert rc == 1
    assert "invalid choice" not in err
    assert report_path.is_file()
    assert json.loads(report_path.read_text(encoding="utf-8"))["tool_results"]


def test_empty_report_can_be_used_as_baseline(tmp_path: Path, capsys) -> None:
    """tool_results=[] 是合法的完整报告，baseline 不能把它当成格式不完整的空对象。"""
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}ok\\end{document}\n",
        encoding="utf-8",
    )
    baseline = tmp_path / "baseline.json"

    rc, _out, err = _run(
        ["check", str(tmp_path), "--write-report", str(baseline), "--lang", "zh"],
        capsys,
    )
    assert rc == 0, err
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["tool_results"] == []

    rc, _out, err = _run(
        ["check", str(tmp_path), "--baseline", str(baseline), "--lang", "zh"],
        capsys,
    )
    assert rc == 0, err

    # 真正的空对象没有被字段证明是完整报告，仍应作为格式错误拒绝。
    empty_object = tmp_path / "empty-object.json"
    empty_object.write_text("{}", encoding="utf-8")
    rc, _out, err = _run(
        ["check", str(tmp_path), "--baseline", str(empty_object), "--lang", "zh"],
        capsys,
    )
    assert rc == 2
    assert "tool_results" in err


def test_baseline_top_level_array_is_clean_usage_error(tmp_path: Path, capsys) -> None:
    """顶层为 JSON 数组（非 object）必须映射为可读用法错误，不冒 Python 堆栈。"""
    _make_log(tmp_path)
    array_baseline = tmp_path / "array.json"
    array_baseline.write_text('[{"tool_name": "latex", "entries": []}]', encoding="utf-8")

    rc, _out, err = _run(
        ["check", str(tmp_path), "--baseline", str(array_baseline), "--lang", "zh"],
        capsys,
    )
    assert rc == 2
    assert "基线报告格式不可用" in err
    # 异常已被映射为用法错误：不能落到顶层通用处理器的“CLI 异常”分支。
    assert "CLI 异常" not in err


def _entry_texts(report) -> list[str]:
    return [entry.text for tool in report.tool_results for entry in tool.entries]


def test_ignore_specs_match_ignore_patterns(tmp_path: Path) -> None:
    """库级 ignore_specs 与旧的 ignore_patterns 对同一输入必须同结果。"""
    _make_log(tmp_path)
    base = run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=False)
    assert any("Undefined" in text for text in _entry_texts(base))

    by_spec = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        ignore_specs=[IgnoreSpec(text="Undefined")],
    )
    by_pattern = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        ignore_patterns=["Undefined"],
    )

    assert not any("Undefined" in text for text in _entry_texts(by_spec))
    assert _entry_texts(by_spec) == _entry_texts(by_pattern)
    assert by_spec.config_ignored.suppressed_entries


def test_ignore_specs_accepts_duck_rule(tmp_path: Path) -> None:
    """鸭子类型规则必须先收敛成 IgnoreSpec，不能到 apply_ignore 才缺属性。"""
    _make_log(tmp_path)

    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        ignore_specs=[SimpleNamespace(text="Undefined")],
    )

    assert not any("Undefined" in text for text in _entry_texts(report))
    assert report.config_ignored.suppressed_entries


def test_empty_project_config_ignore_does_not_hide_patterns(tmp_path: Path) -> None:
    """Config() 的空 ignore 默认值不能把显式 ignore_patterns 静默吞掉。"""
    _make_log(tmp_path)

    with pytest.warns(DeprecationWarning):
        report = run_pipeline(
            jobname="main",
            auxdir=tmp_path,
            print_terminal=False,
            ignore_patterns=["Undefined"],
            project_config=Config(),
        )

    assert not any("Undefined" in text for text in _entry_texts(report))
    assert report.config_ignored.suppressed_entries
    assert report.config_ignored.ignore_patterns == ["Undefined"]


def test_project_config_ignore_and_language_effective(tmp_path: Path, monkeypatch) -> None:
    """project_config 不再是 no-op：ignore/lang/width 必须进入流水线。"""
    _make_log(tmp_path)
    captured: dict[str, object] = {}

    def fake_print_summary(*args: object, **kwargs: object) -> str:
        captured.update(kwargs)
        return ""

    monkeypatch.setattr("pytexlogs.display.printer.print_summary", fake_print_summary)

    with pytest.warns(DeprecationWarning):
        report = run_pipeline(
            jobname="main",
            auxdir=tmp_path,
            print_terminal=True,
            project_config={
                "ignore": [{"text": "Undefined"}],
                "lang": "en",
                "width": 60,
            },
        )

    assert not any("Undefined" in text for text in _entry_texts(report))
    assert captured["language"] == "en"
    assert captured["width"] == 60


def test_pipeline_options_priority(tmp_path: Path, monkeypatch) -> None:
    """显式参数 > PipelineOptions；options 的 summary 参数必须透传。"""
    _make_log(tmp_path)
    captured: dict[str, object] = {}

    def fake_print_summary(*args: object, **kwargs: object) -> str:
        captured.update(kwargs)
        return ""

    monkeypatch.setattr("pytexlogs.display.printer.print_summary", fake_print_summary)

    run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        options=PipelineOptions(
            summary_width=55,
            summary_max_entries=1,
            show_hints=True,
            show_info=True,
        ),
    )
    assert captured["width"] == 55
    assert captured["max_entries"] == 1
    assert captured["show_hints"] is True
    assert captured["show_info"] is True

    run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        options=PipelineOptions(summary_width=55, summary_max_entries=1, show_hints=True),
        summary_width=48,
        summary_max_entries=2,
        show_hints=False,
    )
    assert captured["width"] == 48
    assert captured["max_entries"] == 2
    assert captured["show_hints"] is False

    # 20 是历史默认值，但显式传 20 仍然必须优先于 options。
    captured.clear()
    run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        options=PipelineOptions(summary_max_entries=1),
        summary_max_entries=20,
    )
    assert captured["max_entries"] == 20

    captured.clear()
    run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=True)
    assert captured["max_entries"] == 20


def test_ref_translate_fn_populates_references_summary(tmp_path: Path) -> None:
    """ref_tracker_translate_fn 必须真正改变 ReferencesReport.summary。"""
    _make_log(tmp_path)
    (tmp_path / "main.aux").write_text("\\citation{foo}\n\\bibdata{refs}\n", encoding="utf-8")

    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        ref_tracker_translate_fn=lambda text: f"T:{text}",
    )

    assert report.references.current_keys == ["foo"]
    assert report.references.summary.startswith("T:")
    assert "参考文献" in report.references.summary


def test_report_metadata_roundtrip(tmp_path: Path) -> None:
    """PipelineMeta/ReferencesReport 的新字段必须出现在 JSON，并能回读。"""
    _make_log(tmp_path)
    (tmp_path / "main.aux").write_text("\\citation{foo}\n\\bibdata{refs}\n", encoding="utf-8")

    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=False,
        steps=["pdflatex", "typo_step"],
        write_report_file=True,
    )

    assert report.pipeline.skipped_reasons["typo_step"] == "unregistered"
    assert report.references.mode == "bibtex"
    assert report.references.aux_file.endswith("main.aux")
    assert report.references.bcf_file == ""
    assert report.references.summary

    payload = json.loads(Path(report.report_write.path or "").read_text(encoding="utf-8"))
    assert payload["pipeline"]["skipped_reasons"]["typo_step"] == "unregistered"
    assert payload["references"]["mode"] == "bibtex"


def test_old_report_without_new_metadata_loads_with_defaults(tmp_path: Path) -> None:
    """旧 schema_version=1 报告没有新字段时，回读必须给默认值而不是崩。"""
    path = tmp_path / "old.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pipeline": {"total_steps": 1},
                "references": {"current_keys": []},
                "tool_results": [],
            }
        ),
        encoding="utf-8",
    )

    report = load_report(path)
    assert report.pipeline.skipped_reasons == {}
    assert report.pipeline.errored_steps == []
    assert report.pipeline.outcome == "unknown"
    assert report.references.mode == "unknown"
    assert report.references.summary == ""


def test_tool_result_report_conversion_is_unified() -> None:
    """ToolResult → ToolResultReport 只有一个转换点，两个入口结果一致。"""
    result = ToolResult(
        tool_name="latex",
        category="compile",
        importance="high",
        entries=[
            LogEntry(level=LogLevel.ERROR, file="main.tex", line=5, text="boom"),
            LogEntry(level=LogLevel.WARNING, file="main.tex", line=6, text="warn"),
        ],
        stats=ToolResultStats(entries_count=2, stats={}),
    )

    report = result.to_report()
    assert report.errors[0].text == "boom"
    assert report.warnings[0].text == "warn"
    assert report.stats["entries_count"] == 2
    assert ToolResultReport.from_tool_result(result) == report


def test_manager_run_reports_matches_run(tmp_path: Path) -> None:
    _make_log(tmp_path)
    manager = LogParserManager()

    results = manager.run("main", tmp_path, steps=["pdflatex"])
    reports = manager.run_reports("main", tmp_path, steps=["pdflatex"])

    assert reports == [result.to_report() for result in results]
