"""CLI 引导层语言/颜色与 explain 退出码回归。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pytexlogs.cli import bootstrap
from pytexlogs.cli.commands import explain


def _set_no_lang(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTEXLOGS_LANG", raising=False)
    monkeypatch.delenv("LANG", raising=False)


def test_default_lang_env_has_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    """PYTEXLOGS_LANG 的 en/zh 前缀优先于 LANG 与系统 locale。"""
    _set_no_lang(monkeypatch)
    monkeypatch.setattr(bootstrap.locale, "getlocale", lambda: ("zh_CN", "UTF-8"))
    monkeypatch.setenv("PYTEXLOGS_LANG", "en_US")
    assert bootstrap.default_lang() == "en"

    monkeypatch.setattr(bootstrap.locale, "getlocale", lambda: ("en_US", "UTF-8"))
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("PYTEXLOGS_LANG", "zh_CN")
    assert bootstrap.default_lang() == "zh"


def test_default_lang_falls_back_to_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量未设置时看系统 locale；locale 异常时回退中文。"""
    _set_no_lang(monkeypatch)
    monkeypatch.setattr(bootstrap.locale, "getlocale", lambda: ("en_US", "UTF-8"))
    assert bootstrap.default_lang() == "en"

    monkeypatch.setattr(bootstrap.locale, "getlocale", lambda: ("zh_CN", "UTF-8"))
    assert bootstrap.default_lang() == "zh"

    def _boom() -> tuple[str, str]:
        raise RuntimeError("locale unavailable")

    monkeypatch.setattr(bootstrap.locale, "getlocale", _boom)
    assert bootstrap.default_lang() == "zh"


def test_should_use_color_plain_formats_and_modes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """非 text/落盘/never/非法模式一律 plain。"""
    monkeypatch.setattr(bootstrap, "rich_available", lambda: True)
    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: True)

    assert bootstrap.should_use_color(None, "json", None) is False
    assert bootstrap.should_use_color(None, "text", tmp_path / "out.txt") is False
    assert bootstrap.should_use_color("never", "text", None) is False
    assert bootstrap.should_use_color("unexpected", "text", None) is False


def test_should_use_color_missing_rich_forces_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    """rich 不可用时即使 --color always 也不能输出 ANSI。"""
    monkeypatch.setattr(bootstrap, "rich_available", lambda: False)
    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: True)

    assert bootstrap.should_use_color("always", "text", None) is False


def test_should_use_color_env_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    """NO_COLOR 压过 auto；FORCE_COLOR 在非 TTY 也开；TERM=dumb 强制关闭。"""
    monkeypatch.setattr(bootstrap, "rich_available", lambda: True)
    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)

    monkeypatch.setenv("NO_COLOR", "1")
    assert bootstrap.should_use_color("auto", "text", None) is False

    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: False)
    assert bootstrap.should_use_color("auto", "text", None) is True

    monkeypatch.delenv("FORCE_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert bootstrap.should_use_color("auto", "text", None) is False


def test_should_use_color_auto_uses_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    """没有环境变量时 auto 只看 TTY。"""
    monkeypatch.setattr(bootstrap, "rich_available", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)

    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: True)
    assert bootstrap.should_use_color(None, "text", None) is True

    monkeypatch.setattr(bootstrap, "stdout_is_tty", lambda: False)
    assert bootstrap.should_use_color(None, "text", None) is False


def _explain_args(text: list[str]) -> SimpleNamespace:
    return SimpleNamespace(text=text, jobname=None, root_file=None, tool=None)


def test_explain_empty_text_returns_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """没有文本时返回 2，并在 stderr 给出用法。"""
    rc = explain.run(_explain_args([]), "zh")

    assert rc == 2
    assert "请给出一段日志文本" in capsys.readouterr().err


def test_explain_without_match_returns_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """没有匹配到 hint 时返回 1；匹配时打印命令并返回 0。"""
    monkeypatch.setattr(explain, "hint_for_text", lambda *args, **kwargs: None)
    rc = explain.run(_explain_args(["unknown snippet"]), "zh")
    assert rc == 1
    assert "没有匹配到内置建议" in capsys.readouterr().err
