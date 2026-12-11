"""日志解析流水线门面：对外暴露 run_pipeline 作为唯一入口。"""

import logging
import re
import time
import warnings
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .fls import find_usable_fls, inspect_fls
from .ignore import apply_ignore
from .logkind import _append_captured_steps, plan_default_steps
from .manager import LogParserManager
from .models import (
    REPORT_SCHEMA_VERSION,
    ConfigIgnoredReport,
    LogLevel,
    ParsedLog,
    ParsedPipelineReport,
    ParseFailure,
    PipelineMeta,
    ReferencesReport,
    ReportEntry,
    ReportWriteResult,
    ToolResultReport,
)
from .reftracker import RefChangeTracker
from .stats import recompute_stats

logger = logging.getLogger(__name__)

#: 合法等级字符串集合：直接由枚举派生，报告与统计共用同一口径。
_LEVEL_VALUES: frozenset[str] = frozenset(level.value for level in LogLevel)


class _UnsetType:
    """区分“未传参”和显式 ``None``；仅用于 ``summary_max_entries``。"""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


_UNSET = _UnsetType()


@dataclass(slots=True)
class PipelineOptions:
    """``run_pipeline`` 的可选参数包（内部结构，不加入公共 ``__all__``）。

    优先级固定为：显式参数 > ``options`` > ``project_config`` > 默认值。
    ``None`` 表示“没有覆盖”，布尔项也用 ``None`` 区分“未指定”与显式 ``False``。
    """

    ignore_specs: Sequence[Any] | None = None
    language: str | None = None
    summary_width: int | None = None
    summary_max_entries: int | None = None
    show_hints: bool | None = None
    show_info: bool | None = None
    ref_translate_fn: Callable[[str], str] | None = None


def _spec_is_empty(spec: Any) -> bool:
    """一条忽略规则是否没有任何条件（空规则会吞掉全部条目）。"""
    return not any(getattr(spec, key, None) for key in ("rule", "file", "text", "tool"))


def _coerce_ignore_specs(raw: Sequence[Any] | None) -> list[Any]:
    """把 dict / IgnoreSpec / 鸭子类型规则统一成可交给 ``apply_ignore`` 的对象。

    非法正则直接跳过并 warning，保持 0.6.4 ``ignore_patterns`` 的容错语义。
    """
    from ..config import IgnoreSpec

    specs: list[Any] = []
    for item in raw or ():
        if isinstance(item, IgnoreSpec):
            spec = item
        elif isinstance(item, Mapping):
            spec = IgnoreSpec(**{key: item.get(key) for key in ("rule", "file", "text", "tool")})
        else:
            # 鸭子类型规则也先收敛成 IgnoreSpec：apply_ignore 需要完整的
            # rule/file/text/tool 属性，不能只依赖调用方恰好提供了其中一部分。
            spec = IgnoreSpec(**{key: getattr(item, key, None) for key in ("rule", "file", "text", "tool")})
        if _spec_is_empty(spec):
            logger.warning("ignore spec has no conditions; skipped: %r", spec)
            continue
        text = getattr(spec, "text", None)
        if text:
            try:
                re.compile(text)
            except re.error as exc:
                logger.warning("ignore spec %r is not a valid regex; skipped: %s", text, exc)
                continue
        specs.append(spec)
    return specs


def _specs_from_ignore_patterns(ignore_patterns: Sequence[str] | None) -> list[Any]:
    """把旧的 ``ignore_patterns`` 文本正则转成 ``IgnoreSpec(text=...)``。"""
    from ..config import IgnoreSpec

    specs: list[Any] = []
    for raw in ignore_patterns or ():
        try:
            re.compile(raw)
        except re.error as exc:
            logger.warning("ignore spec %r is not a valid regex; skipped: %s", raw, exc)
            continue
        specs.append(IgnoreSpec(text=raw))
    return specs


def _project_config_values(project_config: Any) -> dict[str, Any]:
    """把旧 ``project_config``（dict 或 Config 对象）归一成受支持的键。

    该参数 0.6.5 起仅作为兼容入口；非空时发出 ``DeprecationWarning``，未知键
    只 warning 不崩溃。非法值同样降级为 warning，避免库调用被配置问题打断。
    """
    if not project_config:
        return {}
    if isinstance(project_config, Mapping):
        data = dict(project_config)
    else:
        data = {
            key: getattr(project_config, key)
            for key in (
                "ignore",
                "lang",
                "width",
                "summary_max_entries",
                "show_hints",
                "show_info",
                "ref_translate_fn",
            )
            if hasattr(project_config, key)
        }

    warnings.warn(
        "run_pipeline(project_config=...) 已弃用，请改用 PipelineOptions 或显式参数",
        DeprecationWarning,
        stacklevel=3,
    )
    known = {
        "ignore",
        "lang",
        "width",
        "summary_max_entries",
        "show_hints",
        "show_info",
        "ref_translate_fn",
    }
    unknown = set(data) - known
    if unknown:
        logger.warning("project_config: unknown keys ignored: %s", sorted(unknown))

    values: dict[str, Any] = {}
    lang = data.get("lang")
    if lang is not None:
        if lang in {"zh", "en"}:
            values["lang"] = lang
        else:
            logger.warning("project_config.lang must be zh/en; ignored: %r", lang)
    width = data.get("width")
    if width is not None:
        if isinstance(width, int) and not isinstance(width, bool) and width > 0:
            values["width"] = width
        else:
            logger.warning("project_config.width must be a positive integer; ignored: %r", width)
    max_entries = data.get("summary_max_entries")
    if max_entries is not None:
        if isinstance(max_entries, int) and not isinstance(max_entries, bool) and max_entries >= 0:
            values["summary_max_entries"] = max_entries
        else:
            logger.warning(
                "project_config.summary_max_entries must be a non-negative integer; ignored: %r", max_entries
            )
    for key in ("show_hints", "show_info"):
        flag = data.get(key)
        if flag is not None:
            if isinstance(flag, bool):
                values[key] = flag
            else:
                logger.warning("project_config.%s must be a bool; ignored: %r", key, flag)
    translate_fn = data.get("ref_translate_fn")
    if translate_fn is not None:
        if callable(translate_fn):
            values["ref_translate_fn"] = translate_fn
        else:
            logger.warning("project_config.ref_translate_fn must be callable; ignored")
    ignore = data.get("ignore")
    # 空 ignore 只是 Config 的默认值，不能算“显式选择了规则集”：
    # 否则会把调用方的 ignore_patterns / ignore_specs 静默吞掉。
    if ignore:
        values["ignore"] = ignore
    return values


def _build_severity_counts(tool_reports: Sequence[ToolResultReport]) -> dict[str, dict[str, int]]:
    """按类别聚合等级桶；所有等级都由枚举动态生成，避免漏桶。"""
    empty_buckets = {**{value: 0 for value in _LEVEL_VALUES}, "total": 0}
    severity_counts: dict[str, dict[str, int]] = {}
    for tool in tool_reports:
        bucket = severity_counts.setdefault(tool.category, dict(empty_buckets))
        for entry in tool.entries:
            if entry.level in bucket:
                bucket[entry.level] += 1
            bucket["total"] += 1
    return severity_counts


def _infer_jobname(auxdir: str | Path, root_file: str | None) -> str | None:
    """未显式给 jobname 时，从 root_file 或 auxdir 里的真实产物推断。

    目录里通常同时有 ``main.tex`` 与 ``main.log``。优先 ``.log`` 是因为日志
    文件名就是编译 jobname；没有日志时再看带 ``\\documentclass`` 的 ``.tex``。
    """
    if root_file:
        return Path(root_file).stem

    aux = Path(auxdir)
    if not aux.is_dir():
        return None

    main_log = aux / "main.log"
    if main_log.is_file():
        return main_log.stem

    def _log_rank(path: Path) -> tuple[int, int, str]:
        try:
            stat = path.stat()
        except OSError:
            return (0, 0, path.name)
        return (stat.st_size, stat.st_mtime_ns, path.name)

    # 与 CLI ``_find_jobname_from_logs`` 保持一致：优先最大的 .log；
    # 同尺寸时再用 mtime/文件名做稳定 tie-break，避免字母序误选 a.log。
    logs = sorted(
        (p for p in aux.glob("*.log") if p.is_file()),
        key=_log_rank,
        reverse=True,
    )
    if logs:
        return logs[0].stem

    tex_files = sorted((p for p in aux.glob("*.tex") if p.is_file()), key=lambda p: p.name)
    for tex in tex_files:
        try:
            with tex.open(encoding="utf-8", errors="ignore") as f:
                head = f.read(65536)
        except OSError:
            continue
        if "\\documentclass" in head:
            return tex.stem
    return tex_files[0].stem if tex_files else None


def run_pipeline(
    jobname: str | None = None,
    auxdir: str | Path | None = None,
    steps: list[str] | None = None,
    captured_outputs: dict[str, str] | None = None,
    ignore_patterns: list[str] | None = None,
    project_config: Any = None,
    root_file: str | None = None,
    write_report_file: bool = False,
    report_path: str | Path | None = None,
    print_terminal: bool | None = None,
    ref_tracker_translate_fn: Callable[[str], str] | None = None,
    pytexmk_version: str | None = None,
    text_len_fn: Callable[[str], int] | None = None,
    ignore_specs: Sequence[Any] | None = None,
    *,
    options: PipelineOptions | None = None,
    language: str | None = None,
    summary_max_entries: int | None | _UnsetType = _UNSET,
    summary_width: int | None = None,
    show_hints: bool | None = None,
    show_info: bool | None = None,
    step_status: Mapping[str, str] | None = None,
    include_references: bool = True,
) -> ParsedPipelineReport:
    """入口函数：日志发现 → 解析 → 汇总 → 终端打印 → 报告写盘 → 返回结构化报告。

    0.6.1 起只保留这一套签名：0.4/0.5 的 ``tex_engine/tex_output/bibtex_output/
    biber_output/other_engine_outputs/quiet`` 旧位置参数与 ``write_report`` 旧名
    已删除，调用方需统一用 ``steps`` + ``captured_outputs`` + ``write_report_file``。

    0.6.5 起参数优先级固定为：**显式参数 > ``options`` > ``project_config`` > 默认值**。
    ``project_config`` 仅为兼容旧调用保留，非空时发出 ``DeprecationWarning``；
    ``ignore_specs`` 走与 CLI ``[[ignore]]`` 相同的 ``apply_ignore`` 语义，
    ``ignore_patterns`` 仍作为纯文本正则的快捷方式保留。

    ``summary_max_entries`` 默认每个「等级 × 类别」组只打印 20 条，避免库调用
    一份大日志时刷屏；显式传 ``None`` 可恢复全量输出。``summary_width`` 用于
    按调用方控制台宽度覆盖默认 74 列版式。``show_hints`` / ``show_info`` 默认
    ``False``，需要与 CLI 相同的建议/提示级展示时显式打开；``print_terminal=False``
    可关闭终端摘要，只返回报告。``include_references=False`` 跳过 aux/bcf 引用
    跟踪与状态回写，只保留编译诊断，适合 PyTeXMK 的每次构建快速路径。
    """
    if captured_outputs is None:
        captured_outputs = {}

    opts = options or PipelineOptions()
    config_values = _project_config_values(project_config)

    effective_language = language if language is not None else opts.language
    if effective_language is None:
        effective_language = config_values.get("lang")

    effective_width = summary_width if summary_width is not None else opts.summary_width
    if effective_width is None:
        effective_width = config_values.get("width")

    # ``20`` 是历史默认值，但不能拿它当“未显式指定”的哨兵：调用方显式传 20
    # 时同样必须压过 options/config。用私有哨兵区分“省略参数”和“显式 None”。
    if summary_max_entries is _UNSET:
        if opts.summary_max_entries is not None:
            effective_max_entries = opts.summary_max_entries
        else:
            effective_max_entries = config_values.get("summary_max_entries", 20)
    else:
        effective_max_entries = summary_max_entries

    effective_show_hints = show_hints if show_hints is not None else opts.show_hints
    if effective_show_hints is None:
        effective_show_hints = bool(config_values.get("show_hints", False))
    effective_show_info = show_info if show_info is not None else opts.show_info
    if effective_show_info is None:
        effective_show_info = bool(config_values.get("show_info", False))

    effective_translate = (
        ref_tracker_translate_fn
        if ref_tracker_translate_fn is not None
        else (opts.ref_translate_fn or config_values.get("ref_translate_fn"))
    )

    if ignore_specs is not None:
        effective_specs = _coerce_ignore_specs(ignore_specs)
    elif opts.ignore_specs is not None:
        effective_specs = _coerce_ignore_specs(opts.ignore_specs)
    elif ignore_patterns:
        # 显式旧参数也优先于 project_config；Config.ignore 的空默认值
        # 不应再让这里静默失效。
        effective_specs = _specs_from_ignore_patterns(ignore_patterns)
    elif config_values.get("ignore"):
        effective_specs = _coerce_ignore_specs(config_values["ignore"])
    else:
        effective_specs = []

    if jobname is None and auxdir is not None:
        jobname = _infer_jobname(auxdir, root_file)

    # 只有 auxdir 缺失时才需要临时目录；auxdir 已给但 jobname 推断失败时
    # 直接用占位 jobname，不能把调用方的 auxdir 换成临时目录。
    if auxdir is None:
        import tempfile

        _td: Path | None = Path(tempfile.mkdtemp(prefix="pytexlogs_aux_"))
        auxdir = str(_td)
    else:
        _td = None
    if jobname is None:
        jobname = "pytexlogs_default_job"

    try:
        effective_pytexmk_version = pytexmk_version or "unknown"
        if steps is None:
            # 按实际存在的日志文件规划，避免同一份 .blg/.ilg/.log 被多个 parser 重复消费；
            # captured_outputs 的 key 也必须进入步骤，否则 biber 等纯文本输出会被静默忽略。
            steps = _append_captured_steps(plan_default_steps(jobname, auxdir), captured_outputs)
        if print_terminal is None:
            print_terminal = True
        return _run_pipeline_impl(
            jobname=jobname,
            auxdir=auxdir,
            steps=steps,
            captured_outputs=captured_outputs,
            ignore_patterns=list(ignore_patterns or []),
            ignore_specs=effective_specs,
            root_file=root_file,
            write_report_file=write_report_file,
            report_path=report_path,
            print_terminal=print_terminal,
            ref_tracker_translate_fn=effective_translate,
            pytexmk_version=effective_pytexmk_version,
            text_len_fn=text_len_fn,
            language=effective_language,
            summary_max_entries=effective_max_entries,
            summary_width=effective_width,
            show_hints=bool(effective_show_hints),
            show_info=bool(effective_show_info),
            step_status=step_status,
            ephemeral_auxdir=_td is not None,
            include_references=include_references,
        )
    finally:
        if _td is not None:
            import shutil as _sh

            _sh.rmtree(_td, ignore_errors=True)


def _entry_to_report(entry: Any, tool_name: str = "") -> ReportEntry:
    """把运行时条目对象统一转成报告条目（保留给旧调用/测试的兼容入口）。"""
    if isinstance(entry, ReportEntry):
        return entry
    report = ReportEntry.from_log_entry(entry)
    if report.rule_id is None:
        from ..hints import rule_id_for_entry_text

        report.rule_id = rule_id_for_entry_text(
            report.text,
            report.error_pos_text or "",
            tool_name,
        )
    return report


@dataclass(slots=True)
class _ParseStageResult:
    tool_reports: list[ToolResultReport]
    skipped_steps: list[str]
    skipped_reasons: dict[str, str]
    errored_steps: list[str]
    duration_ms: int
    build_outcome: str = "unknown"
    build_outcome_detail: str = ""
    parse_failures: list[ParseFailure] = field(default_factory=list)


@dataclass(slots=True)
class _IgnoreStageResult:
    tool_reports: list[ToolResultReport]
    severity_counts: dict[str, dict[str, int]]
    config_ignored: ConfigIgnoredReport


_BUILD_OUTCOME_RANK: dict[str, int] = {
    "unknown": 0,
    "ok": 1,
    "no_output": 2,
    "truncated": 3,
    "fatal": 4,
}


def aggregate_build_outcome(tool_reports: list[ToolResultReport]) -> str:
    """多 compile 结果取最严重者：fatal > truncated > no_output > ok > unknown。"""
    worst = "unknown"
    for report in tool_reports:
        value = report.stats.get("build_outcome")
        if not isinstance(value, str):
            continue
        if _BUILD_OUTCOME_RANK.get(value, 0) > _BUILD_OUTCOME_RANK[worst]:
            worst = value
    return worst


def aggregate_build_outcome_detail(tool_reports: list[ToolResultReport]) -> str:
    """取最严重 build outcome 对应的原始证据；同等级取首个非空证据。"""
    worst = "unknown"
    detail = ""
    for report in tool_reports:
        value = report.stats.get("build_outcome")
        if not isinstance(value, str):
            continue
        report_detail = report.stats.get("build_outcome_detail")
        report_detail = report_detail if isinstance(report_detail, str) else ""
        rank = _BUILD_OUTCOME_RANK.get(value, 0)
        worst_rank = _BUILD_OUTCOME_RANK.get(worst, 0)
        if rank > worst_rank:
            worst = value
            detail = report_detail
        elif rank == worst_rank and not detail and report_detail:
            detail = report_detail
    return detail


def _parse_stage(
    manager: LogParserManager,
    jobname: str,
    auxdir_path: Path,
    steps: list[str],
    captured_outputs: dict[str, str],
    root_file: str | None,
) -> _ParseStageResult:
    """发现并解析全部 step；失败只记录原因，不中断同批其它 step。"""
    t0 = time.perf_counter()
    skipped_steps: list[str] = []
    skipped_reasons: dict[str, str] = {}
    errored_steps: list[str] = []
    parse_failures: list[ParseFailure] = []
    tool_reports: list[ToolResultReport] = []

    for outcome in manager.iter_steps(
        jobname,
        auxdir_path,
        steps,
        captured_outputs,
        root_file=root_file,
        dedupe_by_parser=False,
        captured_source_prefix=None,
    ):
        spec = outcome.spec
        if spec is None:
            skipped_steps.append(outcome.step)
            skipped_reasons[outcome.step] = outcome.skipped_reason or "unregistered"
            continue
        if outcome.error is None and outcome.skipped:
            skipped_steps.append(outcome.step)
            skipped_reasons[outcome.step] = outcome.skipped_reason or "skipped"
            continue

        parse_exception: dict[str, str] | None = None
        if outcome.error is not None:
            if outcome.step not in errored_steps:
                errored_steps.append(outcome.step)
            parse_exception = {
                "type": type(outcome.error).__name__,
                "message": str(outcome.error),
            }
            parse_failures.append(
                ParseFailure(
                    step=outcome.step,
                    error_type=parse_exception["type"],
                    message=parse_exception["message"],
                    log_file=str(outcome.log_path) if outcome.log_path else "",
                )
            )

        parsed = outcome.parsed
        entries = list(parsed.entries) if isinstance(parsed, ParsedLog) else []
        report_entries = [_entry_to_report(entry, outcome.step) for entry in entries]

        stats: dict[str, Any] = {}
        if isinstance(parsed, ParsedLog) and isinstance(parsed.stats, dict):
            stats.update(parsed.stats)
        recompute_stats(report_entries, stats)

        tool_reports.append(
            ToolResultReport(
                tool_name=outcome.step,
                category=spec.category,
                importance=spec.importance,
                source_path=str(outcome.log_path) if outcome.log_path else None,
                entries=report_entries,
                stats=stats,
                parse_exception=parse_exception,
            )
        )

    return _ParseStageResult(
        tool_reports=tool_reports,
        skipped_steps=skipped_steps,
        skipped_reasons=skipped_reasons,
        errored_steps=errored_steps,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        build_outcome=aggregate_build_outcome(tool_reports),
        build_outcome_detail=aggregate_build_outcome_detail(tool_reports),
        parse_failures=parse_failures,
    )


def _track_references(
    auxdir_path: Path,
    jobname: str,
    translate_fn: Callable[[str], str] | None,
) -> tuple[ReferencesReport, int]:
    """读取 aux/bcf、与状态缓存做 diff；任何异常都降级为空报告。"""
    start = time.perf_counter()
    aux_path = auxdir_path / f"{jobname}.aux"
    bcf_path = auxdir_path / f"{jobname}.bcf"
    ref_aux_file = str(aux_path) if aux_path.is_file() else ""
    ref_bcf_file = str(bcf_path) if bcf_path.is_file() else ""
    try:
        tracker = RefChangeTracker(auxdir_path, jobname, translate_fn=translate_fn)
        mode = tracker.detect_mode()
        if mode == "unknown":
            # 无 aux/bcf：既不能 diff（旧键会被误判为 removed），也不能回写
            # （否则旧缓存被清空）；报告侧保持空键集。
            ref_report = ReferencesReport(
                mode=mode,
                aux_file=ref_aux_file,
                bcf_file=ref_bcf_file,
            )
        else:
            raw_keys, key_counts = tracker.extract_current_with_counts(mode)
            old_keys = tracker.load_cache()
            diff = tracker.diff(raw_keys, old_keys)
            current_keys = sorted(set(raw_keys))
            ref_report = ReferencesReport(
                current_keys=current_keys,
                added=sorted(diff.get("added", set())),
                removed=sorted(diff.get("removed", set())),
                unchanged=sorted(diff.get("unchanged", set())),
                key_counts=key_counts,
                top_cited=[{"key": k, "count": c} for k, c in Counter(key_counts).most_common(10)],
                mode=mode,
                aux_file=ref_aux_file,
                bcf_file=ref_bcf_file,
                summary=tracker.format_report(diff, len(current_keys)),
            )
            # 只有确实检测到 aux/bcf 引用源文件才回写缓存。
            try:
                tracker.save_cache(current_keys, key_counts=key_counts)
            except Exception as exc:
                logger.debug("保存参考文献缓存失败（不影响主流程）: %s", exc)
    except Exception as exc:
        logger.warning("reference tracking failed: %s", exc, exc_info=True)
        ref_report = ReferencesReport()
    return ref_report, int((time.perf_counter() - start) * 1000)


def _apply_ignore_stage(
    tool_reports: list[ToolResultReport],
    ignore_specs: list[Any],
    ignore_patterns: list[str],
    language: str | None,
) -> _IgnoreStageResult:
    """按与 CLI ``[[ignore]]`` 相同的语义过滤条目并重算统计。"""
    severity_counts = _build_severity_counts(tool_reports)
    config_ignored = ConfigIgnoredReport(
        ignore_patterns=list(ignore_patterns),
        suppressed_entries=[],
        original_severity_counts={},
    )
    if not ignore_specs:
        return _IgnoreStageResult(tool_reports, severity_counts, config_ignored)

    original_severity_counts = deepcopy(severity_counts)
    original_reports = list(tool_reports)
    filtered_reports, _ignore_counts = apply_ignore(
        tool_reports,
        ignore_specs,
        language=language or "zh",
        collect_counts=False,
    )
    suppressed_entries: list[ReportEntry] = []
    for before, after in zip(original_reports, filtered_reports, strict=True):
        kept_ids = {id(entry) for entry in after.entries}
        suppressed_entries.extend(entry for entry in before.entries if id(entry) not in kept_ids)
    return _IgnoreStageResult(
        tool_reports=filtered_reports,
        severity_counts=_build_severity_counts(filtered_reports),
        config_ignored=ConfigIgnoredReport(
            ignore_patterns=list(ignore_patterns),
            suppressed_entries=suppressed_entries,
            original_severity_counts=original_severity_counts,
        ),
    )


def _render_summary_stage(
    tool_reports: list[ToolResultReport],
    ref_report: ReferencesReport,
    *,
    jobname: str,
    root_file: str | None,
    text_len_fn: Callable[[str], int] | None,
    language: str | None,
    summary_max_entries: int | None,
    summary_width: int | None,
    show_hints: bool,
    show_info: bool,
) -> int:
    """渲染终端摘要并返回耗时（毫秒）；只由 ``run_pipeline`` 调用。"""
    from ..display.printer import print_report_summary

    # 内部占位 jobname 只用于临时 auxdir，不能泄漏到 hint。
    hint_jobname = None if jobname == "pytexlogs_default_job" else jobname
    start = time.perf_counter()
    print_report_summary(
        tool_reports,
        use_logger=False,
        non_quiet=True,
        show_info=show_info,
        ref_change_report=None,
        ref_added_keys=ref_report.added,
        ref_removed_keys=ref_report.removed,
        ref_total=len(ref_report.current_keys),
        ref_unchanged=len(ref_report.unchanged),
        ref_key_counts=ref_report.key_counts,
        text_len_fn=text_len_fn,
        language=language,
        max_entries=summary_max_entries,
        show_hints=show_hints,
        jobname=hint_jobname,
        root_file=root_file,
        width=summary_width,
    )
    return int((time.perf_counter() - start) * 1000)


def _write_report_stage(
    report: ParsedPipelineReport,
    *,
    auxdir_path: Path,
    jobname: str,
    report_path: str | Path | None,
    ephemeral_auxdir: bool,
) -> None:
    """写报告文件；结果记录在公开的 ``report.report_write``，不影响主流程。"""
    from .report import _write_report_impl

    # 内部临时 auxdir 在 finally 会被删除，默认报告不能落在那里。
    report_dir = Path.cwd() if ephemeral_auxdir else auxdir_path
    default_report_path = report_dir / f"{jobname}.pytexmk-report.json"
    actual_path = Path(report_path) if report_path else default_report_path
    result = ReportWriteResult(attempted=True)
    write_error: str | None = None
    try:
        result_path, write_error = _write_report_impl(report, actual_path)
    except Exception as exc:  # 报告写盘失败不能影响编译主流程
        logger.warning("report write failed: %s", actual_path, exc_info=True)
        result_path = None
        write_error = f"{type(exc).__name__}: {exc}"
    if result_path is not None:
        result.path = str(result_path)
    elif write_error:
        result.error = write_error
    report.report_write = result


def _run_pipeline_impl(
    jobname: str,
    auxdir: str | Path,
    steps: list[str],
    captured_outputs: dict[str, str],
    ignore_patterns: list[str] | None,
    ignore_specs: Sequence[Any] | None,
    root_file: str | None,
    write_report_file: bool,
    report_path: str | Path | None,
    print_terminal: bool,
    ref_tracker_translate_fn: Callable[[str], str] | None,
    pytexmk_version: str,
    text_len_fn: Callable[[str], int] | None,
    language: str | None = None,
    summary_max_entries: int | None = None,
    summary_width: int | None = None,
    show_hints: bool = False,
    show_info: bool = False,
    ephemeral_auxdir: bool = False,
    step_status: Mapping[str, str] | None = None,
    include_references: bool = True,
) -> ParsedPipelineReport:
    """流水线编排：解析 → 引用跟踪 → 忽略过滤 → 报告 → 渲染/写盘。"""
    auxdir_path = Path(auxdir)
    auxdir_path.mkdir(parents=True, exist_ok=True)

    captured_outputs = captured_outputs or {}
    ignore_patterns = ignore_patterns or []
    ignore_specs = list(ignore_specs or [])

    parse_result = _parse_stage(
        LogParserManager(),
        jobname,
        auxdir_path,
        steps,
        captured_outputs,
        root_file,
    )

    status_map = {str(name): str(status) for name, status in (step_status or {}).items()}
    failed_steps = [name for name, status in status_map.items() if status not in ("ok", "skipped")]
    tool_reports = list(parse_result.tool_reports)
    reported_tools = {report.tool_name for report in tool_reports}
    # 条目文本会进 JSON/SARIF 载荷：按调用方语言出中/英，rule_id 保持稳定。
    _lang = (language or "zh").lower()
    for name in failed_steps:
        if name in reported_tools:
            continue
        # 工具退出码非零但没有留下可解析日志：必须显式记一条 error，
        # 否则整条流水线看起来“0 error”，CI 会放过真实失败。
        tool_reports.append(
            ToolResultReport(
                tool_name=name,
                category="unknown",
                importance="high",
                entries=[
                    ReportEntry(
                        level="error",
                        file="",
                        line=1,
                        text=(
                            f"Tool {name} failed (non-zero exit code and no parseable log)"
                            if _lang == "en"
                            else f"工具 {name} 执行失败（退出码非零，且没有可解析日志）"
                        ),
                        rule_id="tool_failed",
                    )
                ],
                stats={"tool_failed": True},
            )
        )

    pipeline_meta = PipelineMeta(
        total_steps=len(steps),
        attempted_steps=len(steps) - len(parse_result.skipped_steps),
        skipped_steps=parse_result.skipped_steps,
        duration_ms=parse_result.duration_ms,
        parse_ms=parse_result.duration_ms,
        skipped_reasons=parse_result.skipped_reasons,
        errored_steps=parse_result.errored_steps,
        outcome=parse_result.build_outcome,
        outcome_detail=parse_result.build_outcome_detail,
        step_status=status_map,
        failed_steps=failed_steps,
        parse_failures=parse_result.parse_failures,
    )
    primary_log = auxdir_path / f"{jobname}.log"
    log_file = ""
    log_available = False
    try:
        if primary_log.is_file() and primary_log.stat().st_size > 0:
            log_available = True
            log_file = str(primary_log)
    except OSError:
        pass
    if not log_available and any(str(value).strip() for value in captured_outputs.values()):
        log_available = True
    pipeline_meta.log_available = log_available
    pipeline_meta.log_file = log_file
    pipeline_meta.diagnostics_complete = log_available and not parse_result.parse_failures
    usable_fls = find_usable_fls(auxdir_path, jobname)
    if usable_fls is not None:
        pipeline_meta.fls_file = str(usable_fls)
        fls_report = inspect_fls(usable_fls)
        pipeline_meta.fls_missing_inputs = fls_report.missing_inputs
        pipeline_meta.fls_missing_outputs = fls_report.missing_outputs

    if include_references:
        ref_report, refs_ms = _track_references(auxdir_path, jobname, ref_tracker_translate_fn)
        pipeline_meta.refs_ms = refs_ms
        pipeline_meta.references_tracked = True
    else:
        ref_report = ReferencesReport()
        pipeline_meta.refs_ms = 0
        pipeline_meta.references_tracked = False

    ignore_result = _apply_ignore_stage(
        tool_reports,
        ignore_specs,
        list(ignore_patterns),
        language,
    )

    report = ParsedPipelineReport(
        schema_version=REPORT_SCHEMA_VERSION,
        generated_at=datetime.now(tz=UTC).isoformat(),
        pytexmk_version=pytexmk_version,
        jobname=jobname,
        root_file=root_file or "",
        auxdir=str(auxdir_path),
        pipeline=pipeline_meta,
        severity_counts=ignore_result.severity_counts,
        tool_results=ignore_result.tool_reports,
        references=ref_report,
        config_ignored=ignore_result.config_ignored,
        custom_fields={},
    )

    if print_terminal:
        pipeline_meta.render_ms = _render_summary_stage(
            ignore_result.tool_reports,
            ref_report,
            jobname=jobname,
            root_file=root_file,
            text_len_fn=text_len_fn,
            language=language,
            summary_max_entries=summary_max_entries,
            summary_width=summary_width,
            show_hints=show_hints,
            show_info=show_info,
        )

    if write_report_file:
        _write_report_stage(
            report,
            auxdir_path=auxdir_path,
            jobname=jobname,
            report_path=report_path,
            ephemeral_auxdir=ephemeral_auxdir,
        )

    return report
