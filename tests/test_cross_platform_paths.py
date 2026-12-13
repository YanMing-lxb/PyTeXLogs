"""跨平台路径回归：Windows 构建产物在 POSIX 上解析（以及反向）时的归属与拼接。

背景：日志和 ``.fls`` 里的绝对路径属于“生成它的那台机器”。``Path.is_absolute()``
只认本机约定，``C:/Users/...`` 在 Linux 上会被判为相对路径并拼到 auxdir 前面，
得到 ``/aux/C:/Users/...`` 这种不存在的混合路径，错误归属和缺失检查都会失真。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pytexlogs import LatexLogParser
from pytexlogs.core.fls import parse_fls
from pytexlogs.core.models import LogLevel
from pytexlogs.core.paths import is_absolute_any
from pytexlogs.parsers.path_utils import resolve_relative_path_from


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("/usr/share/texmf/article.cls", True),
        ("/", True),
        ("C:/Users/test/article.cls", True),
        (r"C:\Users\test\article.cls", True),
        ("C:/", True),
        ("C:relative/without/drive", False),
        ("./main.tex", False),
        ("main.tex", False),
        ("", False),
    ],
)
def test_is_absolute_any(raw: str, expected: bool) -> None:
    assert is_absolute_any(raw) is expected


def test_windows_absolute_stack_path_is_not_joined_with_auxdir(tmp_path: Path) -> None:
    """在 POSIX 上解析 Windows 日志：``C:/...`` 不能被拼到 auxdir 前面。"""
    log = tmp_path / "main.log"
    log.write_text(
        "(./main.tex\n"
        "(C:/Applications/Suite/tex/latex/base/article.cls\n"
        "LaTeX Font Info:    Checking defaults for OML/cmm/m/it on input line 3.\n"
        "))\n"
        "LaTeX Warning: Reference `fig:a' on page 1 undefined on input line 5.\n",
        encoding="utf-8",
    )

    parsed = LatexLogParser(root_file=str(tmp_path / "main.tex")).parse_file(log)
    info = next(e for e in parsed.entries if e.level is LogLevel.INFO)
    warning = next(e for e in parsed.entries if e.level is LogLevel.WARNING)

    assert info.file.replace("\\", "/") == "C:/Applications/Suite/tex/latex/base/article.cls"
    assert tmp_path.name not in info.file
    assert warning.file.replace("\\", "/").endswith("main.tex")


def test_posix_absolute_stack_path_is_kept_on_any_host(tmp_path: Path) -> None:
    """反向：``/usr/share/...`` 在 Windows 上也不能被拼上盘符与 auxdir。"""
    log = tmp_path / "main.log"
    log.write_text(
        "(./main.tex\n"
        "(/usr/share/texmf/tex/latex/base/article.cls\n"
        "LaTeX Font Info:    Checking defaults for OML/cmm/m/it on input line 3.\n",
        encoding="utf-8",
    )

    parsed = LatexLogParser(root_file=str(tmp_path / "main.tex")).parse_file(log)
    info = next(e for e in parsed.entries if e.level is LogLevel.INFO)

    assert info.file == "/usr/share/texmf/tex/latex/base/article.cls"


def test_relative_stack_path_still_resolves_against_auxdir(tmp_path: Path) -> None:
    """相对栈项不受影响，仍然锚定到 auxdir。"""
    log = tmp_path / "main.log"
    log.write_text(
        "(./chapters/intro.tex\nLaTeX Warning: Reference `x' on page 1 undefined on input line 7.\n",
        encoding="utf-8",
    )

    parsed = LatexLogParser(root_file=str(tmp_path / "main.tex")).parse_file(log)
    warning = next(e for e in parsed.entries if e.level is LogLevel.WARNING)

    assert Path(warning.file) == tmp_path / "chapters" / "intro.tex"


def test_resolve_relative_path_keeps_foreign_absolute() -> None:
    assert resolve_relative_path_from(r"C:\refs\library.bib", "main.tex") == r"C:\refs\library.bib"
    assert resolve_relative_path_from("/usr/share/refs.bib", "main.tex") == "/usr/share/refs.bib"


def test_fls_foreign_absolute_inputs_are_not_prefixed(tmp_path: Path) -> None:
    fls = tmp_path / "main.fls"
    fls.write_text(
        "PWD C:/Users/test/project\nINPUT C:/texmf/tex/latex/base/article.cls\nOUTPUT C:/Users/test/project/main.pdf\n",
        encoding="utf-8",
    )

    parsed = parse_fls(fls)
    assert parsed["inputs"][0].replace("\\", "/") == "C:/texmf/tex/latex/base/article.cls"
    assert parsed["outputs"][0].replace("\\", "/") == "C:/Users/test/project/main.pdf"
    assert tmp_path.name not in parsed["inputs"][0]


def test_fls_relative_inputs_still_follow_pwd(tmp_path: Path) -> None:
    fls = tmp_path / "main.fls"
    fls.write_text("PWD sub\nINPUT chapter.tex\n", encoding="utf-8")

    parsed = parse_fls(fls)
    assert Path(parsed["inputs"][0]) == tmp_path / "sub" / "chapter.tex"


def test_cache_dir_macos_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS 缓存目录必须落在 ``~/Library/Caches``，不能回落到 XDG/Linux 分支。"""
    from pytexlogs.core import cache

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("PYTEXLOGS_CACHE_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert cache.cache_dir() == tmp_path / "Library" / "Caches" / "pytexlogs" / "parse"


def test_cache_dir_linux_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pytexlogs.core import cache

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("PYTEXLOGS_CACHE_DIR", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert cache.cache_dir() == tmp_path / "xdg" / "pytexlogs" / "parse"
