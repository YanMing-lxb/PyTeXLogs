"""sink 层契约：注入 Console 收 markup、策略矩阵、plain 隔离、logger 等级与并发。"""

from __future__ import annotations

import importlib.util
import io
import logging
import sys
import threading
from io import StringIO

import pytest

from pytexlogs.core.models import LogEntry, LogLevel, ParsedLog
from pytexlogs.display.model import LineKind, RenderLine, RenderSummary
from pytexlogs.display.renderer import render_summary
from pytexlogs.display.sinks import (
    ColorPolicy,
    ConsoleSink,
    LoggerSink,
    PlainSink,
    build_default_console,
    dispatch,
)


def _error_log() -> ParsedLog:
    return ParsedLog(
        category="compile",
        entries=[LogEntry(level=LogLevel.ERROR, file="main.tex", line=3, text="Bad math")],
    )


class _FakeConsole:
    """记录 print 调用的桩 Console；不做任何样式解析。"""

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def print(self, *objects: object, **kwargs: object) -> None:
        self.calls.append(objects)


class _NotATty(io.StringIO):
    def isatty(self) -> bool:  # noqa: D102 - 测试桩
        return False


class _Tty(io.StringIO):
    def isatty(self) -> bool:  # noqa: D102 - 测试桩
        return True


def _summary() -> RenderSummary:
    return render_summary([_error_log()], show_footer=False)


def test_injected_console_receives_markup() -> None:
    fake = _FakeConsole()
    dispatch(_summary(), sink="console", console=fake, policy=ColorPolicy.NEVER, stream=None)

    assert fake.calls
    all_markup = "\n".join(str(call[0]) for call in fake.calls)
    assert "[E]" in all_markup
    # markup 携带样式标签，plain 侧不应保留这些标签。
    assert "bold" in all_markup


def test_plain_sink_does_not_touch_injected_console() -> None:
    fake = _FakeConsole()
    buf = StringIO()
    dispatch(_summary(), sink="plain", console=fake, policy=ColorPolicy.AUTO, stream=buf)

    assert fake.calls == []
    output = buf.getvalue()
    assert "main.tex:3 --> Bad math" in output
    assert "\x1b[" not in output


def test_policy_never_returns_plain_sink(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", _Tty())
    sink = build_default_console(ColorPolicy.NEVER)
    assert isinstance(sink, PlainSink)


def test_policy_always_builds_console_on_non_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    if importlib.util.find_spec("rich") is None:  # pragma: no cover - 可选依赖
        pytest.skip("rich 未安装")
    monkeypatch.setattr(sys, "stdout", _NotATty())
    sink = build_default_console(ColorPolicy.ALWAYS)
    assert isinstance(sink, ConsoleSink)


def test_policy_auto_non_tty_is_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", _NotATty())
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    sink = build_default_console(ColorPolicy.AUTO)
    assert isinstance(sink, PlainSink)


def test_policy_auto_honors_no_color(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", _Tty())
    monkeypatch.setenv("NO_COLOR", "1")
    sink = build_default_console(ColorPolicy.AUTO)
    assert isinstance(sink, PlainSink)


def test_policy_auto_honors_force_color(monkeypatch: pytest.MonkeyPatch) -> None:
    if importlib.util.find_spec("rich") is None:  # pragma: no cover - 可选依赖
        pytest.skip("rich 未安装")
    monkeypatch.setattr(sys, "stdout", _NotATty())
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    sink = build_default_console(ColorPolicy.AUTO)
    assert isinstance(sink, ConsoleSink)


def test_policy_auto_dumb_term_is_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", _Tty())
    monkeypatch.setenv("TERM", "dumb")
    sink = build_default_console(ColorPolicy.AUTO)
    assert isinstance(sink, PlainSink)


def test_plain_sink_keeps_literal_brackets() -> None:
    sink = PlainSink()
    sink.emit(RenderLine(markup="[bold red][E][/]", plain="[E] Missing character", kind=LineKind.ENTRY, level="error"))
    assert sink.text() == "[E] Missing character"


def test_logger_sink_level_mapping() -> None:
    logger = logging.getLogger("pytexlogs.test.sink")
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = _Capture()
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        sink = LoggerSink(logger)
        sink.emit(RenderLine(markup="", plain="boom", kind=LineKind.ENTRY, level="error"))
        sink.emit(RenderLine(markup="", plain="warn", kind=LineKind.ENTRY, level="warning"))
        sink.emit(RenderLine(markup="", plain="info", kind=LineKind.ENTRY, level="info"))
    finally:
        logger.removeHandler(handler)

    assert [r.levelname for r in records] == ["ERROR", "WARNING", "INFO"]


def test_concurrent_render_has_no_shared_console_state() -> None:
    results: dict[str, str] = {}
    failures: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(language: str) -> None:
        try:
            barrier.wait(timeout=5)
            summary = render_summary([_error_log()], language=language, show_footer=False)
            results[language] = "\n".join(line.plain for line in summary.lines)
        except BaseException as exc:  # noqa: BLE001 - 线程内收集后再断言
            failures.append(exc)

    threads = [threading.Thread(target=worker, args=(lang,)) for lang in ("zh", "en")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not failures
    assert "错误汇总" in results["zh"]
    assert "Error Summary" in results["en"]
