"""公共 API 惰性导出（PEP 562）的契约测试.

`import pytexlogs` 必须保持廉价：只加载包本身与 ``version``，其余名字按需导入。
这里用子进程验证，避免被同一测试进程里其它用例的 import 污染。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def _run(code: str) -> dict[str, object]:
    """在子进程里执行探测代码，返回其 JSON 输出。"""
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


def test_import_only_loads_package_and_version() -> None:
    """`import pytexlogs` 不应拉起 engine / parsers / hints / exporters。"""
    result = _run(
        "import json, sys\n"
        "import pytexlogs\n"
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('pytexlogs'))))"
    )
    assert result == ["pytexlogs", "pytexlogs.base", "pytexlogs.base.version"], result


def test_all_names_resolve_and_stay_identical() -> None:
    """`__all__` 里每个名字都能解析，且与源模块属性是同一个对象。"""
    result = _run(
        "import importlib, json\n"
        "import pytexlogs\n"
        "missing, mismatch = [], []\n"
        "for name in pytexlogs.__all__:\n"
        "    if not hasattr(pytexlogs, name):\n"
        "        missing.append(name)\n"
        "for name, module_name in pytexlogs._LAZY.items():\n"
        "    module = importlib.import_module('pytexlogs.' + module_name)\n"
        "    if getattr(pytexlogs, name) is not getattr(module, name):\n"
        "        mismatch.append(name)\n"
        "dup = sorted(set(pytexlogs.__all__) - set(pytexlogs._LAZY) - {'__version__'})\n"
        "print(json.dumps({'missing': missing, 'mismatch': mismatch, 'unmapped': dup}))"
    )
    assert result == {"missing": [], "mismatch": [], "unmapped": []}, result


def test_dir_exposes_full_public_api() -> None:
    import pytexlogs

    assert set(pytexlogs.__all__) <= set(dir(pytexlogs))


def test_star_import_still_works() -> None:
    namespace: dict[str, object] = {}
    exec("from pytexlogs import *", namespace)  # noqa: S102 - 专门验证 star-import 契约
    for name in ("LatexLogParser", "LogLevel", "run_pipeline", "to_json"):
        assert name in namespace, name


def test_unknown_attribute_raises_attribute_error() -> None:
    import pytexlogs

    try:
        pytexlogs.definitely_not_a_public_name  # noqa: B018 - 故意访问未知名
    except AttributeError as exc:
        message = str(exc)
        assert "pytexlogs" in message
        assert "definitely_not_a_public_name" in message
    else:  # pragma: no cover - 走到这里说明契约被破坏
        raise AssertionError("未登记的名字必须抛 AttributeError")
