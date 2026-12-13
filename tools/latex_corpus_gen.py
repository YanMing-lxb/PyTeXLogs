#!/usr/bin/env python3
"""生成 LaTeX 合成语料矩阵，并可用当前解析器做自检。

真实日志只能证明“曾经出现过的一种格式”，不能系统覆盖引擎/发行版/错误类型组合。
这个脚本把缺口整理成可审查的声明式用例：每个 .log 都附带 engine、distro、
platform、features 与最低期望，由 ``manifest.json`` 驱动后续 pytest。

示例::

    # 生成到临时目录并自检，不污染仓库
    uv run python tools/latex_corpus_gen.py --outdir .tmp-latex-corpus --check

    # 正式生成到测试夹具目录
    uv run python tools/latex_corpus_gen.py

注意：这些是**合成**日志，manifest 里会标记 ``synthetic``；它们不能替代真实
TeX Live / MiKTeX / MacTeX 日志，只用于稳定覆盖语义分支。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pytexlogs.parsers.latex import LatexLogParser  # noqa: E402


@dataclass(frozen=True)
class CorpusCase:
    case_id: str
    filename: str
    engine: str
    distro: str
    platform: str
    features: tuple[str, ...]
    text: str
    outcome: str
    must_have_rules: tuple[str, ...] = ()
    min_errors: int = 0
    min_warnings: int = 0
    encoding: str = "utf-8"
    newline: str = "\n"


def _case(
    case_id: str,
    filename: str,
    engine: str,
    distro: str,
    platform: str,
    features: tuple[str, ...],
    text: str,
    outcome: str,
    must_have_rules: tuple[str, ...] = (),
    min_errors: int = 0,
    min_warnings: int = 0,
    encoding: str = "utf-8",
    newline: str = "\n",
) -> CorpusCase:
    return CorpusCase(
        case_id=case_id,
        filename=filename,
        engine=engine,
        distro=distro,
        platform=platform,
        features=features,
        text=text.lstrip("\n"),
        outcome=outcome,
        must_have_rules=must_have_rules,
        min_errors=min_errors,
        min_warnings=min_warnings,
        encoding=encoding,
        newline=newline,
    )


CASES: tuple[CorpusCase, ...] = (
    _case(
        "texlive-pdflatex-nested-error",
        "texlive_pdflatex_nested_error.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("stack.nested", "stack.close", "error.bang", "box.overfull", "page.marker"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025) (preloaded format=pdflatex)
entering extended mode
(./main.tex
(/usr/local/texlive/2025/texmf-dist/tex/latex/base/article.cls
Document Class: article 2024/06/29 v1.4n Standard LaTeX document class
(/usr/local/texlive/2025/texmf-dist/tex/latex/base/size10.clo))
(./sections/intro.tex
! Undefined control sequence.
l.7 \\badmacro
               x
)
)
LaTeX Warning: Reference `fig:missing' on page 1 undefined on input line 8.
Overfull \\hbox (12.34pt too wide) in paragraph at lines 9--10
[1{/usr/local/texlive/2025/texmf-dist/fonts/map/pdftex/updmap/pdftex.map}]
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
        ("undefined_reference", "overfull_hbox"),
        min_errors=1,
        min_warnings=1,
    ),
    _case(
        "texlive-xelatex-missing-glyph",
        "texlive_xelatex_missing_glyph.log",
        "xelatex",
        "TeX Live 2025",
        "posix",
        ("glyph.missing", "glyph.codepoint", "engine.xetex"),
        """\
This is XeTeX, Version 3.141592653-2.6-0.999998 (TeX Live 2025) (preloaded format=xelatex)
entering extended mode
(./main.tex
Missing character: There is no 中 (U+4E2D) in font [lmroman10-regular]:mapping=tex-text;!
Missing character: There is no 文 (U+6587) in font [lmroman10-regular]:mapping=tex-text;!
Missing character: There is no 测 (U+6D4C) in font [lmroman10-regular]:mapping=tex-text;!
[1]
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
        ("missing_glyph",),
        min_warnings=1,
    ),
    _case(
        "texlive-lualatex-fontspec-error",
        "texlive_lualatex_fontspec_error.log",
        "lualatex",
        "TeX Live 2025",
        "posix",
        ("engine.luatex", "warn.font", "error.bang", "outcome.lifecycle"),
        """\
This is LuaHBTeX, Version 1.25.7 (TeX Live 2025) (format=lualatex)
(./main.tex
! Package fontspec Error: The font "NoSuchFontXYZ" cannot be found.
See the fontspec documentation for explanation.
l.5 \\setmainfont{NoSuchFontXYZ}
!  ==> Fatal error occurred, no output PDF file produced!
Transcript written on main.log.
""",
        "fatal",
        (),
        min_errors=2,
    ),
    _case(
        "miktex-pdflatex-truncated",
        "miktex_pdflatex_truncated.log",
        "pdflatex",
        "MiKTeX 26.5",
        "windows",
        ("outcome.lifecycle", "platform.windows_path"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (MiKTeX 26.5)
entering extended mode
(./main.tex
[1
""",
        "truncated",
    ),
    _case(
        "miktex-pdflatex-no-output",
        "miktex_pdflatex_no_output.log",
        "pdflatex",
        "MiKTeX 26.5",
        "windows",
        ("outcome.lifecycle", "platform.windows_path"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (MiKTeX 26.5)
entering extended mode
(./main.tex
No pages of output.
Transcript written on main.log.
""",
        "no_output",
    ),
    _case(
        "texlive-pdflatex-error-context",
        "texlive_pdflatex_error_context.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("error.context", "error.bang", "outcome.lifecycle"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
! Undefined control sequence.
Runaway argument?
{abc
See the LaTeX manual or LaTeX Companion for explanation.
Type  H <return>  for immediate help.
l.5 \\foo
!  ==> Fatal error occurred, no output PDF file produced!
Transcript written on main.log.
""",
        "fatal",
        (),
        min_errors=2,
    ),
    _case(
        "texlive-pdflatex-wrapped-path",
        "texlive_pdflatex_wrapped_path.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("stack.wrapped", "stack.nested"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
(/usr/local/texlive/2025/texmf-dist/tex/latex/koma-script/koma-script/scr
artcl.cls)
)
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
    ),
    _case(
        "texlive-pdflatex-page-markers",
        "texlive_pdflatex_page_markers.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("page.marker",),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
LaTeX Font Info:    Checking defaults for OML/cmm/m/it on input line 3.
[1{/usr/local/texlive/2025/texmf-dist/fonts/map/pdftex/updmap/pdftex.map}]
[2]
[]
Output written on main.pdf (2 pages, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
    ),
    _case(
        "texlive-pdflatex-warning-variants",
        "texlive_pdflatex_warning_variants.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("warn.generic", "warn.font", "warn.hyphenation", "warn.index", "warn.undefined"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
LaTeX Font Warning: Font shape `T1/cmr/m/n' undefined on input line 3.
Class article Warning: Unknown option on input line 4.
Package geometry Warning: Overwriting driver on input line 5.
Underfull \\hbox (badness 10000) has occurred while \\hyphenation is active
## Warning (input) = malformed entry, ignored
LaTeX Warning: There were 2 undefined references.
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
        min_warnings=5,
    ),
    _case(
        "texlive-pdflatex-file-line-error",
        "texlive_pdflatex_file_line_error.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("error.file_line", "error.bang"),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
main.tex:12: Undefined control sequence \\foo
l.12 \\foo
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
        (),
        min_errors=1,
    ),
    _case(
        "texlive-pdflatex-bom-crlf",
        "texlive_pdflatex_bom_crlf.log",
        "pdflatex",
        "TeX Live 2025",
        "posix",
        ("encoding.crlf_bom",),
        """\
This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025)
(./main.tex
LaTeX Warning: Reference `sec:intro' on page 1 undefined on input line 3.
Output written on main.pdf (1 page, 1234 bytes).
Transcript written on main.log.
""",
        "ok",
        ("undefined_reference",),
        min_warnings=1,
        encoding="utf-8-sig",
        newline="\r\n",
    ),
)


def _encode(case: CorpusCase) -> bytes:
    data = case.text.encode(case.encoding)
    if case.newline != "\n":
        data = data.replace(b"\n", case.newline.encode("utf-8"))
    return data


def _manifest(cases: tuple[CorpusCase, ...]) -> dict[str, object]:
    return {
        "schema": 1,
        "kind": "synthetic-latex-corpus",
        "note": "合成日志只覆盖语义矩阵，不替代真实 TeX Live/MiKTeX/MacTeX 日志。",
        "cases": [
            {
                "id": case.case_id,
                "file": case.filename,
                "engine": case.engine,
                "distro": case.distro,
                "platform": case.platform,
                "features": list(case.features),
                "encoding": case.encoding,
                "newline": "crlf" if case.newline == "\r\n" else "lf",
                "expect": {
                    "outcome": case.outcome,
                    "must_have_rules": list(case.must_have_rules),
                    "min_errors": case.min_errors,
                    "min_warnings": case.min_warnings,
                },
            }
            for case in cases
        ],
    }


def generate(outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        (outdir / case.filename).write_bytes(_encode(case))
    (outdir / "manifest.json").write_text(
        json.dumps(_manifest(CASES), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def check(outdir: Path) -> int:
    manifest_path = outdir / "manifest.json"
    if not manifest_path.is_file():
        print(f"缺少 manifest：{manifest_path}", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    for item in manifest["cases"]:
        path = outdir / item["file"]
        if not path.is_file():
            failures.append(f"{item['id']}: 文件不存在 {path.name}")
            continue
        parsed = LatexLogParser(root_file="main.tex").parse_file(path)
        stats = parsed.stats
        expected = item["expect"]
        if stats["build_outcome"] != expected["outcome"]:
            failures.append(f"{item['id']}: outcome={stats['build_outcome']}，期望 {expected['outcome']}")
        rules = {entry.rule_id for entry in parsed.entries if entry.rule_id}
        for rule in expected["must_have_rules"]:
            if rule not in rules:
                failures.append(f"{item['id']}: 缺少 rule {rule}，实际 {sorted(rules)}")
        if len(parsed.errors) < expected["min_errors"]:
            failures.append(f"{item['id']}: errors={len(parsed.errors)}，至少 {expected['min_errors']}")
        if len(parsed.warnings) < expected["min_warnings"]:
            failures.append(f"{item['id']}: warnings={len(parsed.warnings)}，至少 {expected['min_warnings']}")
        if parsed.raw_text.startswith("\ufeff") or "\r" in parsed.raw_text:
            failures.append(f"{item['id']}: raw_text 未归一化 BOM/CRLF")
    if failures:
        for failure in failures:
            print(f"[fail] {failure}", file=sys.stderr)
        return 1
    print(f"OK: {len(manifest['cases'])} 个合成语料通过自检（{outdir}）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--outdir",
        type=Path,
        default=PROJECT_ROOT / "tests" / "fixtures" / "latex_corpus" / "synthetic",
        help="输出目录",
    )
    parser.add_argument("--check", action="store_true", help="生成后用当前解析器自检")
    args = parser.parse_args(argv)
    generate(args.outdir)
    print(f"已生成 {len(CASES)} 个语料 -> {args.outdir}")
    return check(args.outdir) if args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
