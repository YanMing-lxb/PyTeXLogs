"""Task 5 结构化导出（JSON）测试（TR-5.1 + Check-5.5）。"""

import json

from pytexlogs import run_pipeline, to_json

_SAMPLE_LOG_TEXT = """This is pdfTeX, Version 3.14159265-2.6-1.40.25
(./sample.tex
LaTeX Warning: Reference `missing' on page 1 undefined on input line 3.
! Undefined control sequence.
l.5 \\badcmd
Output written on sample.pdf (1 page, 1000 bytes).
Transcript written on sample.log.
"""

_CITATION_LOG_TEXT = """This is pdfTeX, Version 3.14159265-2.6-1.40.25
LaTeX Warning: Citation `Smith2020' undefined on input line 3.
Transcript written on main.log.
"""


def test_to_json_has_keys():
    """TR-5.1：to_json 结果解析成功，含 __format__ / pytexlogs_version / meta / tool_results。"""
    from pytexlogs.base import version as _version
    from pytexlogs.core.models import REPORT_SCHEMA_VERSION

    report = run_pipeline(captured_outputs={"pdflatex": _SAMPLE_LOG_TEXT})
    raw = to_json(report)
    data = json.loads(raw)

    assert data["__format__"] == "pytexlogs-json-v1"
    assert data["pytexlogs_version"] == _version.__version__
    assert data.get("report_schema") == REPORT_SCHEMA_VERSION
    assert "meta" in data
    assert "tool_results" in data


def test_to_json_includes_structured_hints():
    """JSON 顶层 hints 必须能拿到工具作用域与项目 jobname。"""
    report = run_pipeline(
        jobname="main",
        captured_outputs={"pdflatex": _CITATION_LOG_TEXT},
    )
    data = json.loads(to_json(report))
    assert data["hints"], "JSON 没有导出任何 hint"
    hint = data["hints"][0]
    assert hint["hint"]["kind"] == "undefined_citation"
    assert hint["hint"]["commands"] == ["biber main", "bibtex main"]
    assert hint["tool"] == "pdflatex"

    no_hints = json.loads(to_json(report, include_hints=False))
    assert "hints" not in no_hints


def test_empty_no_crash():
    """Check-5.5：空输入 to_json 不抛异常，返回合法结构。"""
    payload = json.loads(to_json([]))
    assert payload["results"] == []
