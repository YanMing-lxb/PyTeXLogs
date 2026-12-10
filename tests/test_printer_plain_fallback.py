"""`display.printer` 非 TTY 降级的契约测试."""

from __future__ import annotations

import importlib.util
import io
import sys

import pytest

from pytexlogs.display import printer


class _NotATty(io.StringIO):
    def isatty(self) -> bool:  # noqa: D102 - 测试桩
        return False


class _Tty(io.StringIO):
    def isatty(self) -> bool:  # noqa: D102 - 测试桩
        return True


@pytest.fixture(autouse=True)
def _reset_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """每个用例前后都清掉全局 Console 缓存，避免互相污染。"""
    monkeypatch.setattr(printer, "_RICH_CONSOLE", None)
    monkeypatch.delenv("FORCE_COLOR", raising=False)


def test_non_tty_uses_fallback_console(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", _NotATty())
    assert isinstance(printer._get_console(), printer._FallbackConsole)


def test_force_color_keeps_rich_console(monkeypatch: pytest.MonkeyPatch) -> None:
    if importlib.util.find_spec("rich") is None:  # pragma: no cover - 可选依赖
        pytest.skip("rich 未安装")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(sys, "stdout", _NotATty())
    console = printer._get_console()
    assert not isinstance(console, printer._FallbackConsole)


def test_tty_keeps_rich_console(monkeypatch: pytest.MonkeyPatch) -> None:
    if importlib.util.find_spec("rich") is None:  # pragma: no cover - 可选依赖
        pytest.skip("rich 未安装")
    monkeypatch.setattr(sys, "stdout", _Tty())
    console = printer._get_console()
    assert not isinstance(console, printer._FallbackConsole)


def test_fallback_keeps_literal_brackets(monkeypatch: pytest.MonkeyPatch) -> None:
    """``[E]`` / ``[一般编译]`` 是字面标签，fallback 不能当 markup 剥掉。"""
    monkeypatch.setattr(sys, "stdout", _NotATty())
    console = printer._get_console()
    buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    console.print("[E] Missing character")
    assert buf.getvalue().strip() == "[E] Missing character"
