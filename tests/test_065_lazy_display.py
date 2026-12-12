"""0.6.5 F-19/F-20：CLI 惰性导出与显示层语言上下文隔离。"""

from __future__ import annotations

import importlib
import runpy
import sys
import threading
from io import StringIO

import pytest

from pytexlogs.core.models import LogEntry, LogLevel, ParsedLog
from pytexlogs.display.formatter import _t, set_summary_language
from pytexlogs.display.printer import format_summary_plain, print_summary


def _error_log() -> ParsedLog:
    return ParsedLog(
        entries=[LogEntry(level=LogLevel.ERROR, file="main.tex", line=3, text="Bad math")],
        source_path="main.log",
        importance="high",
    )


def _render(language: str) -> str:
    set_summary_language(language)
    return format_summary_plain(
        print_summary(
            [_error_log()],
            use_logger=False,
            stream=StringIO(),
            show_footer=False,
            show_hints=False,
            sink="plain",
        )
    )


def test_cli_package_main_is_lazy_version_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """``python -m pytexlogs.cli --version`` 不应加载 ``cli.main``。"""
    monkeypatch.delitem(sys.modules, "pytexlogs.cli.main", raising=False)
    monkeypatch.setattr(sys, "argv", ["pytexlogs", "--version"])

    with pytest.raises(SystemExit) as excinfo:
        runpy.run_module("pytexlogs.cli", run_name="__main__", alter_sys=True)

    assert excinfo.value.code == 0
    assert "pytexlogs.cli.main" not in sys.modules


def test_cli_package_main_stays_callable_after_submodule_import() -> None:
    """子模块被导入后，``from pytexlogs.cli import main`` 仍是函数。"""
    module = importlib.import_module("pytexlogs.cli.main")
    package = importlib.import_module("pytexlogs.cli")

    assert callable(package.main)
    assert package.main is module.main


def test_summary_language_is_thread_isolated() -> None:
    """两个线程各自渲染中文/英文摘要，不能互相串语言。"""
    barrier = threading.Barrier(2)
    results: dict[str, str] = {}
    failures: list[BaseException] = []

    def worker(language: str) -> None:
        try:
            barrier.wait(timeout=5)
            results[language] = _render(language)
        except BaseException as exc:  # noqa: BLE001 - 在线程里收集后再断言
            failures.append(exc)

    threads = [threading.Thread(target=worker, args=(lang,)) for lang in ("zh", "en")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not failures
    assert "错误汇总" in results["zh"]
    assert "Error Summary" in results["en"]
    assert "Error Summary" not in results["zh"]


def test_print_summary_language_argument_is_restored() -> None:
    """临时 language 参数只影响本次渲染，不污染当前上下文。"""
    set_summary_language("zh")
    rendered = _render("en")
    assert "Error Summary" in rendered

    set_summary_language("zh")
    print_summary([_error_log()], use_logger=False, stream=StringIO(), language="en")
    assert _t("错误汇总") == "错误汇总"
