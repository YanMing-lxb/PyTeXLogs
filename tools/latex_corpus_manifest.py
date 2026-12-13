#!/usr/bin/env python3
"""维护 LaTeX 真实语料 manifest、SHA256 与 golden 快照。

设计目标：
- manifest 是人工维护的“声明式期望”，脚本只做机械校验与快照生成；
- golden 只锁 error/warning 条目与稳定字段，避免 info 文案微调造成大面积 diff；
- ``--check`` 用于 CI 与本地预检，任何 SHA 或 golden 漂移都会失败并有 diff。

示例::

    uv run python tools/latex_corpus_manifest.py --update-sha
    uv run python tools/latex_corpus_manifest.py --update-golden
    uv run python tools/latex_corpus_manifest.py --check
    uv run python tools/latex_corpus_manifest.py --matrix
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pytexlogs.core.models import LogLevel  # noqa: E402
from pytexlogs.parsers.latex import LatexLogParser  # noqa: E402

DEFAULT_MANIFEST = PROJECT_ROOT / "tests" / "fixtures" / "latex_corpus" / "manifest.json"
DEFAULT_GOLDEN_DIR = PROJECT_ROOT / "tests" / "fixtures" / "latex_corpus" / "golden"
STAT_KEYS = (
    "errors_count",
    "warnings_count",
    "undefined_refs",
    "undefined_cites",
    "overfull_boxes",
    "underfull_boxes",
    "pages_output",
    "build_outcome",
)


def load_manifest(path: Path) -> dict[str, Any]:
    """读取 manifest JSON。"""
    return json.loads(path.read_text(encoding="utf-8"))


def case_path(manifest_path: Path, case: dict[str, Any]) -> Path:
    """按 manifest 所在目录解析夹具路径。"""
    return (manifest_path.parent / case["path"]).resolve()


def sha256_file(path: Path) -> str:
    """计算文件原始字节的 SHA256，不按文本编码重写。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _posix_file(value: str) -> str:
    """golden 只比较文件身份，不比较宿主分隔符。"""
    return value.replace("\\", "/")


def canonical(parsed: Any, case_id: str) -> dict[str, Any]:
    """生成稳定、可审查的 golden 结构；只保留 error/warning 条目。"""
    entries: list[dict[str, Any]] = []
    for entry in parsed.entries:
        if entry.level not in (LogLevel.ERROR, LogLevel.WARNING):
            continue
        entries.append(
            {
                "level": entry.level.value,
                "file": _posix_file(entry.file),
                "line": entry.line,
                "rule_id": entry.rule_id,
                "line_end": entry.line_end,
                "page": entry.page,
                "metrics": entry.metrics,
                "text": entry.text.replace("\r\n", "\n").replace("\r", "\n"),
                "context": (
                    entry.context.replace("\r\n", "\n").replace("\r", "\n") if entry.context is not None else None
                ),
            }
        )
    return {
        "schema_version": 1,
        "case_id": case_id,
        "stats": {key: parsed.stats.get(key) for key in STAT_KEYS},
        "entries": entries,
    }


def _golden_text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def update_sha(manifest_path: Path, manifest: dict[str, Any]) -> int:
    """把每个 case 的 sha256 写回 manifest；返回变更数。"""
    changed = 0
    for case in manifest["cases"]:
        path = case_path(manifest_path, case)
        digest = sha256_file(path)
        if case.get("sha256") != digest:
            case["sha256"] = digest
            changed += 1
    if changed:
        manifest_path.write_text(_golden_text(manifest), encoding="utf-8", newline="\n")
    return changed


def update_golden(manifest_path: Path, manifest: dict[str, Any], golden_dir: Path) -> int:
    """按当前解析器重写所有 golden；只应由人工审阅 diff 后执行。"""
    golden_dir.mkdir(parents=True, exist_ok=True)
    parser = LatexLogParser(root_file=manifest.get("root_file", "main.tex"), quiet=True)
    written = 0
    for case in manifest["cases"]:
        path = case_path(manifest_path, case)
        parsed = parser.parse_file(path)
        target = golden_dir / f"{case['id']}.json"
        target.write_text(_golden_text(canonical(parsed, case["id"])), encoding="utf-8", newline="\n")
        written += 1
    return written


def check(manifest_path: Path, manifest: dict[str, Any], golden_dir: Path) -> int:
    """校验 SHA 与 golden；返回错误数（0 表示通过）。"""
    errors = 0
    parser = LatexLogParser(root_file=manifest.get("root_file", "main.tex"), quiet=True)
    for case in manifest["cases"]:
        path = case_path(manifest_path, case)
        label = case["id"]
        if not path.is_file():
            print(f"[FAIL] {label}: missing fixture {path}")
            errors += 1
            continue
        actual_sha = sha256_file(path)
        if case.get("sha256") != actual_sha:
            print(f"[FAIL] {label}: sha256 {actual_sha} != manifest {case.get('sha256')}")
            errors += 1
        target = golden_dir / f"{label}.json"
        if not target.is_file():
            print(f"[FAIL] {label}: missing golden {target}")
            errors += 1
            continue
        expected = json.loads(target.read_text(encoding="utf-8"))
        actual = canonical(parser.parse_file(path), label)
        if actual != expected:
            print(f"[FAIL] {label}: golden drift")
            diff = difflib.unified_diff(
                _golden_text(expected).splitlines(),
                _golden_text(actual).splitlines(),
                fromfile=f"{label}.golden",
                tofile=f"{label}.actual",
                lineterm="",
            )
            for line in list(diff)[:80]:
                print(line)
            errors += 1
        else:
            print(f"[ OK ] {label}")
    return errors


def print_matrix(manifest: dict[str, Any]) -> None:
    """打印引擎 × 发行版 × 结局矩阵，便于人工审查覆盖缺口。"""
    print(f"{'id':38} {'engine':9} {'distribution':12} {'platform':9} {'outcome':10}")
    print("-" * 84)
    for case in manifest["cases"]:
        outcome = case.get("expect", {}).get("stats", {}).get("build_outcome", "?")
        print(f"{case['id']:38} {case['engine']:9} {case['distribution']:12} {case['platform']:9} {outcome:10}")
    coverage = manifest.get("coverage", {})
    print("\ncoverage:")
    for key in ("engines", "distributions", "platforms", "outcomes"):
        print(f"  {key}: {', '.join(coverage.get(key, []))}")
    gaps = coverage.get("gaps", [])
    if gaps:
        print("gaps:")
        for gap in gaps:
            print(f"  - {gap}")


def main() -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--golden-dir", type=Path, default=DEFAULT_GOLDEN_DIR)
    parser.add_argument("--update-sha", action="store_true", help="重算并写回夹具 SHA256")
    parser.add_argument("--update-golden", action="store_true", help="重写 golden 快照")
    parser.add_argument("--check", action="store_true", help="校验 SHA 与 golden")
    parser.add_argument("--matrix", action="store_true", help="打印覆盖矩阵")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    did_work = False

    if args.update_sha:
        changed = update_sha(args.manifest, manifest)
        print(f"updated sha256: {changed} case(s)")
        did_work = True
    if args.update_golden:
        written = update_golden(args.manifest, manifest, args.golden_dir)
        print(f"updated golden: {written} case(s)")
        did_work = True
    if args.check:
        errors = check(args.manifest, manifest, args.golden_dir)
        did_work = True
        if errors:
            print(f"check failed: {errors} problem(s)")
            return 1
        print("check passed")
    if args.matrix or not did_work:
        print_matrix(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
