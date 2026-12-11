"""`pytexlogs._entry` 启动器的契约测试.

启动器承担两件事：`--version` 不导入 CLI 实现；真正命令行调用时开启 PEP 810
惰性导入，且提供环境变量逃生开关。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pytexlogs import _entry

SRC = Path(__file__).resolve().parents[1] / "src"


def _run(code: str) -> str:
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8")
    env.pop("PYTEXLOGS_NO_LAZY_IMPORTS", None)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=SRC.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_version_skips_cli_implementation() -> None:
    out = _run(
        "import json, sys\n"
        "from pytexlogs import _entry\n"
        "rc = _entry.main(['--version'])\n"
        "print(json.dumps({'rc': rc, 'cli_loaded': 'pytexlogs.cli.main' in sys.modules}))"
    )
    assert out.startswith("pytexlogs ")
    payload = json.loads(out.strip().splitlines()[-1])
    assert payload == {"rc": 0, "cli_loaded": False}


def test_version_output_is_identical_to_cli_main() -> None:
    fast = io.StringIO()
    slow = io.StringIO()
    with contextlib.redirect_stdout(fast):
        assert _entry.main(["--version"]) == 0
    from pytexlogs.cli.main import main as cli_main

    with contextlib.redirect_stdout(slow):
        assert cli_main(["--version"]) == 0
    assert fast.getvalue() == slow.getvalue() == f"pytexlogs {_entry.__version__}\n"


@pytest.fixture()
def lazy_recorder(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(sys, "set_lazy_imports", lambda level: calls.append(level), raising=False)
    monkeypatch.setattr(sys, "argv", ["pytexlogs", "--help"])
    monkeypatch.delenv("PYTEXLOGS_NO_LAZY_IMPORTS", raising=False)
    return calls


def test_console_invocation_enables_lazy_imports(lazy_recorder: list[str]) -> None:
    with contextlib.redirect_stdout(io.StringIO()):
        assert _entry.main(None) == 0
    assert lazy_recorder == ["all"]


def test_env_escape_hatch_disables_lazy_imports(lazy_recorder: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEXLOGS_NO_LAZY_IMPORTS", "1")
    with contextlib.redirect_stdout(io.StringIO()):
        assert _entry.main(None) == 0
    assert lazy_recorder == []


def test_programmatic_call_does_not_touch_global_import_mode(lazy_recorder: list[str]) -> None:
    with contextlib.redirect_stdout(io.StringIO()):
        assert _entry.main(["--help"]) == 0
    assert lazy_recorder == []


def test_python_dash_m_entry_matches_console_output() -> None:
    """``python -m pytexlogs`` 与 ``pytexlogs`` 的 ``--version`` 输出逐字节一致。"""
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8")
    env.pop("PYTEXLOGS_NO_LAZY_IMPORTS", None)
    proc = subprocess.run(
        [sys.executable, "-m", "pytexlogs", "--version"],
        cwd=SRC.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == f"pytexlogs {_entry.__version__}\n"
