"""engine 顶层导入契约：库级调用不应提前拉起 display 栈。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"
ROOT = Path(__file__).resolve().parents[1]


def _clean_env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["PYTHONPATH"] = str(ROOT / "src")
    return env


def test_engine_import_skips_display_stack() -> None:
    """导入 engine 只为解析，不应加载 display.printer 或绑定 print_summary。"""
    code = (
        "import sys\n"
        "import pytexlogs.core.engine as engine\n"
        "print(int('pytexlogs.display.printer' in sys.modules))\n"
        "print(int(hasattr(engine, 'print_summary')))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        check=True,
    )
    assert proc.stdout.split() == ["0", "0"]


def test_silent_pipeline_keeps_display_unloaded(tmp_path: Path) -> None:
    """``print_terminal=False`` 的库调用（PyTeXMK 路径）不需要 display。"""
    auxdir = tmp_path / "aux"
    auxdir.mkdir()
    shutil.copyfile(FIXTURE, auxdir / "main.log")

    code = (
        "import sys\n"
        "from pytexlogs import run_pipeline\n"
        f"report = run_pipeline(jobname='main', auxdir=r'{auxdir}', print_terminal=False)\n"
        "print(int(bool(report.tool_results)))\n"
        "print(int('pytexlogs.display.printer' in sys.modules))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        check=True,
    )
    assert proc.stdout.split() == ["1", "0"]


def test_pipeline_without_renderer_keeps_display_unloaded(tmp_path: Path) -> None:
    """未注入 ``summary_renderer`` 时，即使 ``print_terminal=True`` 也不拉起 display。"""
    auxdir = tmp_path / "aux"
    auxdir.mkdir()
    shutil.copyfile(FIXTURE, auxdir / "main.log")

    code = (
        "import sys\n"
        "from pytexlogs import run_pipeline\n"
        f"report = run_pipeline(jobname='main', auxdir=r'{auxdir}', print_terminal=True)\n"
        "print(int(bool(report.tool_results)))\n"
        "print(int('pytexlogs.display.printer' in sys.modules))\n"
        "print(int(report.pipeline.render_ms))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_clean_env(),
        check=True,
    )
    assert proc.stdout.split() == ["1", "0", "0"]
