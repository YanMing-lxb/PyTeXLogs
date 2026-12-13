"""0.6.0 等级语义回归：TYPESET 是"提示"，排在 INFO 之后，不算 warning。"""

from _entry_helpers import make_entry

from pytexlogs import (
    LEVEL_DISPLAY,
    LEVEL_LABEL,
    LEVEL_NAME,
    LEVEL_ORDER,
    LogEntry,
    LogLevel,
    ParsedPipelineReport,
    ToolResultReport,
    filter_severity,
)
from pytexlogs.cli.args import _SEVERITY_LEVEL
from pytexlogs.core.models import _SEVERITY_RANK
from pytexlogs.exporters.json import filter_by_level


def test_typeset_is_below_info_in_severity() -> None:
    """ERROR < WARNING < INFO < TYPESET（0.5 把 TYPESET 排在 INFO 前面）。"""
    assert LogLevel.ERROR < LogLevel.WARNING < LogLevel.INFO < LogLevel.TYPESET
    assert _SEVERITY_RANK[LogLevel.ERROR] == 0
    assert _SEVERITY_RANK[LogLevel.TYPESET] == 3


def test_prompt_levels_after_typeset() -> None:
    """排版类提示（字体/图形/页面）比 TYPESET 更靠后，且都弱于 INFO。"""
    for level in (LogLevel.FONT, LogLevel.GRAPHIC, LogLevel.PAGE):
        assert level > LogLevel.INFO
        assert level.severity > LogLevel.TYPESET.severity


def test_all_severity_keeps_typesetting_entries() -> None:
    """``--severity all`` 必须连提示级一起输出（0.5 把它映射成 INFO，提示被丢掉）。"""
    entries = [
        LogEntry(level=LogLevel.TYPESET, file="a.tex", line=1, text="Overfull \\hbox"),
        LogEntry(level=LogLevel.INFO, file="a.tex", line=2, text="note"),
    ]
    kept = filter_severity(entries, min_level=_SEVERITY_LEVEL["all"])
    assert [e.text for e in kept] == ["Overfull \\hbox", "note"]


def test_info_severity_excludes_prompt_levels() -> None:
    """``--severity info`` 是"只要 info 及以上严重度"，提示级不进来。"""
    entries = [
        LogEntry(level=LogLevel.TYPESET, file="a.tex", line=1, text="Overfull \\hbox"),
        LogEntry(level=LogLevel.INFO, file="a.tex", line=2, text="note"),
    ]
    kept = filter_severity(entries, min_level=LogLevel.INFO)
    assert [e.text for e in kept] == ["note"]


def test_warning_filter_excludes_typesetting() -> None:
    """``--severity warning`` 只留 error/warning，Overfull 这类提示被过滤掉。"""
    entries = [
        LogEntry(level=LogLevel.ERROR, file="a.tex", line=1, text="err"),
        LogEntry(level=LogLevel.WARNING, file="a.tex", line=2, text="warn"),
        LogEntry(level=LogLevel.TYPESET, file="a.tex", line=3, text="Overfull \\hbox"),
    ]
    kept = filter_severity(entries, min_level=LogLevel.WARNING)
    assert [e.level for e in kept] == [LogLevel.ERROR, LogLevel.WARNING]


def test_report_filter_counts_all_log_levels() -> None:
    """报告过滤后的 severity_counts 必须包含 font/graphic/page 自己的桶。"""
    report = ParsedPipelineReport(
        tool_results=[
            ToolResultReport(
                tool_name="pdflatex",
                category="compile",
                entries=[
                    make_entry("font", "a.tex", 1, "font warning"),
                    make_entry("graphic", "a.tex", 2, "graphic warning"),
                    make_entry("error", "a.tex", 3, "error"),
                ],
            )
        ]
    )
    filtered = filter_by_level(report, LogLevel.PAGE)
    bucket = filtered.severity_counts["compile"]
    assert bucket["font"] == 1
    assert bucket["graphic"] == 1
    assert bucket["error"] == 1
    assert bucket["total"] == 3


def test_level_order_matches_enum_severity() -> None:
    """展示分组顺序与枚举 severity 顺序一致（INFO 在 TYPESET 之前）。"""
    assert list(LEVEL_ORDER) == [lv.value for lv in sorted(LogLevel, key=lambda x: x.severity)]
    assert list(LEVEL_ORDER) == list(LEVEL_NAME.values())


def test_level_label_covers_all_levels() -> None:
    """短标签覆盖全部等级，且与元数据里的 short_label 同源。"""
    assert set(LEVEL_LABEL) == {lv.value for lv in LogLevel}
    for name, meta in LEVEL_DISPLAY.items():
        assert LEVEL_LABEL[name] == meta.short_label
        assert meta.short_label


def test_level_titles_and_labels_have_english() -> None:
    """英文 locale 下七个等级的标题/短标签都有映射，不回退到中文。"""
    from pytexlogs.display.formatter import _BuiltinDictTranslations

    def _has_cjk(s: str) -> bool:
        return any("一" <= ch <= "鿿" for ch in s)

    for meta in LEVEL_DISPLAY.values():
        assert meta.title in _BuiltinDictTranslations, meta.title
        assert meta.short_label in _BuiltinDictTranslations, meta.short_label
        assert not _has_cjk(_BuiltinDictTranslations[meta.title]), meta.title
        assert not _has_cjk(_BuiltinDictTranslations[meta.short_label]), meta.short_label
