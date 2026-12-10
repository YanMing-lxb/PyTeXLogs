"""`pytexlogs.exporters` 惰性导出的契约测试.

CLI 每次只用一种输出格式，不应当为 json 导出把 csv / sarif 一起导入。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def _run(code: str) -> object:
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8")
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
    return json.loads(proc.stdout)


def test_import_exporters_does_not_load_concrete_exporters() -> None:
    modules = _run(
        "import json, sys\n"
        "import pytexlogs.exporters\n"
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('pytexlogs.exporters'))))"
    )
    assert modules == ["pytexlogs.exporters"], modules


def test_lazy_attribute_loads_only_needed_module() -> None:
    modules = _run(
        "import json, sys\n"
        "from pytexlogs.exporters import to_csv\n"
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('pytexlogs.exporters'))))"
    )
    assert "pytexlogs.exporters.csv_exporter" in modules
    assert "pytexlogs.exporters.sarif_exporter" not in modules


def test_exports_dir_and_all() -> None:
    import pytexlogs.exporters as exporters

    assert set(exporters.__all__) <= set(dir(exporters))
    for name in exporters.__all__:
        assert callable(getattr(exporters, name)), name
