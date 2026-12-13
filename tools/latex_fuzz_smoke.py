#!/usr/bin/env python3
"""确定性地生成 LaTeX 日志并做解析器不变量检查。

与单元测试不同，这里不预设某条日志“应该命中哪条规则”，而是检查所有输入都应
满足的契约：

- 解析不抛出异常；
- 同一输入重复解析结果一致（解析器状态不泄漏）；
- ``errors_count`` / ``warnings_count`` 与条目等级一致；
- 坏盒子统计与条目 rule_id 一致；
- 页面标记不会成为独立条目；
- BOM / CRLF / CR-only 被归一化，``raw_text`` 与归一化输入一致；
- 构建结局只会是有限集合中的一个值。

默认使用固定种子，CI 可以用小样本；本地排查可以加大 ``--cases``。
脚本失败时打印可复现的 seed、模式和完整日志。

示例::

    uv run python tools/latex_fuzz_smoke.py --cases 2000 --seed 20261214
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pytexlogs.parsers.latex import LatexLogParser  # noqa: E402

HEADERS = (
    "This is pdfTeX, Version 3.141592653-2.6-1.40.29 (TeX Live 2025) (preloaded format=pdflatex)",
    "This is XeTeX, Version 3.141592653-2.6-0.999998 (MiKTeX 26.5) (preloaded format=xelatex)",
    "This is LuaHBTeX, Version 1.25.7 (MiKTeX 26.5) (format=lualatex)",
)

OK_TERMINAL = (
    "Output written on main.pdf (2 pages, 12345 bytes).",
    "Transcript written on main.log.",
)
FATAL_TERMINAL = (
    "!  ==> Fatal error occurred, no output PDF file produced!",
    "Transcript written on main.log.",
)
NO_OUTPUT_TERMINAL = ("No pages of output.", "Transcript written on main.log.")

BODY_TOKENS = (
    r"(./main.tex",
    r"(./chapter.tex",
    r"(./sections/method.tex",
    r"(C:/Program Files/texmf/tex/latex/base/article.cls",
    r"(/usr/local/texlive/2025/texmf-dist/tex/latex/base/article.cls",
    "))",
    ") )",
    ")",
    r"LaTeX Warning: Reference `fig:a' on page 1 undefined on input line 5.",
    "LaTeX Warning: There were 3 undefined references.",
    "LaTeX Warning: Citation `key1' on page 2 undefined on input line 9.",
    r"LaTeX Font Warning: Font shape `T1/cmr/m/n' undefined on input line 12.",
    "Package foo Warning: something on input line 7.",
    "Package foo Warning: something",
    "(foo) continued text",
    "Class bar Warning: option clash on input line 4.",
    "! Undefined control sequence.",
    r"l.5 \foo",
    "Runaway argument?",
    "<argument> x",
    "See the LaTeX manual or LaTeX Companion for explanation.",
    "! Emergency stop.",
    "! LaTeX Error: Missing \\begin{document}.",
    "Overfull \\hbox (12.34pt too wide) in paragraph at lines 40--42",
    "Underfull \\vbox (badness 10000) has occurred while \\output is active [3]",
    "Overfull \\hbox (12.0pt too wide) has occurred while \\output is active (7)",
    "Missing character: There is no 中 (U+4E2D) in font cmr10!",
    "Missing character: There is no α in font cmr10!",
    "[1]",
    "[2{/usr/share/texmf/fonts/map/pdftex/updmap/pdftex.map}]",
    "[]",
    "No file main.bbl.",
    "## Warning (input) = malformed entry, ignored",
    "Some text with ) closing",
    "See https://example.com)",
    "luaotfload | db : loaded from C:/tex/a.luc.gz)",
)

PAGE_MARKER_RE = re.compile(r"^\[\d*(?:\{[^\]\n]*\})?\]$")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
ALLOWED_OUTCOMES = {"ok", "fatal", "no_output", "truncated", "unknown"}


class FuzzFailure(AssertionError):
    """一条日志违反了不变量。"""


def _normalize(text: str) -> str:
    text = text.removeprefix("\ufeff")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _build_log(rnd: random.Random) -> tuple[str, str]:
    header = rnd.choice(HEADERS)
    body = [rnd.choice(BODY_TOKENS) for _ in range(rnd.randint(3, 32))]
    terminal = rnd.choice(("ok", "fatal", "no_output", "truncated"))
    lines = [header, *body]
    if terminal == "ok":
        lines.extend(OK_TERMINAL)
    elif terminal == "fatal":
        lines.extend(FATAL_TERMINAL)
    elif terminal == "no_output":
        lines.extend(NO_OUTPUT_TERMINAL)
    text = "\n".join(lines) + "\n"

    mode = rnd.choices(
        ("plain", "crlf", "cr_only", "bom", "ansi", "drop", "duplicate"),
        weights=(55, 10, 8, 8, 8, 6, 5),
        k=1,
    )[0]
    if mode == "crlf":
        text = text.replace("\n", "\r\n")
    elif mode == "cr_only":
        text = text.replace("\n", "\r")
    elif mode == "bom":
        text = "\ufeff" + text
    elif mode == "ansi":
        text = ANSI_RE.sub("", text)
        split = text.splitlines()
        index = rnd.randrange(len(split))
        split[index] = f"\x1b[31m{split[index]}\x1b[0m"
        text = "\n".join(split) + "\n"
    elif mode == "drop" and len(lines) > 3:
        split = text.splitlines()
        del split[rnd.randrange(1, len(split))]
        text = "\n".join(split) + "\n"
    elif mode == "duplicate":
        split = text.splitlines()
        index = rnd.randrange(len(split))
        split.insert(index, split[index])
        text = "\n".join(split) + "\n"
    return text, mode


def _assert_invariants(text: str, mode: str) -> None:
    parser = LatexLogParser(root_file="main.tex")
    parsed = parser.parse(text)
    repeated = parser.parse(text)

    if parsed.entries != repeated.entries:
        raise FuzzFailure("同一 parser 连续两次解析的 entries 不一致")
    if parsed.stats != repeated.stats:
        raise FuzzFailure("同一 parser 连续两次解析的 stats 不一致")

    expected_raw = _normalize(text)
    if parsed.raw_text != expected_raw:
        raise FuzzFailure(f"raw_text 未按 BOM/CRLF 归一化: {parsed.raw_text!r} != {expected_raw!r}")

    stats = parsed.stats
    if stats["errors_count"] != len(parsed.errors):
        raise FuzzFailure("errors_count 与 ERROR 条目数不一致")
    if stats["warnings_count"] != len(parsed.warnings):
        raise FuzzFailure("warnings_count 与 WARNING 条目数不一致")
    if stats["build_outcome"] not in ALLOWED_OUTCOMES:
        raise FuzzFailure(f"未知 build_outcome: {stats['build_outcome']!r}")

    overfull = sum(entry.rule_id == "overfull_hbox" for entry in parsed.entries)
    underfull = sum(entry.rule_id == "underfull_vbox" for entry in parsed.entries)
    if overfull != stats["overfull_boxes"]:
        raise FuzzFailure(f"overfull_boxes 统计不一致: {overfull} != {stats['overfull_boxes']}")
    if underfull != stats["underfull_boxes"]:
        raise FuzzFailure(f"underfull_boxes 统计不一致: {underfull} != {stats['underfull_boxes']}")

    for entry in parsed.entries:
        if not entry.text.strip():
            raise FuzzFailure(f"出现空条目: {entry!r}")
        if "\n" in entry.file:
            raise FuzzFailure(f"entry.file 含换行: {entry.file!r}")
        if PAGE_MARKER_RE.match(entry.text.strip()):
            raise FuzzFailure(f"页面标记变成了独立条目: {entry.text!r}")


def _print_failure(seed: int, mode: str, text: str, exc: BaseException) -> None:
    print(f"\n[fail] seed={seed} mode={mode} exception={type(exc).__name__}: {exc}", file=sys.stderr)
    print("[log repr]", file=sys.stderr)
    print(repr(text), file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=1500, help="生成日志数量")
    parser.add_argument("--seed", type=int, default=20261214, help="随机种子")
    parser.add_argument("--max-failures", type=int, default=3, help="最多打印几条失败样本")
    args = parser.parse_args(argv)

    rnd = random.Random(args.seed)
    failures = 0
    for index in range(args.cases):
        text, mode = _build_log(rnd)
        try:
            _assert_invariants(text, mode)
        except Exception as exc:
            failures += 1
            if failures <= args.max_failures:
                _print_failure(args.seed + index, mode, text, exc)
            if failures >= args.max_failures:
                break

    if failures:
        print(f"\n{failures} 条日志违反不变量（上限 {args.max_failures} 条已打印）", file=sys.stderr)
        return 1
    print(f"OK: {args.cases} 条随机日志通过不变量检查（seed={args.seed}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
