"""rule_id 轻量匹配与 ignore 过滤的语义回归测试。"""

from __future__ import annotations

import pytest
from _entry_helpers import make_entry

from pytexlogs.config import IgnoreSpec
from pytexlogs.core import hints
from pytexlogs.core.hints import RULE_IDS, Hint, _Rule, _rule_id_for_text, hint_for_entry
from pytexlogs.core.ignore import apply_ignore
from pytexlogs.core.models import LogEntry, ToolResultReport


def _entry(text: str, *, tool_name: str = "pdflatex") -> LogEntry:
    """构造一个最小的报告条目。"""
    return make_entry("error", "main.tex", text=text)


def _report(*texts: str) -> ToolResultReport:
    """把若干文本包成单个工具报告。"""
    return ToolResultReport(
        tool_name="pdflatex",
        entries=[_entry(text) for text in texts],
        stats={},
    )


@pytest.mark.parametrize(
    "text",
    [
        "! Emergency stop.\n! Undefined control sequence.",
        "! Undefined control sequence.\nl.9 \\badcmd",
        "Overfull \\hbox (12.0pt too wide) in paragraph at lines 1--2",
        "no matching diagnostic here",
        "This tutorial explains what an Undefined control sequence means.",
    ],
)
def test_rule_id_matches_hint_for_entry(text: str) -> None:
    """轻量路径与完整的 hint_for_entry 必须命中同一条规则。"""
    expected = hint_for_entry(_entry(text))
    expected_rule = expected.rule_id if expected is not None else None
    assert _rule_id_for_text(text, frozenset(RULE_IDS)) == expected_rule


def test_rule_id_keeps_earlier_rule_precedence() -> None:
    """目标规则不是首条命中时，返回前序规则以保持先命中者优先。"""
    text = "! Emergency stop.\n! Undefined control sequence.\nl.3 \\badcmd"
    assert _rule_id_for_text(text, frozenset({"undefined_control"})) == "fatal"
    assert _rule_id_for_text(text, frozenset({"fatal", "undefined_control"})) == "fatal"


def test_rule_id_stops_after_last_target() -> None:
    """目标规则之后的规则不参与查询，避免为无关规则白扫全表。"""
    text = "Overfull \\hbox (12.0pt too wide) in paragraph at lines 1--2"
    assert _rule_id_for_text(text, frozenset({"undefined_control"})) is None


@pytest.mark.parametrize(
    ("tool_name", "expected"),
    [("biber", "biber_case_mismatch"), ("latex", None)],
)
def test_rule_id_respects_tool_scope(tool_name: str, expected: str | None) -> None:
    """biber 专用规则仍按工具上下文隔离。"""
    text = "WARN - case mismatch between cite key and entry key"
    assert _rule_id_for_text(text, frozenset({"biber_case_mismatch"}), tool_name=tool_name) == expected


def test_rule_id_skips_builder_that_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """匹配成功但 builder 放弃时，不能误报该规则 id。"""
    skipped = _Rule("fake_skipped", lambda _text: True, lambda _context: None)
    hit = _Rule("fake_hit", lambda _text: True, lambda _context: Hint(text="hit"))
    monkeypatch.setattr(hints, "_RULES", (skipped, hit))
    monkeypatch.setattr(hints, "_RULE_INDEX", {"fake_skipped": 0, "fake_hit": 1})

    assert _rule_id_for_text("anything", frozenset({"fake_skipped", "fake_hit"})) == "fake_hit"


def test_apply_ignore_rule_precedence_and_counts() -> None:
    """ignore 的多个 rule 仍按首条命中的规则统计。"""
    report = _report("! Emergency stop.\n! Undefined control sequence.\nl.3 \\badcmd")
    filtered, counts = apply_ignore(
        [report],
        [IgnoreSpec(rule="fatal"), IgnoreSpec(rule="undefined_control")],
        language="en",
    )
    assert filtered[0].entries == []
    assert counts == [1, 0]


def test_apply_ignore_without_counts_keeps_filtering() -> None:
    """关闭统计只影响计数完整性，不改变过滤结果。"""
    report = _report("first warning", "second warning", "kept info")
    rules = [IgnoreSpec(text="first"), IgnoreSpec(text="second")]

    filtered_with, counts_with = apply_ignore([report], rules, language="en")
    filtered_without, counts_without = apply_ignore(
        [report],
        rules,
        language="en",
        collect_counts=False,
    )

    assert [entry.text for entry in filtered_with[0].entries] == ["kept info"]
    assert [entry.text for entry in filtered_without[0].entries] == ["kept info"]
    assert counts_with == [1, 1]
    # 未展示统计时允许不完整，但仍保留与规则列表一致的形状。
    assert len(counts_without) == len(rules)


def test_apply_ignore_without_rules_returns_unchanged() -> None:
    report = _report("anything")
    filtered, counts = apply_ignore([report], [], language="en")
    assert filtered[0] is report
    assert counts == []


def test_file_pattern_skips_entry_with_missing_file() -> None:
    entry = make_entry("warning", None, text="Overfull \\hbox")
    report = ToolResultReport(tool_name="pdflatex", entries=[entry], stats={})
    filtered, counts = apply_ignore([report], [IgnoreSpec(file="*.tex")], language="en")
    assert filtered[0].entries == [entry]
    assert counts == [0]


def test_tool_mismatch_keeps_entry() -> None:
    report = ToolResultReport(
        tool_name="lualatex",
        entries=[_entry("! Emergency stop.")],
        stats={},
    )
    filtered, counts = apply_ignore(
        [report],
        [IgnoreSpec(tool="pdflatex", text="Emergency stop")],
        language="en",
    )
    assert filtered[0].entries == report.entries
    assert counts == [0]


def test_entry_rule_id_direct_match_filters() -> None:
    entry = make_entry("error", "main.tex", text="Fatal", rule_id="fatal")
    report = ToolResultReport(tool_name="pdflatex", entries=[entry], stats={})
    filtered, counts = apply_ignore([report], [IgnoreSpec(rule="fatal")], language="en")
    assert filtered[0].entries == []
    assert counts == [1]


def test_fully_kept_report_reuses_original_object() -> None:
    report = _report("unrelated info")
    filtered, counts = apply_ignore([report], [IgnoreSpec(text="ZZZ_NOMATCH")], language="en")
    assert filtered[0] is report
    assert counts == [0]
