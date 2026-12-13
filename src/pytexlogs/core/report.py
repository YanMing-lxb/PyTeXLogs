"""报告序列化/反序列化工具：dict_to_report、write_report、load_report。

另含基线去重键、基线过滤与报告装配等纯领域流程；这些逻辑与 argv、终端文案、
退出码无关，可被 CLI 与其它调用方复用。
"""

import dataclasses
import json
import logging
import os
import tempfile
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

from .models import (
    REPORT_SCHEMA_VERSION,
    ConfigIgnoredReport,
    LogEntry,
    LogLevel,
    ParsedPipelineReport,
    ParseError,
    ParseFailure,
    PipelineMeta,
    ReferencesReport,
    ReportWriteResult,
    ToolResultReport,
    level_from_value,
)
from .stats import recompute_stats

logger = logging.getLogger(__name__)


def _json_default(value: Any) -> Any:
    """``default`` 回调：等级枚举投影为 ``.value`` 字符串，其余按字符串兜底。"""
    if isinstance(value, LogLevel):
        return value.value
    return str(value)


#: 合法等级集合直接由 :class:`LogLevel` 派生，避免白名单与枚举漂移
#: （历史问题是白名单漏掉 ``font/graphic/page``，导致报告回读时被降级成 ``info``）。
_VALID_LEVELS: frozenset[str] = frozenset(lv.value for lv in LogLevel)

#: 需要递归还原成 dataclass 的嵌套字段 → 目标类型。
_NESTED_FIELDS: dict[str, type[Any]] = {
    "pipeline": PipelineMeta,
    "references": ReferencesReport,
    "config_ignored": ConfigIgnoredReport,
    "report_write": ReportWriteResult,
}

#: 需要递归还原的元素字段 → 元素类型。
_LIST_FIELDS: dict[str, type[Any]] = {
    "entries": LogEntry,
    "suppressed_entries": LogEntry,
    "tool_results": ToolResultReport,
    "parse_failures": ParseFailure,
}


def _from_dict_simple(cls: type[Any], d: dict[str, Any]) -> Any:
    """从 dict 构造 dataclass 实例；未知字段收进 ``custom_fields`` 以免信息丢失。

    0.6.1 起不再用 ``try: cls(**known) except TypeError`` 兜底：模型里所有字段
    都有默认值，缺字段本该走默认值，``TypeError`` 只说明调用方传了脏数据。旧兜底
    会把这类错误吞掉，换来一个字段全空但"看起来正常"的对象。
    """
    cls_fields = {f.name for f in dataclasses.fields(cls)}
    known: dict[str, Any] = {k: v for k, v in d.items() if k in cls_fields}
    unknown: dict[str, Any] = {k: v for k, v in d.items() if k not in cls_fields}

    for fname, value in known.items():
        nested_cls = _NESTED_FIELDS.get(fname)
        if nested_cls is not None and isinstance(value, dict):
            known[fname] = _from_dict_simple(nested_cls, value)
            continue
        item_cls = _LIST_FIELDS.get(fname)
        if item_cls is not None and isinstance(value, list):
            known[fname] = [_from_dict_simple(item_cls, item) if isinstance(item, dict) else item for item in value]

    if cls is LogEntry:
        level = known.get("level")
        if not isinstance(level, LogLevel) and level not in _VALID_LEVELS:
            if level:
                logger.warning("报告中出现未知等级 %s，按 info 处理", level)
            known["level"] = LogLevel.INFO
        else:
            known["level"] = level_from_value(level)

    instance = cls(**known)
    if unknown and "custom_fields" in cls_fields:
        instance.custom_fields.update(unknown)
    return instance


def dict_to_report(d: dict[str, Any]) -> ParsedPipelineReport:
    """从 dict 递归构造 ParsedPipelineReport。"""
    if not isinstance(d, dict):
        raise TypeError(f"报告顶层必须是 JSON object，实际是 {type(d).__name__}")
    result: Any = _from_dict_simple(ParsedPipelineReport, d)
    return result


def _write_report_impl(report: ParsedPipelineReport, path: str | Path) -> tuple[Path | None, str | None]:
    """写报告并同时返回失败原因；公开的 ``write_report`` 只暴露路径。"""
    from ..exporters.json import report_to_dict

    path = Path(path)
    tmp: Path | None = None
    fd: int | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        tmp = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            fd = None
            json.dump(
                report_to_dict(report),
                f,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=_json_default,
            )
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    except Exception as e:
        # 任何失败都要清掉半截临时文件；报告本身是可选产物，不能污染项目目录
        logger.warning("报告写入失败: %s", path, exc_info=True)
        if fd is not None:
            with suppress(OSError):
                os.close(fd)
        if tmp is not None:
            with suppress(OSError):
                tmp.unlink(missing_ok=True)
        return None, f"{type(e).__name__}: {e}"
    return path, None


def write_report(report: ParsedPipelineReport, path: str | Path) -> Path | None:
    """原子式写入 JSON 报告到 path，失败返回 None（不留下临时文件）。"""
    return _write_report_impl(report, path)[0]


def _load_report_dict(path: str | Path) -> dict[str, Any]:
    """读取并校验报告顶层结构；``load_report`` 与 baseline 共用同一份解析。

    版本契约：缺失 / 低于当前 :data:`REPORT_SCHEMA_VERSION` 的报告直接抛
    :class:`~core.models.ParseError`，不写迁移层；高于当前版本只给警告。
    """
    try:
        with Path(path).open(encoding="utf-8") as f:
            d: dict[str, Any] = json.load(f)
    except FileNotFoundError:
        logger.error("报告文件不存在: %s", path)
        raise
    except json.JSONDecodeError as e:
        logger.error("报告文件 JSON 格式错误: %s - %s", path, e)
        raise
    except Exception as e:
        logger.error("加载报告文件失败: %s - %s", path, e)
        raise
    if not isinstance(d, dict):
        logger.error("报告顶层不是 JSON object: %s（实际 %s）", path, type(d).__name__)
        raise TypeError(f"报告顶层必须是 JSON object，实际是 {type(d).__name__}")

    sv = d.get("schema_version")
    if sv is None:
        raise ParseError("报告缺少 schema_version 字段；报告版本过旧，请用当前版本重新生成")
    if not isinstance(sv, int) or isinstance(sv, bool):
        raise ParseError(f"报告 schema_version 非法：{sv!r}")
    if sv < REPORT_SCHEMA_VERSION:
        raise ParseError(f"报告版本过旧（schema_version={sv}，当前 {REPORT_SCHEMA_VERSION}），请用当前版本重新生成")
    if sv > REPORT_SCHEMA_VERSION:
        logger.warning(
            "schema_version %d 高于当前 %d，部分字段可能被忽略",
            sv,
            REPORT_SCHEMA_VERSION,
        )
    return d


def load_report(path: str | Path) -> ParsedPipelineReport:
    """从 JSON 文件加载 ParsedPipelineReport；旧版本/旧形状直接拒绝。"""
    return dict_to_report(_load_report_dict(path))


def load_baseline_report(path: str | Path) -> ParsedPipelineReport:
    """加载 baseline 报告；只接受 ``--write-report`` 产出的完整报告。

    旧的 ``export --format json`` 列表形状（顶层只有 ``results``）已不再兼容：
    缺少 ``tool_results`` 字段即抛 :class:`~core.models.ParseError`，由 CLI 转为
    可读用法错误，避免静默空基线或退化比对。
    """
    raw = _load_report_dict(path)
    if "tool_results" not in raw:
        raise ParseError("基线报告缺少 tool_results 字段：需要 --write-report 生成的完整报告，export 列表格式不再兼容")
    return dict_to_report(raw)


def entry_key(
    level: str,
    file: str | None,
    line: int | None,
    text: str,
    rule_id: str | None = None,
) -> tuple[str, ...]:
    """条目去重键：规则键 + 旧文本键（任一命中即视为“已存在”）。

    刻意不包含 ``line``：正文只在前面插入几行时，同一个问题会换行号，
    但不应被 baseline 当成“新增告警”。行号仍保留在报告和展示中。
    文本键做空白归一化，避免日志折行差异造成误报；规则键让上游文案改写
    （例如 “File ... not found” 换成新句式）不再被误判为新增。
    """
    normalized = " ".join((text or "").split())
    legacy = f"text|{level}|{file or ''}|{normalized}"
    if rule_id:
        return (f"rule|{level}|{file or ''}|{rule_id}", legacy)
    return (legacy,)


def filter_against_baseline(
    results: Sequence[ToolResultReport],
    baseline_path: str | Path,
) -> list[ToolResultReport]:
    """只保留「上次报告里没有」的条目（新增或文本变化的回归）。"""
    report = load_baseline_report(baseline_path)
    seen: set[str] = set()
    for tr in report.tool_results:
        for e in tr.entries:
            seen.update(entry_key(str(e.level), e.file, e.line, e.text, e.rule_id))

    filtered: list[ToolResultReport] = []
    for tr in results:
        kept = [
            e
            for e in tr.entries
            if not any(key in seen for key in entry_key(str(e.level), e.file, e.line, e.text, e.rule_id))
        ]
        stats = dict(tr.stats)
        recompute_stats(kept, stats)
        filtered.append(dataclasses.replace(tr, entries=kept, stats=stats))
    return filtered


def assemble_report(
    results: Sequence[ToolResultReport],
    *,
    jobname: str,
    root_file: str,
    auxdir: str,
    outcome: str = "unknown",
    source: str = "cli",
) -> ParsedPipelineReport:
    """把收集到的报告结果折成完整 :class:`ParsedPipelineReport`。

    ``--write-report`` 的职责是给下一次 ``--baseline`` 提供输入，因此只需要
    ``tool_results`` 完整；引用跟踪等流水线专属字段在单文件模式下本来就没有，
    这里明确标记为未跟踪，避免让报告消费者误以为执行过 aux 扫描。

    jobname / root_file / auxdir 由调用方经 :mod:`pytexlogs.core.paths` 推导后传入，
    装配函数本身不再读取输入路径或 argv。
    """
    from .engine import aggregate_build_outcome_detail

    result_list = list(results)
    severity_counts: dict[str, dict[str, int]] = {}
    for tr in result_list:
        category = tr.category or "unknown"
        bucket = severity_counts.setdefault(category, {level.value: 0 for level in LogLevel} | {"total": 0})
        for entry in tr.entries:
            level_value = entry.level.value
            bucket[level_value] = bucket.get(level_value, 0) + 1
            bucket["total"] += 1

    parse_failures: list[ParseFailure] = []
    log_file = ""
    for tr in result_list:
        if not log_file and tr.source_path and tr.source_path != "<stdin>":
            candidate = Path(tr.source_path)
            if candidate.is_file():
                log_file = tr.source_path
        if tr.parse_exception:
            parse_failures.append(
                ParseFailure(
                    step=tr.tool_name,
                    error_type=tr.parse_exception.get("type") or "Error",
                    message=tr.parse_exception.get("message") or "",
                    log_file=tr.source_path or "",
                )
            )
    log_available = bool(log_file)
    outcome_detail = aggregate_build_outcome_detail(result_list)

    return ParsedPipelineReport(
        caller_version="unknown",
        jobname=jobname,
        root_file=root_file,
        auxdir=auxdir,
        pipeline=PipelineMeta(
            total_steps=len(result_list),
            attempted_steps=len(result_list),
            outcome=outcome,  # type: ignore[arg-type]  # 由 aggregate_build_outcome 保证取值
            log_available=log_available,
            log_file=log_file,
            diagnostics_complete=log_available and not parse_failures,
            parse_failures=parse_failures,
            outcome_detail=outcome_detail,
            references_tracked=False,
        ),
        severity_counts=severity_counts,
        tool_results=result_list,
        custom_fields={"source": source},
    )
