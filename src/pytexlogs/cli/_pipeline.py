"""CLI 内部管线：收集输入、基线过滤、ignore 应用、severity 过滤。

本模块仍属 CLI 边界：可以打印、可以决定退出码；但领域判定（基线去重键、预算
评估、FLS 汇总、路径发现）委托给 core，不在此重复实现。
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core import paths as core_paths
from ..core.models import LogLevel, ToolResultReport
from .args import _SEVERITY_LEVEL
from .views import _msg

logger = logging.getLogger("pytexlogs.cli")

__all__ = ["CollectedResults", "Prepared", "collect_from_paths", "prepare"]


class _ReportWriteError(Exception):
    """写报告失败：由 CLI 路由转成退出码 2。"""


class _BaselineUnavailable(Exception):
    """基线缺失/不可用：由 CLI 路由转成退出码 2。"""


class CollectedResults(list[ToolResultReport]):
    """解析结果列表 + 收集到的缺失输入路径。

    保持 ``collect_from_paths(paths, args)`` 两参数签名不变：测试与下游可能
    monkeypatch 该函数，新增关键字参数会让它们直接 TypeError。
    """

    def __init__(self) -> None:
        super().__init__()
        self.missing: list[str] = []


def collect_from_paths(paths: Sequence[str], args: Any) -> CollectedResults:
    """从输入路径（文件/目录）收集解析结果。

    CLI 的规范类型是**报告模型**（``ToolResultReport``）：``run_pipeline`` 本来
    就产出它，单文件解析（``easy.parse_log_file``）再经内部折叠 helper 折进来。
    条目统一持有 ``LogEntry``，不再做模型折算拷贝。
    """
    from ..easy import parse_log_file as _parse_log_file

    all_results = CollectedResults()
    # 流水线与展示层只在这一步之后才需要；放到函数内，让 ``--help``
    # 这类不解析日志的命令省掉 engine 导入。
    from ..core.engine import run_pipeline

    for raw in paths or []:
        if raw == "-":
            from ..easy import parse_log_text
            from ..utils.encoding import decode_log_bytes

            data = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
            text = decode_log_bytes(data, source="<stdin>")
            if not text.strip():
                print(_msg("stdin_empty", getattr(args, "lang", None)), file=sys.stderr)
                continue
            root = str(args.root_file) if getattr(args, "root_file", None) else None
            parsed = parse_log_text(text, engine="pdflatex", root_file=root)
            parsed.source_path = "<stdin>"
            all_results.append(ToolResultReport._from_parsed_log(parsed))
            continue
        p = Path(raw)
        if p.is_dir():
            dirs = core_paths.iter_project_dirs(p) if getattr(args, "recursive", False) else [p]
            for d in dirs:
                jobname = getattr(args, "jobname", None) or (
                    args.root_file.stem if getattr(args, "root_file", None) else None
                )
                jobname_here = (
                    jobname
                    or core_paths.find_tex_in_dir(d)
                    or core_paths.find_jobname_from_logs(d)
                    or "pytexlogs_default"
                )
                # print_terminal=False：摘要由本 CLI 统一渲染，否则同一条警告会打印两遍
                results = run_pipeline(
                    jobname=jobname_here,
                    auxdir=str(d),
                    print_terminal=False,
                    root_file=str(args.root_file) if getattr(args, "root_file", None) else None,
                )
                for _result in results.tool_results:
                    # 多 job 归属：递归时所有目录的结果会 flatten 到同一列表，
                    # 每个结果必须自带 jobname/auxdir/outcome/fls，否则下游只能用
                    # 第一个路径冒充，且子 job 的构建结局会丢失。
                    _result.jobname = jobname_here
                    _result.auxdir = str(d)
                    _result.outcome = results.pipeline.outcome
                    _result.fls_file = results.pipeline.fls_file
                all_results.extend(results.tool_results)
                other_jobs = core_paths.other_job_logs(d, jobname_here)
                if other_jobs:
                    print(
                        _msg(
                            "other_jobs",
                            getattr(args, "lang", None),
                            dir=str(d),
                            jobs=", ".join(other_jobs),
                        ),
                        file=sys.stderr,
                    )
        elif p.is_file():
            root = str(args.root_file) if getattr(args, "root_file", None) else None
            parsed = _parse_log_file(p, root_file=root)
            result = ToolResultReport._from_parsed_log(parsed)
            result.jobname = p.stem
            result.auxdir = str(p.parent)
            all_results.append(result)
        else:
            all_results.missing.append(str(p))
            print(
                _msg("invalid_path", getattr(args, "lang", None), path=str(p)),
                file=sys.stderr,
            )
    return all_results


@dataclass
class Prepared:
    """收集到渲染之间的中间结果；``results`` 为 ignore 之后、severity 之前的口径。"""

    results: list[ToolResultReport]
    filtered: list[ToolResultReport]
    missing_inputs: list[str]
    fls_inputs: list[str]
    fls_outputs: list[str]
    collected_entries: int
    build_outcome: str
    parse_failures: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    has_displayable: bool = False


def prepare(args: Any, lang: str, raw_argv: Sequence[str]) -> Prepared:
    """跑「收集 → 回退 → 结局/FLS → 写报告 → 基线 → ignore → severity」管线。"""
    from ..core.engine import aggregate_build_outcome
    from ..core.fls import collect_fls_missing
    from ..core.report import assemble_report, filter_against_baseline
    from ..exporters.json import filter_by_level

    paths = getattr(args, "paths", []) or []
    results = collect_from_paths(paths, args)
    missing_inputs: list[str] = list(getattr(results, "missing", []))

    # 显式 stdin（``-``）为空时不能再回退扫描 cwd：否则会把“空管道”
    # 静默变成“解析当前目录”，甚至用 cwd 的错误覆盖 stdin 的退出码。
    if not results and "-" not in paths:
        cwd = Path.cwd()
        # 纯日志目录（如 Build/ 只有 main.log）同样值得回退；回退必须
        # 明示，否则路径写错时用户不知道解析的其实是当前目录。
        if core_paths.find_tex_in_dir(cwd) or core_paths.find_jobname_from_logs(cwd):
            print(_msg("cwd_fallback", lang, cwd=str(cwd)), file=sys.stderr)
            results = collect_from_paths([str(cwd)], args)

    # 构建结局与“过滤前条目数”必须在 baseline/severity/ignore 之前取：
    # 它们是构建事实，不应随展示过滤而变化。
    build_outcome = aggregate_build_outcome(results)
    collected_entries = sum(len(r.entries) for r in results)
    fls_inputs, fls_outputs = collect_fls_missing(results)

    write_report_path = getattr(args, "write_report", None)
    if write_report_path is not None:
        from ..core.report import _write_report_impl

        jobname, root_file, auxdir = core_paths.derive_locations(
            paths,
            explicit_jobname=getattr(args, "jobname", None),
            explicit_root=str(args.root_file) if getattr(args, "root_file", None) else None,
        )
        written, write_error = _write_report_impl(
            assemble_report(
                results,
                jobname=jobname,
                root_file=root_file,
                auxdir=auxdir,
                outcome=build_outcome,
                source="cli --write-report",
            ),
            write_report_path,
        )
        if written is None:
            print(_msg("report_write_failed", lang, msg=write_error or "unknown error"), file=sys.stderr)
            raise _ReportWriteError

    baseline = getattr(args, "baseline", None)
    if baseline:
        if not Path(baseline).exists():
            # 早退而不是让 FileNotFoundError 冒到顶层：后者会打出“CLI 异常”
            # 与堆栈，用户看不到真正的原因（路径写错还是没导出过）。
            print(_msg("baseline_missing", lang, path=str(baseline)), file=sys.stderr)
            raise _BaselineUnavailable
        try:
            results = filter_against_baseline(results, Path(baseline))
        except (ValueError, TypeError) as exc:
            # TypeError 来自顶层不是 JSON object（数组/标量）；与格式错误一样
            # 走可读用法错误，不冒到顶层通用处理器打印堆栈。
            logger.debug("baseline 不可用: %s", exc)
            print(_msg("baseline_invalid", lang, path=str(baseline)), file=sys.stderr)
            raise _BaselineUnavailable from exc

    ignore_rules = getattr(args, "ignore_rules", ())
    ignore_counts: list[int] = []
    if ignore_rules:
        from ..core.ignore import apply_ignore

        results, ignore_counts = apply_ignore(
            results,
            ignore_rules,
            language=lang,
            collect_counts=bool(getattr(args, "show_ignored", False)),
        )
    if getattr(args, "show_ignored", False):
        from ._adapters import print_ignored

        print_ignored(ignore_counts, lang)

    severity = getattr(args, "severity", "error+warning")
    min_level = _SEVERITY_LEVEL.get(severity, LogLevel.WARNING)
    # 被 --severity / --baseline 过滤到空的解析结果不再占一行统计：
    # 否则摘要会打印 "By category: compile=1" 却一条条目都没有，看着像解析成功。
    # 但解析失败（parse_exception 非空、entries 为空）必须保留：它是用户与 CI
    # 唯一能看到解析器崩溃的信号，不能因为“没有条目”被静默丢弃。
    filtered = [r for r in filter_by_level(results, min_level) if r.entries or r.parse_exception]
    parse_failures: list[tuple[str, dict[str, str]]] = []
    for _result in filtered:
        if _result.parse_exception:
            parse_failures.append((_result.tool_name or "unknown", _result.parse_exception))
    has_displayable = any(r.entries for r in filtered)

    return Prepared(
        results=list(results),
        filtered=filtered,
        missing_inputs=missing_inputs,
        fls_inputs=fls_inputs,
        fls_outputs=fls_outputs,
        collected_entries=collected_entries,
        build_outcome=build_outcome,
        parse_failures=parse_failures,
        has_displayable=has_displayable,
    )
