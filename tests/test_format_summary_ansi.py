"""R5：``format_summary_ansi`` 辅助函数——ANSI 输出、纯文本降级与公共导出登记。"""

from __future__ import annotations

import re

import pytexlogs
from pytexlogs import (
    LogEntry,
    LogLevel,
    format_summary_ansi,
    format_summary_markup,
    format_summary_plain,
    render_summary,
)

CSI = re.compile(r"\x1b\[[0-9;]*m")


def _summary() -> object:
    entries = [
        LogEntry(level=LogLevel.ERROR, file="main.tex", line=3, text="Undefined control sequence."),
        LogEntry(level=LogLevel.WARNING, file="main.tex", line=10, text="Reference `sec:x' undefined."),
    ]
    return render_summary(entries, show_hints=False)


def test_color_false_matches_plain() -> None:
    summary = _summary()
    assert format_summary_ansi(summary, color=False) == format_summary_plain(summary)


def test_ansi_output_carries_escape_sequences() -> None:
    summary = _summary()
    out = format_summary_ansi(summary)

    assert CSI.search(out), "ANSI 输出缺少 SGR 转义序列"
    # 纯文本口径不变：等级符号仍在，markup/plain 契约未被破坏。
    plain = format_summary_plain(summary)
    assert "[E]" in plain
    assert "[W]" in plain
    assert format_summary_markup(summary)


def test_error_line_uses_red_sgr() -> None:
    summary = _summary()
    out = format_summary_ansi(summary)
    # 标准 8 色：红 = 31；粗体红可能是 1;31。
    assert re.search(r"\x1b\[(?:1;)?31m", out), out


def test_public_export_registered() -> None:
    assert "format_summary_ansi" in pytexlogs.__all__
    assert pytexlogs.format_summary_ansi is format_summary_ansi


class _SpyConsole:
    """记录 print 调用的假 Console；不依赖 rich 即可验证注入复用路径。"""

    def __init__(self) -> None:
        self.printed: list[str] = []

    def print(self, markup: str) -> None:
        self.printed.append(markup)


def test_injected_console_reused_for_emission() -> None:
    summary = _summary()
    spy = _SpyConsole()
    out = format_summary_ansi(summary, console=spy)

    assert out == ""
    assert len(spy.printed) == len(summary.lines)
    # 注入路径落 markup 源串；颜色策略由注入的 console 自己决定。
    assert spy.printed[0]


def test_color_false_with_injected_console_still_plain() -> None:
    summary = _summary()
    spy = _SpyConsole()
    out = format_summary_ansi(summary, color=False, console=spy)
    assert out == format_summary_plain(summary)
    assert spy.printed == []
