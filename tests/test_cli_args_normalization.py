"""CLI 裸路径归一化与路径识别回归。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs.cli.args import _looks_like_path, _normalize_argv


def test_looks_like_path_special_tokens_and_suffixes(tmp_path: Path) -> None:
    """``-``/``.``、路径分隔符、已存在文件与已知日志后缀都算路径。"""
    assert _looks_like_path("-") is True
    assert _looks_like_path(".") is True
    assert _looks_like_path("~/main.log") is True
    assert _looks_like_path("dir/main.log") is True
    assert _looks_like_path("dir\\main.log") is True

    existing = tmp_path / "anything"
    existing.write_text("", encoding="utf-8")
    assert _looks_like_path(str(existing)) is True
    assert _looks_like_path("MAIN.LOG") is True
    assert _looks_like_path("badcmd") is False


def test_looks_like_path_oserror_is_treated_as_non_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Path.exists 抛权限/长路径异常时不能阻断参数解析。"""

    def _raise(_self: Path) -> bool:
        raise OSError("path too long")

    monkeypatch.setattr(Path, "exists", _raise)

    assert _looks_like_path("no-suffix-token") is False


def test_normalize_argv_inserts_check_before_bare_path() -> None:
    """裸路径、选项后的路径都要补成显式 check。"""
    assert _normalize_argv(["main.log"]) == ["check", "main.log"]
    assert _normalize_argv(["--lang", "en", "main.log"]) == ["--lang", "en", "check", "main.log"]
    assert _normalize_argv(["--jobname=main", "main.log"]) == ["--jobname=main", "check", "main.log"]


def test_normalize_argv_handles_double_dash_and_unknown_subcommand() -> None:
    """``--`` 之后按位置参数处理并把 check 插在 -- 之前；未知子命令不补 check。"""
    assert _normalize_argv(["--", "main.log"]) == ["check", "--", "main.log"]
    assert _normalize_argv(["--lang", "en", "--", "main.log"]) == [
        "--lang",
        "en",
        "check",
        "--",
        "main.log",
    ]
    assert _normalize_argv(["badcmd"]) == ["badcmd"]
