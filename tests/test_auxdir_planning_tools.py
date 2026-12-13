"""目录默认步骤规划与 easy 层后缀分发回归。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs import (
    parse_auxdir,
    parse_log_file,
    parse_log_text,
    plan_default_steps,
    sniff_bib_tool,
    sniff_index_tool,
    sniff_tex_engine,
)


def _write(path: Path, text: str = "") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_plan_default_steps_for_missing_auxdir(tmp_path: Path) -> None:
    """目录不存在时只规划默认引擎，不能抛异常。"""
    assert plan_default_steps("main", tmp_path / "missing") == ["pdflatex"]


def test_plan_default_steps_detects_legacy_latex_engine(tmp_path: Path) -> None:
    """老式 DVI latex 的 “This is TeX” 头不能被误标成 pdflatex。"""
    _write(tmp_path / "main.log", "This is TeX, Version 3.141592653\n")

    assert plan_default_steps("main", tmp_path) == ["latex"]


@pytest.mark.parametrize("suffix", [".glg", ".alg", ".slg"])
def test_plan_default_steps_includes_glossaries(tmp_path: Path, suffix: str) -> None:
    """术语表产物统一交给 makeglossaries step。"""
    _write(tmp_path / f"main{suffix}")

    assert plan_default_steps("main", tmp_path) == ["pdflatex", "makeglossaries"]


def test_plan_default_steps_includes_nomencl_pythontex_asymptote_minted(tmp_path: Path) -> None:
    """非主 jobname 的代码/图形产物也要进入默认规划。"""
    _write(tmp_path / "main.nlg")
    _write(tmp_path / "main.pytxcode")
    _write(tmp_path / "plot.asy")
    _write(tmp_path / "code.pygmented")

    steps = plan_default_steps("main", tmp_path)

    assert steps == ["pdflatex", "nomencl", "pythontex", "asymptote", "minted"]


def test_plan_default_steps_pythontex_files_dir(tmp_path: Path) -> None:
    """pythontex-files-* 目录存在即视为 pythontex 产物。"""
    (tmp_path / "pythontex-files-main").mkdir()

    assert "pythontex" in plan_default_steps("main", tmp_path)


def test_sniff_bib_tool_bcf_fallback_and_missing_file(tmp_path: Path) -> None:
    """头部无特征时用同名 .bcf 判定；文件读不到时按 BibTeX 保守回退。"""
    _write(tmp_path / "main.blg", "no distinctive header\n")
    _write(tmp_path / "main.bcf", "<bcf/>")
    assert sniff_bib_tool(tmp_path / "main.blg") == "biber"

    assert sniff_bib_tool(tmp_path / "missing.blg") == "bibtex"


def test_sniff_bib_tool_header_has_priority(tmp_path: Path) -> None:
    """BibTeX 头部必须压过残留 .bcf，避免旧文件把模式带偏。"""
    _write(tmp_path / "main.blg", "This is BibTeX, Version 0.99d\n")
    _write(tmp_path / "main.bcf", "<bcf/>")
    assert sniff_bib_tool(tmp_path / "main.blg") == "bibtex"

    _write(tmp_path / "biber.blg", "INFO - This is Biber 2.20\n")
    assert sniff_bib_tool(tmp_path / "biber.blg") == "biber"


def test_sniff_index_tool_xdy_fallback_only_without_idx(tmp_path: Path) -> None:
    """同目录残留 .xdy 只有在本次 .idx 不存在时才回退 xindy。"""
    _write(tmp_path / "main.ilg", "no distinctive header\n")
    _write(tmp_path / "main.xdy")
    assert sniff_index_tool(tmp_path / "main.ilg") == "xindy"

    _write(tmp_path / "main.idx")
    assert sniff_index_tool(tmp_path / "main.ilg") == "makeindex"


def test_sniff_index_tool_headers(tmp_path: Path) -> None:
    """xindy/mendex/upmendex 头部判定。"""
    _write(tmp_path / "x.ilg", "xindy version 2.5.1\n")
    _write(tmp_path / "m.ilg", "mendex version 1.0\n")
    _write(tmp_path / "u.ilg", "upmendex 0.5\n")

    assert sniff_index_tool(tmp_path / "x.ilg") == "xindy"
    assert sniff_index_tool(tmp_path / "m.ilg") == "makeindex"
    assert sniff_index_tool(tmp_path / "u.ilg") == "makeindex"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("This is XeTeX, Version 3.141592653", "xelatex"),
        ("This is LuaHBTeX, Version 1.17.0", "lualatex"),
        ("This is pdfTeX, Version 3.141592653", "pdflatex"),
        ("This is TeX, Version 3.141592653", "latex"),
        ("no engine marker", None),
    ],
)
def test_sniff_tex_engine_variants(tmp_path: Path, header: str, expected: str | None) -> None:
    """主流 TeX 引擎头部映射，认不出时返回 None。"""
    log = _write(tmp_path / "main.log", header + "\n")

    assert sniff_tex_engine(log) == expected


def test_parse_log_file_dispatches_by_suffix(tmp_path: Path) -> None:
    """.glg/.ilg/.bcf/.blg/.txt 的后缀与头部联合分发。"""
    _write(tmp_path / "main.glg")
    _write(tmp_path / "xindy.ilg", "xindy version 2.5.1\n")
    _write(tmp_path / "makeindex.ilg", "makeindex version 4.0\n")
    _write(tmp_path / "main.bcf", "<bcf><citekey>alpha</citekey></bcf>")
    _write(tmp_path / "bibtex.blg", "This is BibTeX, Version 0.99d\n")
    _write(tmp_path / "biber.blg", "INFO - This is Biber 2.20\n")
    _write(tmp_path / "unknown.txt", "plain text is treated as latex\n")

    assert parse_log_file(tmp_path / "main.glg").tool_name == "glossaries"
    assert parse_log_file(tmp_path / "xindy.ilg").tool_name == "xindy"
    assert parse_log_file(tmp_path / "makeindex.ilg").tool_name == "makeindex"
    assert parse_log_file(tmp_path / "main.bcf").tool_name == "biber"
    assert parse_log_file(tmp_path / "bibtex.blg").tool_name == "bibtex"
    assert parse_log_file(tmp_path / "biber.blg").tool_name == "biber"
    assert parse_log_file(tmp_path / "unknown.txt").tool_name == "latex"


def test_parse_log_text_rejects_unknown_engine() -> None:
    """未知 engine 必须直接报错并列出可用 step，不能静默回退。"""
    with pytest.raises(ValueError, match="未知引擎"):
        parse_log_text("text", engine="not-a-real-engine")


def test_parse_auxdir_runs_planned_glossary_step(tmp_path: Path) -> None:
    """目录模式要把 .glg 规划成 makeglossaries 并真正执行。"""
    _write(tmp_path / "main.glg")

    results = parse_auxdir("main", tmp_path)

    assert [result.tool_name for result in results] == ["makeglossaries"]
    assert results[0].category == "glossary"
