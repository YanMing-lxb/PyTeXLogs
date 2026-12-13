"""0.6.5 契约护栏：锁定 CLI 与流水线的对外形状。

这些测试不追求逐字快照，而是锁定后续重构不得改变的结构与关键文案；
涉及绝对路径、时间戳、版本号的字段只做类型/存在性断言。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pytexlogs.cli.main import main
from pytexlogs.config import IgnoreSpec
from pytexlogs.core.engine import PipelineOptions, SummaryRenderRequest, run_pipeline
from pytexlogs.core.manager import LogParserManager
from pytexlogs.core.models import (
    REPORT_FILENAME_TEMPLATE,
    REPORT_SCHEMA_VERSION,
    LogEntry,
    LogLevel,
    ParseError,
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
    assert report.references.tracked is True
    assert report.references.total == 1
    report_path = Path(report.report_write.path or "")
    assert report_path.is_file()
    assert report_path.name == REPORT_FILENAME_TEMPLATE.format(jobname="main")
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
    monkeypatch.setattr("pytexlogs.cli._pipeline.collect_from_paths", lambda paths, args: [broken])

    rc, out, err = _run(["check", "broken.log", "--lang", "zh"], capsys)
    assert rc == 0
    assert "parser boom" in out
    assert "解析失败" in out
    assert err == ""

    rc, _out, _err = _run(["check", "broken.log", "--fail-on-parse-error", "--lang", "zh"], capsys)
    assert rc == 1


def test_baseline_rejects_export_json_shape(tmp_path: Path, capsys) -> None:
    """export 列表形状（无 tool_results）不能作为基线，必须返回用法错误 2。"""
    log = _make_log(tmp_path)
    baseline = tmp_path / "baseline.json"

    rc, _out, _err = _run(
        ["export", str(log), "--format", "json", "--output", str(baseline), "--lang", "zh"],
        capsys,
    )
    assert rc == 0
    assert json.loads(baseline.read_text(encoding="utf-8"))["results"]

    rc, out, err = _run(["check", str(log), "--baseline", str(baseline), "--lang", "zh"], capsys)
    assert rc == 2
    assert "tool_results" in err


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
        entries=[LogEntry(level=LogLevel.WARNING, file="main.tex", line=3, text="Font warning")],
    )
    monkeypatch.setattr("pytexlogs.cli._pipeline.collect_from_paths", lambda paths, args: [warning_only])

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


def test_pipeline_options_priority(tmp_path: Path) -> None:
    """显式参数 > PipelineOptions；options 的 summary 参数必须透传到渲染请求。"""
    _make_log(tmp_path)
    requests: list[SummaryRenderRequest] = []

    def fake_renderer(request: SummaryRenderRequest) -> None:
        requests.append(request)

    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        summary_renderer=fake_renderer,
        options=PipelineOptions(
            summary_width=55,
            summary_max_entries=1,
            show_hints=True,
            show_info=True,
        ),
    )
    assert len(requests) == 1
    first = requests[0]
    assert first.summary_width == 55
    assert first.summary_max_entries == 1
    assert first.show_hints is True
    assert first.show_info is True
    assert report.pipeline.render_ms >= 0

    report = run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        summary_renderer=fake_renderer,
        options=PipelineOptions(summary_width=55, summary_max_entries=1, show_hints=True),
        summary_width=48,
        summary_max_entries=2,
        show_hints=False,
    )
    second = requests[-1]
    assert second.summary_width == 48
    assert second.summary_max_entries == 2
    assert second.show_hints is False

    # 20 是历史默认值，但显式传 20 仍然必须优先于 options。
    run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        print_terminal=True,
        summary_renderer=fake_renderer,
        options=PipelineOptions(summary_max_entries=1),
        summary_max_entries=20,
    )
    assert requests[-1].summary_max_entries == 20

    run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=True, summary_renderer=fake_renderer)
    assert requests[-1].summary_max_entries == 20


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
    assert report.references.tracked is True

    payload = json.loads(Path(report.report_write.path or "").read_text(encoding="utf-8"))
    assert payload["pipeline"]["skipped_reasons"]["typo_step"] == "unregistered"
    assert payload["references"]["mode"] == "bibtex"


def test_old_schema_report_is_rejected(tmp_path: Path) -> None:
    """旧 schema_version 报告不再兼容，直接拒绝，不写迁移层。"""
    path = tmp_path / "old.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pipeline": {"total_steps": 1},
                "tool_results": [],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ParseError, match="版本过旧"):
        load_report(path)


def test_tool_result_fold_to_report_preserves_entries_and_stats() -> None:
    """ToolResult → ToolResultReport 经内部折叠 helper 保留条目与统计。"""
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

    report = ToolResultReport._from_tool_result(result)
    assert report.errors[0].text == "boom"
    assert report.warnings[0].text == "warn"
    assert report.stats["entries_count"] == 2


def test_manager_run_reports_matches_run(tmp_path: Path) -> None:
    _make_log(tmp_path)
    manager = LogParserManager()

    results = manager.run("main", tmp_path, steps=["pdflatex"])
    reports = manager.run_reports("main", tmp_path, steps=["pdflatex"])

    assert reports == [ToolResultReport._from_tool_result(result) for result in results]
