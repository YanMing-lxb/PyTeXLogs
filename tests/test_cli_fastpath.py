"""CLI `--version` 快速路径的契约测试.

快速路径必须在**不构造 argparse parser** 的前提下，输出与 argparse 完全一致。
"""

from __future__ import annotations

import contextlib
import importlib
import io

import pytest

from pytexlogs.cli import main as cli_main


def test_version_output_matches_argparse() -> None:
    """逐字节对齐 argparse 的 version action（含换行与退出码）。"""
    from pytexlogs.cli.args import build_parser

    fast_out = io.StringIO()
    with contextlib.redirect_stdout(fast_out):
        rc = cli_main(["--version"])
    assert rc == 0

    ref_out = io.StringIO()
    with contextlib.redirect_stdout(ref_out):
        with pytest.raises(SystemExit) as excinfo:
            build_parser().parse_args(["--version"])
    assert excinfo.value.code == 0
    assert fast_out.getvalue() == ref_out.getvalue()


def test_version_fast_path_skips_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--version` 不应触发 build_parser，否则快速路径等于没做。"""
    main_module = importlib.import_module("pytexlogs.cli.main")

    def _boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("--version 不应构造 argparse parser")

    monkeypatch.setattr(main_module, "build_parser", _boom)
    assert main_module.main(["--version"]) == 0


def test_version_flag_with_other_args_still_uses_argparse(monkeypatch: pytest.MonkeyPatch) -> None:
    """混合参数（如 `check --version`）不能被快速路径截胡。"""
    main_module = importlib.import_module("pytexlogs.cli.main")

    calls: list[int] = []
    real_build_parser = main_module.build_parser

    def _counted() -> object:
        calls.append(1)
        return real_build_parser()

    monkeypatch.setattr(main_module, "build_parser", _counted)
    # 子命令后的 --version 不被 argparse 接受：走 parser 后按参数错误返回 2。
    assert main_module.main(["check", "--version"]) == 2
    assert len(calls) == 1
