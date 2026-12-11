"""稳定诊断 ID（``rule_id``）：解析器结构化 ID、hints 回退、SARIF 与 baseline。

目标：同一类问题即使上游文案改写，也能在 SARIF 规则、baseline 去重和
``--max-rule`` 预算里保持同一身份。
"""

import json
from pathlib import Path

from pytexlogs.cli.main import _entry_key, _filter_against_baseline
from pytexlogs.core.engine import run_pipeline
from pytexlogs.core.models import ReportEntry, ToolResultReport
from pytexlogs.exporters.csv_exporter import to_csv
from pytexlogs.exporters.sarif_exporter import to_sarif
from pytexlogs.parsers.latex import LatexLogParser

_LOG = (
    "Overfull \\hbox (12.3pt too wide) in paragraph at lines 40--41\n"
    "LaTeX Warning: Reference `foo' undefined on input line 5.\n"
    "LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.\n"
    "Missing character: There is no \\ (U+005C) in font cmr10!\n"
)


def test_parser_assigns_structural_rule_ids() -> None:
    parsed = LatexLogParser(root_file="main.tex").parse(_LOG)

    def rule_of(needle: str) -> str | None:
        return next(entry.rule_id for entry in parsed.entries if needle in entry.text)

    assert rule_of("Overfull") == "overfull_hbox"
    assert rule_of("undefined") == "undefined_reference"
    assert rule_of("Rerun") == "rerun_crossrefs"
    assert rule_of("Missing character") == "missing_glyph"


def test_engine_falls_back_to_hint_rule_for_unstructured_errors(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text(
        "! Undefined control sequence.\nl.5 \\foobar\n",
        encoding="utf-8",
    )
    report = run_pipeline(jobname="main", auxdir=str(tmp_path), steps=["pdflatex"], print_terminal=False)
    entries = [e for tr in report.tool_results for e in tr.entries]
    assert entries and entries[0].rule_id
    # 回退命中的是 hints 规则表里的具体规则，而不是空值或通用的 log_hint。
    assert entries[0].rule_id != "log_hint"


def test_baseline_matches_by_rule_when_wording_changes(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {
                "results": [
                    {
                        "tool_name": "latex",
                        "category": "compile",
                        "entries": [
                            {
                                "level": "error",
                                "file": "a.tex",
                                "line": 1,
                                "text": "File `x.sty' not found.",
                                "rule_id": "missing_file",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    current = [
        ToolResultReport(
            tool_name="latex",
            category="compile",
            entries=[
                ReportEntry(
                    level="error",
                    file="a.tex",
                    line=3,
                    text="LaTeX Error: File `x.sty' not found (new wording).",
                    rule_id="missing_file",
                )
            ],
        )
    ]

    filtered = _filter_against_baseline(current, baseline)
    assert filtered[0].entries == []


def test_entry_key_has_rule_and_legacy_variants() -> None:
    keys = _entry_key("error", "a.tex", 1, "same text", "missing_file")
    assert any(key.startswith("rule|") for key in keys)
    assert any(key.startswith("text|") for key in keys)


def test_sarif_uses_rule_ids_and_style_switch() -> None:
    report = ToolResultReport(
        tool_name="latex",
        category="compile",
        entries=[
            ReportEntry(level="error", file="a.tex", line=1, text="bad", rule_id="missing_file"),
            ReportEntry(level="error", file="a.tex", line=2, text="worse", rule_id="overfull_hbox"),
        ],
    )
    sarif = to_sarif([report])
    assert [r["ruleId"] for r in sarif["runs"][0]["results"]] == [
        "pytexlogs/missing_file",
        "pytexlogs/overfull_hbox",
    ]

    legacy = to_sarif([report], rule_id_style="level")
    assert {r["ruleId"] for r in legacy["runs"][0]["results"]} == {"pytexlogs/error"}


def test_csv_header_appends_rule_id() -> None:
    report = ToolResultReport(
        tool_name="latex",
        category="compile",
        entries=[ReportEntry(level="warning", file="a.tex", line=1, text="w", rule_id="overfull_hbox")],
    )
    header = to_csv([report]).splitlines()[0].split(",")
    assert header[-1] == "rule_id"
    assert header[:8] == ["file", "line", "level", "category", "tool", "text", "hint", "source_path"]
