"""B2：坏盒子的结构化数值、行范围与「最宽盒子」排行。"""

from __future__ import annotations

import io

from pytexlogs.core.models import LogEntry, LogLevel, ParsedLog
from pytexlogs.display import format_summary_plain, print_summary
from pytexlogs.exporters.sarif_exporter import to_sarif
from pytexlogs.parsers.latex import LatexLogParser


def _entries(text: str) -> list[LogEntry]:
    return LatexLogParser().parse(text).entries


def test_paragraph_overfull_records_range_and_magnitude() -> None:
    entries = _entries("Overfull \\hbox (12.34pt too wide) in paragraph at lines 40--42\n[]\\T1/cmr/m/n/10 foo\n")
    assert len(entries) == 1
    entry = entries[0]
    assert (entry.line, entry.line_end) == (40, 42)
    assert entry.metrics == {"kind": "hbox", "magnitude_pt": 12.34}
    assert entry.rule_id == "overfull_hbox"


def test_output_underfull_records_page_and_badness() -> None:
    entries = _entries("Underfull \\vbox (badness 10000) has occurred while \\output is active [7]\n")
    assert len(entries) == 1
    entry = entries[0]
    assert entry.line == 1
    assert entry.page == 7
    assert entry.metrics == {"kind": "vbox", "badness": 10000}
    assert entry.rule_id == "underfull_vbox"


def test_non_numeric_page_is_dropped() -> None:
    entries = _entries("Underfull \\hbox (badness 10000) has occurred while \\output is active [iv]\n")
    assert entries[0].page is None


def _box_entry(pt: float, line: int) -> LogEntry:
    return LogEntry(
        LogLevel.TYPESET,
        "main.tex",
        line,
        f"Overfull \\hbox ({pt}pt too wide) in paragraph at lines {line}--{line + 1}",
        line_end=line + 1,
        metrics={"kind": "hbox", "magnitude_pt": pt},
    )


def test_summary_top_boxes_is_sorted_and_gated_by_show_info() -> None:
    parsed = ParsedLog(entries=[_box_entry(3.0, 10), _box_entry(20.5, 30), _box_entry(9.9, 20)])

    shown = format_summary_plain(
        print_summary(
            [parsed],
            show_info=True,
            top_boxes=2,
            show_footer=False,
            use_logger=False,
            stream=io.StringIO(),
            sink="plain",
        )
    )
    assert "最宽盒子 Top 2" in shown
    assert shown.index("20.50pt") < shown.index("9.90pt")
    assert "3.00pt" not in shown.split("最宽盒子", 1)[1]

    hidden = format_summary_plain(
        print_summary(
            [parsed],
            show_info=False,
            top_boxes=2,
            show_footer=False,
            use_logger=False,
            stream=io.StringIO(),
            sink="plain",
        )
    )
    assert "最宽盒子" not in hidden


def test_summary_top_boxes_filters_by_min_box_pt() -> None:
    parsed = ParsedLog(entries=[_box_entry(3.0, 10), _box_entry(20.5, 30), _box_entry(9.9, 20)])
    shown = format_summary_plain(
        print_summary(
            [parsed],
            show_info=True,
            top_boxes=5,
            min_box_pt=10.0,
            show_footer=False,
            use_logger=False,
            stream=io.StringIO(),
            sink="plain",
        )
    )
    block = shown.split("最宽盒子", 1)[1]
    assert "20.50pt" in block
    assert "9.90pt" not in block
    assert "3.00pt" not in block


def test_cli_min_box_pt_filters_rank(tmp_path) -> None:
    import subprocess
    import sys

    (tmp_path / "main.log").write_text(
        "Overfull \\hbox (3.00pt too wide) in paragraph at lines 1--2\n"
        "Overfull \\hbox (20.00pt too wide) in paragraph at lines 5--6\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytexlogs",
            "check",
            "main.log",
            "--severity",
            "all",
            "--top-boxes",
            "5",
            "--min-box-pt",
            "10",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    block = proc.stdout.split("最宽盒子", 1)[1]
    assert "20.00pt" in block
    assert "3.00pt" not in block


def test_sarif_region_carries_end_line() -> None:
    parsed = ParsedLog(entries=[_box_entry(12.0, 40)])
    data = to_sarif(parsed)
    region = data["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["region"]
    assert region == {"startLine": 40, "endLine": 41}
