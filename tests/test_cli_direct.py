"""直接调用 CLI 入口函数的冒烟测试（不经过子进程，便于统计覆盖率）。"""

import io
import json
import sys
from pathlib import Path

from pytexlogs.cli import main as _M

_S = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample.log"


def _R(a):
    """捕获 stdout/stderr 后调用 CLI，返回 (退出码, stdout, stderr)。"""
    o, e = io.StringIO(), io.StringIO()
    x, y = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = o, e
    try:
        r = _M(a)
    finally:
        sys.stdout, sys.stderr = x, y
    return r, o.getvalue(), e.getvalue()


def test_a():
    c, o, e = _R(["--version"])
    assert c == 0 and "pytexlogs" in o


def test_b():
    c, o, e = _R(["--help"])
    assert c == 0 and all(x in o for x in ["check", "summary", "export"]) and "demo" not in o


def test_top_level_help_only_advertises_global_options():
    c, o, _e = _R(["--help"])
    assert c == 0
    for hidden in ("[--format", "[--severity", "[--open", "[--width", "[--baseline"):
        assert hidden not in o


def test_export_rejects_editor_options():
    c, _o, e = _R(["export", str(_S), "--open"])
    assert c == 2
    assert "unrecognized arguments" in e


def test_c():
    c, o, e = _R(["check", str(_S)])
    assert c == 1


def test_d():
    c, o, e = _R(["summary", str(_S)])
    assert c == 0


def test_e():
    c, o, e = _R(["summary", "--lang", "en", str(_S)])
    assert c == 0 and len(o) > 0


def test_f():
    c, o, e = _R(["export", "--format", "json", str(_S)])
    assert c in (0, 2)


def test_g():
    c, o, e = _R(["export", "--format", "csv", str(_S)])
    assert c == 0 and "file,line,level" in o[:120]


def test_h():
    c, o, e = _R(["export", "--format", "sarif", str(_S)])
    assert c == 0
    d = json.loads(o)
    assert "$schema" in d
    assert d["runs"][0]["tool"]["driver"]["name"] == "pytexlogs"


def test_i():
    c, _o, _e = _R(["demo"])
    assert c == 2


def test_explain_rejects_irrelevant_output_options():
    c, _o, e = _R(["explain", "Missing character", "--format", "json"])
    assert c == 2
    assert "unrecognized arguments" in e


def test_j():
    c, o, e = _R(["check", str(_S), "--open", "--editor", "custom:code --goto %f:%l", "--dry-run"])
    assert "[dry-run open]" in e and "code --goto" in e


def test_cli_severity_info_shows_info_and_prompt_groups(tmp_path):
    """--severity 已经保留提示级，摘要也必须展示对应分组。"""
    log = tmp_path / "main.log"
    log.write_text(
        "LaTeX Info: a useful information line\nOverfull \\hbox (12.0pt too wide) in paragraph at lines 1--2\n",
        encoding="utf-8",
    )

    c, o, _ = _R(["check", str(log), "--severity", "info"])
    assert c == 0
    assert "提示汇总" in o
    assert "a useful information line" in o
    assert "排版提示汇总" not in o

    c, o, _ = _R(["check", str(log), "--severity", "all"])
    assert c == 0
    assert "提示汇总" in o
    assert "排版提示汇总" in o
    assert "Overfull" in o
