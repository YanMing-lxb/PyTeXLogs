"""``python -m pytexlogs`` 与 CLI 子包惰性导出的进程内回归。"""

from __future__ import annotations

import runpy
import sys

import pytest

import pytexlogs.cli as cli_pkg


def test_python_m_pytexlogs_runs_main_module(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``__main__.py`` 必须复用 _entry 的 --version 快速路径并返回 0。"""
    monkeypatch.setattr(sys, "argv", ["pytexlogs", "--version"])

    with pytest.raises(SystemExit) as exc:
        runpy.run_module("pytexlogs", run_name="__main__")

    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("pytexlogs ")


def test_cli_package_lazy_main_export(monkeypatch: pytest.MonkeyPatch) -> None:
    """包属性缺失时 ``_load_main`` 要按需导入并缓存函数。"""
    monkeypatch.delattr(cli_pkg, "main", raising=False)

    assert callable(cli_pkg.main)
    assert cli_pkg.__dict__["main"] is cli_pkg.main


def test_cli_package_unknown_attribute() -> None:
    """未登记的包属性必须立刻抛 AttributeError。"""
    with pytest.raises(AttributeError, match="has no attribute"):
        cli_pkg.__getattr__("not_a_real_attribute")
