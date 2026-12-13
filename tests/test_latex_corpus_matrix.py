"""真实 LaTeX 语料矩阵：manifest 声明、SHA256、统计与 golden 快照。

这个文件只消费 ``tests/fixtures/latex_corpus/manifest.json``，不在测试里硬编码
引擎/发行版分支。新增真实日志时：更新 manifest、运行
``tools/latex_corpus_manifest.py --update-golden``，再人工审阅 golden diff。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pytexlogs.core.hints import hint_for_entry
from pytexlogs.core.models import LogLevel
from pytexlogs.parsers.latex import LatexLogParser

CORPUS_DIR = Path(__file__).parent / "fixtures" / "latex_corpus"
MANIFEST_PATH = CORPUS_DIR / "manifest.json"
GOLDEN_DIR = CORPUS_DIR / "golden"


def _load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


MANIFEST = _load_manifest()
CASES: list[dict[str, Any]] = MANIFEST["cases"]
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _posix_file(value: str) -> str:
    return value.replace("\\", "/")


def _canonical(parsed: Any, case_id: str) -> dict[str, Any]:
    """与 ``tools/latex_corpus_manifest.py`` 保持同一 golden schema。"""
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


def _matches(entry: Any, spec: dict[str, Any]) -> bool:
    if "level" in spec and entry.level.value != spec["level"]:
        return False
    if "rule_id" in spec and entry.rule_id != spec["rule_id"]:
        return False
    if "text_contains" in spec and spec["text_contains"] not in entry.text:
        return False
    if "file" in spec and _posix_file(entry.file) != spec["file"]:
        return False
    if "line" in spec and entry.line != spec["line"]:
        return False
    return True


def _count_matches(entries: Any, spec: dict[str, Any]) -> int:
    return sum(1 for entry in entries if _matches(entry, spec))


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_corpus_case_matches_manifest(case: dict[str, Any]) -> None:
    """每个真实日志都必须满足 manifest 的统计、条目与 golden 契约。"""
    path = (MANIFEST_PATH.parent / case["path"]).resolve()
    assert path.is_file(), f"missing fixture: {path}"
    assert _sha256(path) == case["sha256"], f"fixture hash drift: {path}"

    parsed = LatexLogParser(root_file=MANIFEST["root_file"], quiet=True).parse_file(path)
    expect = case["expect"]

    for key in STAT_KEYS:
        assert parsed.stats.get(key) == expect["stats"][key], (case["id"], key, parsed.stats)
    if "outcome_detail_contains" in expect:
        assert expect["outcome_detail_contains"] in parsed.stats["build_outcome_detail"]

    for spec in expect.get("required_entries", []):
        count = _count_matches(parsed.entries, spec)
        expected_count = spec.get("count")
        if expected_count is not None:
            assert count == expected_count, (case["id"], spec, count)
        else:
            assert count >= 1, (case["id"], spec)

    for spec in expect.get("required_hints", []):
        matched = 0
        for entry in parsed.entries:
            if not _matches(entry, {k: v for k, v in spec.items() if k != "rule_id"}):
                continue
            hint = hint_for_entry(entry, tool_name=case["engine"])
            if hint is None or hint.rule_id != spec["rule_id"]:
                continue
            if "text_contains_in_hint" in spec and spec["text_contains_in_hint"] not in hint.text:
                continue
            matched += 1
        expected_count = spec.get("count", 1)
        assert matched == expected_count, (case["id"], spec, matched)

    for rule_id in expect.get("forbidden_hints", []):
        for entry in parsed.entries:
            hint = hint_for_entry(entry, tool_name=case["engine"])
            assert hint is None or hint.rule_id != rule_id, (case["id"], rule_id, entry.text)

    golden_path = GOLDEN_DIR / f"{case['id']}.json"
    assert golden_path.is_file(), f"missing golden: {golden_path}"
    expected_golden = json.loads(golden_path.read_text(encoding="utf-8"))
    assert _canonical(parsed, case["id"]) == expected_golden, f"golden drift: {case['id']}"


def test_manifest_covers_three_engines_and_two_distributions() -> None:
    """防止后续误删矩阵维度：至少三引擎、两发行版、两平台、三类结局。"""
    engines = {case["engine"] for case in CASES}
    distributions = {case["distribution"] for case in CASES}
    platforms = {case["platform"] for case in CASES}
    outcomes = {case["expect"]["stats"]["build_outcome"] for case in CASES}
    assert {"pdflatex", "xelatex", "lualatex"} <= engines
    assert {"TeX Live", "MiKTeX"} <= distributions
    assert {"Linux", "Windows"} <= platforms
    assert {"ok", "fatal", "no_output"} <= outcomes
