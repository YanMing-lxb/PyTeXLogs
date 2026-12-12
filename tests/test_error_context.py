"""B3：错误帧上下文（Runaway argument? / <argument> / See the ...）。"""

from __future__ import annotations

import io
import json

from pytexlogs.core.models import ParsedLog
from pytexlogs.display import format_summary_plain, print_summary
from pytexlogs.exporters.json_exporter import to_json
from pytexlogs.parsers.latex import LatexLogParser

_LOG = """\
! Undefined control sequence.
Runaway argument?
{abc
See the LaTeX manual or LaTeX Companion for explanation.
Type  H <return>  for immediate help.
l.5 \\foo
"""


def _parsed() -> ParsedLog:
    return LatexLogParser().parse(_LOG)


def test_error_frame_keeps_context_without_changing_text() -> None:
    entry = _parsed().entries[0]
    assert entry.level.value == "error"
    assert entry.context is not None
    assert "Runaway argument?" in entry.context
    assert "See the LaTeX manual" in entry.context
    # text 快照保持旧行为（上下文仍拼在正文里），避免下游文本断言失效。
    assert "Runaway argument?" in entry.text


def test_summary_shows_context_only_when_requested() -> None:
    parsed = _parsed()
    shown = format_summary_plain(
        print_summary(
            [parsed],
            show_context=True,
            show_footer=False,
            use_logger=False,
            stream=io.StringIO(),
            sink="plain",
        )
    )
    assert "↳ Runaway argument?" in shown

    hidden = format_summary_plain(
        print_summary(
            [parsed],
            show_context=False,
            show_footer=False,
            use_logger=False,
            stream=io.StringIO(),
            sink="plain",
        )
    )
    assert "↳" not in hidden


def test_json_exports_context_field() -> None:
    data = json.loads(to_json(_parsed()))
    first = data["results"][0]["entries"][0]
    assert "Runaway argument?" in first["context"]
