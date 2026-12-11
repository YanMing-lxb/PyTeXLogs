"""C1：最小真实格式日志夹具的端到端字段回归。

夹具保留 TeX 发行版真实输出的关键行（文件头、坏盒子、未定义引用、
``Output written``），用于锁住 entries / rule_id / metrics / outcome
四类字段，避免只靠合成正则串回归。
"""

from __future__ import annotations

import shutil
from pathlib import Path

from pytexlogs.core.engine import run_pipeline
from pytexlogs.parsers.latex import LatexLogParser

FIXTURE = Path(__file__).parent / "fixtures" / "latex_real" / "overfull_undefined.log"


def test_real_fixture_entries_rule_ids_and_metrics() -> None:
    parsed = LatexLogParser(root_file="main.tex").parse(FIXTURE.read_text(encoding="utf-8"))
    overfull = next(entry for entry in parsed.entries if "Overfull" in entry.text)
    assert overfull.rule_id == "overfull_hbox"
    assert overfull.metrics == {"kind": "hbox", "magnitude_pt": 12.34}
    assert (overfull.line, overfull.line_end) == (10, 11)

    undefined = next(entry for entry in parsed.entries if entry.rule_id == "undefined_reference")
    assert "fig:a" in undefined.text


def test_real_fixture_pipeline_outcome_ok(tmp_path: Path) -> None:
    shutil.copyfile(FIXTURE, tmp_path / "main.log")
    report = run_pipeline(jobname="main", auxdir=tmp_path, print_terminal=False)
    assert report.pipeline.outcome == "ok"
    assert report.pipeline.failed_steps == []
    assert any(
        getattr(entry, "rule_id", None) == "overfull_hbox" for tool in report.tool_results for entry in tool.entries
    )
