#!/usr/bin/env python3
"""盘点 LaTeX 测试与夹具，并输出覆盖率缺口报告。

这不是一个 pytest 插件，而是给维护者看的“体检脚本”：
- 统计 tests/ 下真正引用 LaTeX 解析器的 test 函数；
- 扫描真实/合成 .log 夹具，识别引擎、发行版、路径平台；
- 用启发式特征表统计“测试命中 / 夹具命中 / 完全缺失”；
- 可选运行 pytest + coverage，列出 latex.py 未覆盖行和 partial branch。

示例::

    uv run python tools/latex_test_audit.py \
        --json-out latex-audit.json \
        --markdown-out latex-audit.md

    uv run python tools/latex_test_audit.py --no-coverage
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LATEX_SOURCE = Path("src/pytexlogs/parsers/latex.py")


@dataclass(frozen=True)
class Feature:
    """一个需要被测试或夹具证明的 LaTeX 行为维度。"""

    key: str
    label: str
    pattern: str


FEATURES: tuple[Feature, ...] = (
    Feature("engine.pdftex", "pdfTeX / pdfLaTeX", r"pdftex|pdflatex"),
    Feature("engine.xetex", "XeTeX / XeLaTeX", r"xetex|xelatex"),
    Feature("engine.luatex", "LuaTeX / LuaLaTeX", r"luatex|lualatex|luahbtex"),
    Feature("distro.texlive", "TeX Live", r"tex\s*live|texlive"),
    Feature("distro.miktex", "MiKTeX", r"miktex"),
    Feature("platform.windows_path", "Windows 路径", r"[a-z]:[\\/]|windows"),
    Feature("platform.posix_path", "POSIX 路径", r"/usr/|/home/|/opt/|/usr/local/texlive"),
    Feature("stack.nested", "文件栈嵌套/弹栈", r"file_stack|nested|\(\./a\.tex|弹栈"),
    Feature("stack.wrapped", "长路径折行", r"wrapped|max_print_line|折行|wraps?_stack"),
    Feature("page.marker", "页面标记", r"\[1\]|\[2|page.?marker|pdftex\.map|页面标记"),
    Feature("error.bang", "! 错误帧", r"!\s+undefined|!\s+latex error|!\s+emergency|fatal error"),
    Feature("error.file_line", "file:line 错误", r"\.tex:\d+:|file:line|file:line-error"),
    Feature("error.context", "错误上下文", r"runaway argument|<argument>|see the|error_pos_text"),
    Feature("warn.generic", "通用/宏包警告", r"latex warning|package .* warning|class .* warning|module .* warning"),
    Feature("warn.font", "字体警告", r"font warning|font shape|fontspec|fontinfo"),
    Feature("warn.undefined", "未定义引用/引文", r"undefined (reference|citation)|undefined_refs|undefined_cites"),
    Feature("warn.hyphenation", "断词/排版警告", r"hyphenation|underfull"),
    Feature("warn.index", "MakeIndex 警告", r"makeindex|## warning"),
    Feature("box.overfull", "Overfull box", r"overfull"),
    Feature("box.underfull", "Underfull box", r"underfull"),
    Feature("box.output_active", "output-active 页号", r"output is active"),
    Feature("box.metrics", "坏盒子 metrics", r"magnitude_pt|badness|box_metrics"),
    Feature("glyph.missing", "缺字形", r"missing character|missing_glyph"),
    Feature("glyph.codepoint", "带码位缺字形", r"u\+[0-9a-f]{4}|codepoint"),
    Feature("lifecycle.reuse", "解析器复用/幂等", r"reuse|幂等|两次|parse\(.*\).*parse\("),
    Feature("encoding.crlf_bom", "CRLF/BOM/编码", r"crlf|utf-8-sig|\bbom\b|gb18030|latin-1"),
    Feature("encoding.cr_only", "CR-only 行尾", r"cr[_-]only|cr only|\bcr\b"),
    Feature("outcome.lifecycle", "构建结局", r"build_outcome|no_output|truncated|transcript written"),
    Feature("pipeline.integration", "pipeline/CLI 集成", r"run_pipeline|pipeline|cli|exit"),
)


TEST_EXTENSIONS = (".py",)
FIXTURE_EXTENSIONS = (".log", ".blg", ".ilg", ".nlg", ".aux", ".fls")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _line_span(text: str, node: ast.AST) -> str:
    lines = text.splitlines()
    start = max(getattr(node, "lineno", 1) - 1, 0)
    end = max(getattr(node, "end_lineno", start + 1), start + 1)
    return "\n".join(lines[start:end])


def _collect_test_functions(root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted((root / "tests").glob("*.py")):
        text = _read_text(path)
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:  # pragma: no cover - 维护者脚本，坏测试文件直接报错更清楚
            rows.append({"file": path.name, "name": "<syntax-error>", "error": str(exc), "latex_related": False})
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("test_"):
                continue
            source = _line_span(text, node)
            haystack = f"{path.name}\n{node.name}\n{source}".lower()
            latex_related = any(
                marker in source for marker in ("LatexLogParser", "parse_log_text", "parse_log_file", "parse_log(")
            ) or ("latex" in haystack and ".log" in haystack)
            rows.append(
                {
                    "file": path.name,
                    "name": node.name,
                    "latex_related": latex_related,
                    "features": [feature.key for feature in FEATURES if re.search(feature.pattern, haystack, re.I)],
                }
            )
    return rows


def _classify_engine(header: str) -> str:
    lowered = header.lower()
    if "luahbtex" in lowered or "luatex" in lowered:
        return "luatex"
    if "xetex" in lowered or "xelatex" in lowered:
        return "xetex"
    if "pdftex" in lowered or "pdflatex" in lowered:
        return "pdftex"
    if "tex" in lowered:
        return "tex-other"
    return "unknown"


def _classify_distro(header: str) -> str:
    lowered = header.lower()
    if "miktex" in lowered:
        return "MiKTeX"
    if "tex live" in lowered or "texlive" in lowered:
        return "TeX Live"
    if "mactex" in lowered:
        return "MacTeX"
    return "unknown"


def _classify_platform(text: str) -> str:
    windows = bool(re.search(r"[A-Za-z]:[\\/]", text))
    posix = bool(re.search(r"(?<!:)/usr/|/home/|/opt/|/usr/local/texlive", text))
    if windows and posix:
        return "mixed"
    if windows:
        return "windows"
    if posix:
        return "posix"
    return "unknown"


def _collect_fixtures(root: Path) -> list[dict[str, Any]]:
    fixtures_root = root / "tests" / "fixtures"
    rows: list[dict[str, Any]] = []
    if not fixtures_root.is_dir():
        return rows
    for path in sorted(p for p in fixtures_root.rglob("*") if p.suffix.lower() in FIXTURE_EXTENSIONS):
        text = _read_text(path)
        header = text.splitlines()[0] if text.splitlines() else ""
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "name": path.name,
                "suffix": path.suffix.lower(),
                "bytes": path.stat().st_size,
                "engine": _classify_engine(header),
                "distro": _classify_distro(text[:400]),
                "platform": _classify_platform(text),
                "origin": "real" if "real_miktex" in path.as_posix() else "synthetic-or-mixed",
            }
        )
    return rows


def _feature_matrix(tests: list[dict[str, Any]], fixtures: list[dict[str, Any]], root: Path) -> list[dict[str, Any]]:
    fixture_texts = {row["path"]: _read_text(root / row["path"]).lower() for row in fixtures}
    matrix: list[dict[str, Any]] = []
    for feature in FEATURES:
        test_hits = [test["file"] + "::" + test["name"] for test in tests if feature.key in test["features"]]
        fixture_hits = [path for path, text in fixture_texts.items() if re.search(feature.pattern, text, re.I)]
        if fixture_hits:
            status = "fixture"
        elif test_hits:
            status = "test-only"
        else:
            status = "missing"
        matrix.append(
            {
                "key": feature.key,
                "label": feature.label,
                "status": status,
                "test_hits": len(test_hits),
                "fixture_hits": len(fixture_hits),
                "sample_tests": test_hits[:3],
                "sample_fixtures": fixture_hits[:3],
            }
        )
    return matrix


def _run_coverage(root: Path) -> dict[str, Any] | None:
    with tempfile.TemporaryDirectory(prefix="pytexlogs-latex-cov-") as temp_dir:
        cov_path = Path(temp_dir) / "coverage.json"
        command = [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "-q",
            "--cov=pytexlogs.parsers.latex",
            "--cov-branch",
            f"--cov-report=json:{cov_path}",
        ]
        completed = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            check=False,
        )
        if not cov_path.exists():
            return {
                "ok": False,
                "returncode": completed.returncode,
                "pytest_tail": (completed.stdout + completed.stderr).strip().splitlines()[-8:],
                "error": "coverage json 未生成",
            }
        data = json.loads(cov_path.read_text(encoding="utf-8"))
        latex_payload = next(
            (
                value
                for key, value in data["files"].items()
                if key.replace("\\", "/").endswith("pytexlogs/parsers/latex.py")
            ),
            None,
        )
        if latex_payload is None:
            return {"ok": False, "returncode": completed.returncode, "error": "coverage json 中没有 latex.py"}
        source_path = root / LATEX_SOURCE
        source_lines = _read_text(source_path).splitlines()
        missing = []
        for line_number in latex_payload.get("missing_lines", []):
            snippet = source_lines[line_number - 1].strip() if 0 < line_number <= len(source_lines) else "<越界>"
            missing.append({"line": line_number, "source": snippet})
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "pytest_tail": (completed.stdout + completed.stderr).strip().splitlines()[-8:],
            "summary": latex_payload["summary"],
            "missing_lines": missing,
            "missing_branches": latex_payload.get("missing_branches", []),
        }


def _build_audit(root: Path, include_coverage: bool) -> dict[str, Any]:
    tests = _collect_test_functions(root)
    dedicated_files = {
        test["file"]
        for test in tests
        if test["file"].startswith("test_latex_") or test["file"] == "test_round10_latex.py"
    }
    latex_tests = [test for test in tests if test.get("latex_related") or test["file"] in dedicated_files]
    dedicated_tests = [test for test in tests if test["file"] in dedicated_files]
    fixtures = _collect_fixtures(root)
    log_fixtures = [fixture for fixture in fixtures if fixture["suffix"] == ".log"]
    matrix = _feature_matrix(latex_tests, fixtures, root)
    coverage = _run_coverage(root) if include_coverage else None
    return {
        "root": str(root),
        "tests": {
            "total_functions": len(tests),
            "latex_related_functions": len(latex_tests),
            "latex_dedicated_functions": len(dedicated_tests),
            "latex_dedicated_files": sorted(dedicated_files),
            "latex_related_files": sorted({test["file"] for test in latex_tests}),
        },
        "fixtures": fixtures,
        "fixture_summary": {
            "total": len(fixtures),
            "logs": len(log_fixtures),
            "engines": sorted({row["engine"] for row in log_fixtures}),
            "distros": sorted({row["distro"] for row in log_fixtures}),
            "platforms": sorted({row["platform"] for row in log_fixtures}),
        },
        "matrix": matrix,
        "coverage": coverage,
    }


def _render_markdown(audit: dict[str, Any]) -> str:
    lines: list[str] = ["# LaTeX 测试审计", ""]
    tests = audit["tests"]
    fixture_summary = audit["fixture_summary"]
    lines.extend(
        [
            "## 总览",
            "",
            f"- LaTeX 相关 test 函数：**{tests['latex_related_functions']}** / 全部 {tests['total_functions']}",
            f"- 其中 LaTeX 专用测试文件：**{tests['latex_dedicated_functions']}** 个",
            f"- 夹具：**{fixture_summary['total']}** 个，其中 `.log` **{fixture_summary['logs']}** 个",
            f"- 日志引擎：{', '.join(fixture_summary['engines']) or '无'}",
            f"- 日志发行版：{', '.join(fixture_summary['distros']) or '无'}",
            f"- 日志路径平台：{', '.join(fixture_summary['platforms']) or '无'}",
            "",
            "## 特性矩阵",
            "",
            "> 状态为启发式判断：`fixture` 表示有夹具文本命中，`test-only` 表示只有测试代码命中，`missing` 表示两者都没有。",
            "",
            "| 特性 | 测试命中 | 夹具命中 | 状态 |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    for row in audit["matrix"]:
        lines.append(
            f"| {row['label']} (`{row['key']}`) | {row['test_hits']} | {row['fixture_hits']} | {row['status']} |"
        )
    lines.extend(["", "## 夹具清单", "", "| 文件 | 引擎 | 发行版 | 平台 | 大小 |", "| --- | --- | --- | --- | ---: |"])
    for row in audit["fixtures"]:
        lines.append(f"| `{row['path']}` | {row['engine']} | {row['distro']} | {row['platform']} | {row['bytes']} B |")
    coverage = audit.get("coverage")
    if coverage:
        lines.extend(["", "## 覆盖率", ""])
        if not coverage.get("ok") and "summary" not in coverage:
            lines.append(f"- 覆盖率运行失败：`{coverage.get('error', '未知错误')}`")
            for tail in coverage.get("pytest_tail", []):
                lines.append(f"  - `{tail}`")
        else:
            summary = coverage["summary"]
            lines.append(
                f"- 行覆盖：**{summary['percent_statements_covered_display']}%** "
                f"({summary['num_statements'] - summary['missing_lines']}/{summary['num_statements']})"
            )
            lines.append(
                f"- 分支覆盖：**{summary['percent_branches_covered_display']}%** "
                f"({summary['covered_branches']}/{summary['num_branches']})，"
                f"partial branch **{summary['num_partial_branches']}**"
            )
            lines.extend(["", "### 未覆盖行", "", "| 行 | 源码 |", "| ---: | --- |"])
            for row in coverage.get("missing_lines", []):
                lines.append(f"| {row['line']} | `{row['source']}` |")
            lines.extend(["", "### Partial branches", "", "```text"])
            lines.extend(f"{source} -> {target}" for source, target in coverage.get("missing_branches", []))
            lines.extend(["```"])
    lines.extend(
        [
            "",
            "## 建议",
            "",
            "- 先补 `missing` 与 `test-only` 的特性，再处理 partial branch；不要用无断言的日志堆行覆盖率。",
            "- 真实夹具必须记录引擎、发行版、平台、来源与脱敏信息；`latex_real` 中的混合路径样本不能当作真实跨平台证据。",
            "- 覆盖率只能说明代码被执行，不能说明断言有效；需要配合 golden snapshot、确定性模糊测试与变异测试。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="仓库根目录")
    parser.add_argument("--no-coverage", action="store_true", help="跳过 pytest/coverage")
    parser.add_argument("--json-out", type=Path, help="JSON 报告输出路径")
    parser.add_argument("--markdown-out", type=Path, help="Markdown 报告输出路径")
    parser.add_argument("--min-line", type=float, default=0.0, help="行覆盖率下限（百分比），0 表示不检查")
    parser.add_argument("--min-branch", type=float, default=0.0, help="分支覆盖率下限（百分比），0 表示不检查")
    args = parser.parse_args(argv)

    audit = _build_audit(args.root, include_coverage=not args.no_coverage)
    markdown = _render_markdown(audit)

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown_out:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(markdown + "\n", encoding="utf-8")

    print(markdown)

    coverage = audit.get("coverage")
    if not coverage or "summary" not in coverage:
        return 0
    summary = coverage["summary"]
    failed = False
    if args.min_line and summary["percent_statements_covered"] < args.min_line:
        print(f"行覆盖率 {summary['percent_statements_covered']:.2f}% 低于下限 {args.min_line:.2f}%", file=sys.stderr)
        failed = True
    if args.min_branch and summary["percent_branches_covered"] < args.min_branch:
        print(f"分支覆盖率 {summary['percent_branches_covered']:.2f}% 低于下限 {args.min_branch:.2f}%", file=sys.stderr)
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
