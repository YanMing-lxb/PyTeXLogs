"""按项目配置里的 ``ignore`` 规则过滤报告条目。"""

from __future__ import annotations

import dataclasses
import fnmatch
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from .models import ReportEntry, ToolResultReport
from .stats import recompute_stats

__all__ = ["apply_ignore"]


@dataclass(frozen=True, slots=True)
class _PreparedRule:
    """预编译后的规则：避免每条目重复编译正则、重复判断 glob 形态。"""

    source: Any
    text_pattern: re.Pattern[str] | None
    file_pattern: str | None
    basename_only: bool


def _prepare(rules: Sequence[Any]) -> list[_PreparedRule]:
    prepared: list[_PreparedRule] = []
    for rule in rules:
        text = getattr(rule, "text", None)
        file_pattern = getattr(rule, "file", None)
        prepared.append(
            _PreparedRule(
                source=rule,
                text_pattern=re.compile(text) if text else None,
                file_pattern=file_pattern,
                basename_only=bool(file_pattern) and "/" not in file_pattern,
            )
        )
    return prepared


def _file_matches(pattern: str, raw: str | None, *, basename_only: bool) -> bool:
    if not raw:
        return False
    posix = raw.replace("\\", "/")
    name = posix.rsplit("/", 1)[-1]
    # 绝大多数规则写 ``*.tex``：只比 basename，避免为每个条目构造 Path。
    if basename_only:
        return fnmatch.fnmatchcase(name, pattern)
    if fnmatch.fnmatchcase(posix, pattern):
        return True
    try:
        return Path(posix).match(pattern)
    except ValueError, OSError:
        return False


def _rule_id(
    entry: ReportEntry,
    report: ToolResultReport,
    language: str,
    target_ids: frozenset[str],
) -> str | None:
    # 解析器已给出稳定 ID 且正是配置关心的规则：直接用，省掉整张 hints 规则表。
    if entry.rule_id and entry.rule_id in target_ids:
        return entry.rule_id
    # 否则回退到 hints：旧配置里的 ``rule = "log_hint"`` 仍能命中
    # ``overfull_hbox`` 这类新增的结构化条目。
    return _rule_id_cached(
        entry.text or "",
        entry.error_pos_text or "",
        entry.file or "",
        report.tool_name or "",
        getattr(report, "jobname", None) or "",
        getattr(report, "root_file", None) or "",
        language,
        target_ids,
    )


@lru_cache(maxsize=4096)
def _rule_id_cached(
    text: str,
    error_pos_text: str,
    file: str,
    tool_name: str,
    jobname: str,
    root_file: str,
    language: str,
    target_ids: frozenset[str],
) -> str | None:
    """按条目内容缓存首个命中的规则 id；真实日志里同一条警告常重复出现。"""
    from ..hints import _rule_id_for_text

    if error_pos_text and error_pos_text not in text:
        text = f"{text}\n{error_pos_text}"
    return _rule_id_for_text(text, target_ids, tool_name=tool_name)


def _preconditions_match(entry: ReportEntry, report: ToolResultReport, prepared: _PreparedRule) -> bool:
    """只检查非 rule 条件，用于推迟昂贵的 hint 规则识别。"""
    rule = prepared.source
    if rule.tool and (report.tool_name or "").lower() != rule.tool.lower():
        return False
    if prepared.file_pattern and not _file_matches(
        prepared.file_pattern, entry.file, basename_only=prepared.basename_only
    ):
        return False
    if prepared.text_pattern and not prepared.text_pattern.search(entry.text or ""):
        return False
    return True


def _matches(
    entry: ReportEntry,
    report: ToolResultReport,
    prepared: _PreparedRule,
    entry_rule_id: str | None,
) -> bool:
    rule = prepared.source
    if rule.tool and (report.tool_name or "").lower() != rule.tool.lower():
        return False
    if prepared.file_pattern and not _file_matches(
        prepared.file_pattern, entry.file, basename_only=prepared.basename_only
    ):
        return False
    if prepared.text_pattern and not prepared.text_pattern.search(entry.text or ""):
        return False
    if rule.rule and entry_rule_id != rule.rule:
        return False
    return True


def apply_ignore(
    results: Sequence[ToolResultReport],
    rules: Sequence[Any],
    *,
    language: str = "zh",
    collect_counts: bool = True,
) -> tuple[list[ToolResultReport], list[int]]:
    """返回过滤后的报告与每条规则的命中数（与 ``rules`` 下标对齐）。

    ``collect_counts=False`` 时只保证过滤结果正确，命中计数不完整：第一条规则
    命中后立即结束该条目的规则扫描，避免为不展示的统计跑完整张规则表。
    """
    if not rules:
        return list(results), []
    prepared_rules = _prepare(rules)
    rule_based = [prepared for prepared in prepared_rules if prepared.source.rule]
    target_ids = frozenset(rule.source.rule for rule in rule_based if rule.source.rule)
    # 只有 ``rule`` 的规则必须对每条目跑 hint；带 file/text/tool 的规则先过廉价条件。
    always_rule = any(not (rule.source.tool or rule.source.file or rule.source.text) for rule in rule_based)
    counts = [0] * len(rules)
    filtered: list[ToolResultReport] = []
    for report in results:
        kept: list[ReportEntry] = []
        for entry in report.entries:
            entry_rule_id = None
            if rule_based and (always_rule or any(_preconditions_match(entry, report, rule) for rule in rule_based)):
                # 同一条目的 hint 只算一次；多条 rule 规则共用。
                entry_rule_id = _rule_id(entry, report, language, target_ids)
            matched = False
            for index, prepared in enumerate(prepared_rules):
                if _matches(entry, report, prepared, entry_rule_id):
                    if collect_counts:
                        counts[index] += 1
                    matched = True
                    if not collect_counts:
                        break
            if not matched:
                kept.append(entry)
        if len(kept) == len(report.entries):
            filtered.append(report)
            continue
        stats = dict(report.stats)
        recompute_stats(kept, stats)
        filtered.append(dataclasses.replace(report, entries=kept, stats=stats))
    return filtered, counts
