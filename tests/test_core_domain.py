"""core 领域逻辑直测：路径发现、FLS 汇总、报告装配、预算评估。

直接构造 fixture 报告断言领域结果，不经 CLI 适配层，不依赖终端文案。
"""

from __future__ import annotations

from pathlib import Path

from _entry_helpers import make_entry

from pytexlogs.core.budget import BudgetViolation, evaluate_budget
from pytexlogs.core.fls import collect_fls_missing
from pytexlogs.core.models import ToolResultReport
from pytexlogs.core.paths import (
    find_jobname_from_logs,
    find_tex_in_dir,
    iter_project_dirs,
    other_job_logs,
)
from pytexlogs.core.report import assemble_report

# ---------------------------------------------------------------- paths


def test_find_tex_in_dir_prefers_documentclass(tmp_path: Path) -> None:
    (tmp_path / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (tmp_path / "notes.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    # 两个都带 documentclass 时按 glob 排序取首个。
    assert find_tex_in_dir(tmp_path) == "main"


def test_find_tex_in_dir_falls_back_to_first_tex(tmp_path: Path) -> None:
    (tmp_path / "a.tex").write_text("plain body\n", encoding="utf-8")
    assert find_tex_in_dir(tmp_path) == "a"


def test_find_tex_in_dir_none_without_tex(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("log\n", encoding="utf-8")
    assert find_tex_in_dir(tmp_path) is None


def test_find_jobname_from_logs_picks_largest(tmp_path: Path) -> None:
    small = tmp_path / "appendix.log"
    big = tmp_path / "main.log"
    small.write_text("x\n", encoding="utf-8")
    big.write_text("x" * 200, encoding="utf-8")
    assert find_jobname_from_logs(tmp_path) == "main"


def test_find_jobname_from_logs_none_without_logs(tmp_path: Path) -> None:
    assert find_jobname_from_logs(tmp_path) is None


def test_iter_project_dirs_collects_log_and_tex_dirs(tmp_path: Path) -> None:
    nested = tmp_path / "src" / "chapters"
    nested.mkdir(parents=True)
    (nested / "ch1.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    build = tmp_path / "build"
    build.mkdir()
    (build / "main.log").write_text("log\n", encoding="utf-8")
    hidden = tmp_path / ".aux"
    hidden.mkdir()
    (hidden / "x.log").write_text("log\n", encoding="utf-8")

    dirs = iter_project_dirs(tmp_path)
    assert tmp_path not in dirs  # 根目录本身既无 .log 也无 .tex
    assert build in dirs
    assert nested in dirs
    assert hidden not in dirs


def test_other_job_logs_ignores_empty_and_current(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("x" * 100, encoding="utf-8")
    (tmp_path / "appendix.log").write_text("x" * 50, encoding="utf-8")
    (tmp_path / "empty.log").write_bytes(b"")
    assert other_job_logs(tmp_path, "main") == ["appendix"]
    assert other_job_logs(tmp_path, "appendix") == ["main"]


# ---------------------------------------------------------------- FLS 汇总


def test_collect_fls_missing_dedupes_and_aggregates(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "main.tex").write_text("", encoding="utf-8")
    fls_a = tmp_path / "main.fls"
    fls_a.write_text(
        f"PWD {work}\nINPUT main.tex\nINPUT gone.sty\nOUTPUT main.pdf\n",
        encoding="utf-8",
    )
    result_a = ToolResultReport(tool_name="pdflatex", fls_file=str(fls_a))
    result_b = ToolResultReport(tool_name="bibtex", fls_file=str(fls_a))  # 同一 .fls 去重

    missing_inputs, missing_outputs = collect_fls_missing([result_a, result_b])

    assert missing_inputs == [str(work / "gone.sty")]
    assert missing_outputs == [str(work / "main.pdf")]


def test_collect_fls_missing_empty_without_fls() -> None:
    result = ToolResultReport(tool_name="pdflatex", fls_file="")
    assert collect_fls_missing([result]) == ([], [])


# ---------------------------------------------------------------- 报告装配


def test_assemble_report_carries_pipeline_facts() -> None:
    entry = make_entry("error", "main.tex", 5, "Undefined control sequence.", rule_id="undefined_control")
    results = [
        ToolResultReport(
            tool_name="pdflatex",
            category="compile",
            entries=[entry],
            parse_exception={"type": "RuntimeError", "message": "boom"},
            source_path="main.log",
        )
    ]

    report = assemble_report(
        results,
        jobname="main",
        root_file="main.tex",
        auxdir=".",
        outcome="fatal",
        source="cli --write-report",
    )

    assert report.jobname == "main"
    assert report.root_file == "main.tex"
    assert report.auxdir == "."
    assert report.pipeline.outcome == "fatal"
    assert report.pipeline.references_tracked is False
    assert report.pipeline.parse_failures[0].step == "pdflatex"
    assert report.tool_results == results
    assert report.custom_fields["source"] == "cli --write-report"
    assert report.severity_counts["compile"]["error"] == 1


# ---------------------------------------------------------------- 预算评估


def test_evaluate_budget_warnings_and_non_error() -> None:
    warning = make_entry("warning", "main.tex", 1, "w")
    error = make_entry("error", "main.tex", 2, "e")
    results = [ToolResultReport(tool_name="pdflatex", entries=[warning, error])]

    violations = evaluate_budget(results, max_warnings=0, max_non_error=0)
    by_kind = {v.kind: v for v in violations}
    assert set(by_kind) == {"warnings", "non_error"}
    assert by_kind["warnings"] == BudgetViolation("warnings", None, 1, 0)
    assert by_kind["non_error"] == BudgetViolation("non_error", None, 1, 0)


def test_evaluate_budget_rule_with_hint_fallback() -> None:
    entry = make_entry("warning", "main.tex", 1, "Overfull \\hbox (3.0pt too wide) in paragraph")
    results = [ToolResultReport(tool_name="pdflatex", entries=[entry])]

    violations = evaluate_budget(results, max_rule_specs=["overfull_hbox=0"])
    assert violations == [BudgetViolation("rule", "overfull_hbox", 1, 0)]


def test_evaluate_budget_rejects_negative_and_bad_spec() -> None:
    results: list[ToolResultReport] = []
    for bad in (lambda: evaluate_budget(results, max_warnings=-1), lambda: evaluate_budget(results, max_non_error=-1)):
        try:
            bad()
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError("负预算必须抛 ValueError")

    for spec in ("overfull_hbox", "overfull_hbox=abc"):
        try:
            evaluate_budget(results, max_rule_specs=[spec])
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"非法规格 {spec} 必须抛 ValueError")
