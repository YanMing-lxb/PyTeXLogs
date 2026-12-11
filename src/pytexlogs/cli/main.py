"""CLI 主入口：解析参数、调度子命令、输出结果。

0.5.0 的修正：
- 目录模式不再触发 ``run_pipeline`` 自带摘要，避免同一条警告打印 2~3 遍；
- ``--severity`` 同时作用于 text/json/csv/sarif（此前只有文本生效）；
- ``--baseline`` 只输出“本次新增/恶化”的条目，适合写作期盯回归；
- ``--fail-on`` 让 CI 能在出现 warning 时也失败。
"""

import dataclasses
import io
import json as _json
import locale
import logging
import os
import subprocess
import sys
import warnings as _w
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ..core.models import (
    LogLevel,
    ParsedPipelineReport,
    ParseFailure,
    PipelineMeta,
    ToolResultReport,
)
from ..core.stats import recompute_stats
from ..exporters.json_exporter import filter_by_level
from ..version import __version__
from .args import (
    _SEVERITY_LEVEL,
    _apply_editor_template,
    _detect_editor,
    _flatten_entries,
    _normalize_argv,
    build_parser,
)

__all__ = ["main"]

logger = logging.getLogger("pytexlogs.cli")

#: CLI 面向用户的提示文案（中英双语；`--lang en` 下不应再冒出中文）。
_MSG: dict[str, dict[str, str]] = {
    "zh": {
        "explain_empty": "请给出一段日志文本，例如：pytexlogs explain 'Missing character'",
        "explain_none": "没有匹配到内置建议；可先用 `pytexlogs <log>` 查看条目上下文。",
        "no_results": "（无解析结果。请传入 .log / .blg 或 aux 目录）",
        "no_new_entries": "（没有新增条目：--baseline/--severity 过滤后为空）",
        "clean": "（解析完成：没有 error/warning）",
        "build_outcome": "（构建结局：{detail}）",
        "stdin_empty": "warning: stdin 为空，已跳过",
        "stdin_repeated": "错误：`-` 只能出现一次（stdin 只能读一遍）",
        "invalid_path": "warning: {path} 不是文件也不是目录，跳过",
        "cwd_fallback": "未提供有效输入，已回退扫描当前目录：{cwd}",
        "other_jobs": "warning: {dir} 中还有未解析的日志：{jobs}（可用 --jobname 指定其它 job）",
        "open_skip_no_file": "warning: {n} 条 ERROR 缺少文件信息，已跳过编辑器跳转",
        "top_boxes_hint": "提示：--top-boxes 需要 --severity info 或 all；当前 severity 已滤掉排版提示，排行将为空",
        "missing_input_summary": "（缺失输入 {n} 个：{paths}）",
        "job_header": "任务 {job} · {auxdir} · 构建结局 {outcome}{fls}",
        "fls_missing": "（.fls 缺失：输入 {inputs} 个 / 输出 {outputs} 个；{fls}）",
        "parse_failures_header": "=== 解析失败 ===",
        "parse_failures_only": "存在解析失败，见上方解析失败列表",
        "parse_failure_warning": "warning: {tool} 解析失败: {type}: {msg}",
        "baseline_missing": "基线报告不存在：{path}（先用 --write-report 导出一次 JSON 报告）",
        "baseline_invalid": "基线报告格式不可用：{path}（需要 tool_results 或 results 数组）",
        "baseline_degraded": "提示：{path} 是 export 列表格式（没有 rule_id），只能按文本匹配比对；要按规则比对请用 --write-report 生成的完整报告",
        "report_write_failed": "报告写入失败：{msg}",
        "config_error": "配置错误：{msg}",
        "ignored_summary": "ignore 过滤：{n} 条",
        "ignored_detail": "规则 {index}: {count}",
        "ignored_wrap": "（{detail}）",
        "invalid_argument": "参数错误：{msg}",
        "max_entries_negative": "--max-entries 必须是非负整数（0 表示不限制）",
        "budget_warnings_negative": "--max-warnings 必须是非负整数",
        "budget_warnings": "WARNING {count} 条超过预算 {limit}",
        "budget_non_error_negative": "--max-non-error 必须是非负整数",
        "budget_non_error": "非 ERROR 条目 {count} 条超过预算 {limit}",
        "budget_rule": "规则 {rule} 命中 {count} 条，超过预算 {limit}",
        "budget_spec": "--max-rule 需要 RULE=N 形式，收到 {spec}",
        "budget_limit_int": "--max-rule {rule} 的上限必须是整数",
        "budget_limit_negative": "--max-rule {rule} 的上限必须是非负整数",
        "cli_error": "pytexlogs 执行失败：{type}: {msg}（设置 PYTEXLOGS_DEBUG=1 可查看堆栈）",
        "summary_title": "PyTeXLogs 摘要",
        "n_entries": "{n} 条",
        "n_errors": "{n} 个错误",
        "n_warnings": "{n} 个警告",
        "n_hints": "{n} 个提示",
        "by_category": "按类别",
        "by_parser": "按解析器",
        "colon": "：",
    },
    "en": {
        "explain_empty": "Provide a log snippet, e.g. pytexlogs explain 'Missing character'",
        "explain_none": "No built-in hint matched; run `pytexlogs <log>` to inspect entry context first.",
        "no_results": "(no parse result: pass a .log / .blg file or an aux directory)",
        "no_new_entries": "(no new entries: everything was filtered out by --baseline/--severity)",
        "clean": "(parse complete: no errors or warnings)",
        "build_outcome": "(build outcome: {detail})",
        "stdin_empty": "warning: empty stdin, skipped",
        "stdin_repeated": "error: `-` may appear only once (stdin can be read only once)",
        "invalid_path": "warning: {path} is neither a file nor a directory, skipped",
        "cwd_fallback": "no valid input given; falling back to the current directory: {cwd}",
        "other_jobs": "warning: {dir} has unparsed logs from other jobs: {jobs} (use --jobname to select another job)",
        "open_skip_no_file": "warning: {n} ERROR entries have no file info; editor jump skipped",
        "top_boxes_hint": "note: --top-boxes needs --severity info or all; the current severity filters out typesetting entries, so the ranking will be empty",
        "missing_input_summary": "(missing inputs: {n}; {paths})",
        "job_header": "Job {job} · {auxdir} · outcome {outcome}{fls}",
        "fls_missing": "(.fls missing: {inputs} inputs / {outputs} outputs; {fls})",
        "parse_failures_header": "=== Parse Failures ===",
        "parse_failures_only": "Parse failures occurred; see the parse failures list above",
        "parse_failure_warning": "warning: failed to parse {tool}: {type}: {msg}",
        "baseline_missing": "Baseline report not found: {path} (export a JSON report with --write-report first)",
        "baseline_invalid": "Baseline report format is unsupported: {path} (needs tool_results or a results array)",
        "baseline_degraded": "note: {path} is an export list without rule_id, so entries can only be compared by text; use the full report from --write-report to compare by rule",
        "report_write_failed": "failed to write report: {msg}",
        "config_error": "config error: {msg}",
        "ignored_summary": "ignored by config: {n} entries",
        "ignored_detail": "rule {index}: {count}",
        "ignored_wrap": " ({detail})",
        "invalid_argument": "invalid argument: {msg}",
        "max_entries_negative": "--max-entries must be a non-negative integer (0 = unlimited)",
        "budget_warnings_negative": "--max-warnings must be a non-negative integer",
        "budget_warnings": "{count} WARNING entries exceed the budget of {limit}",
        "budget_non_error_negative": "--max-non-error must be a non-negative integer",
        "budget_non_error": "{count} non-ERROR entries exceed the budget of {limit}",
        "budget_rule": "rule {rule} matched {count} entries, exceeding the budget of {limit}",
        "budget_spec": "--max-rule expects RULE=N, got {spec}",
        "budget_limit_int": "--max-rule {rule} limit must be an integer",
        "budget_limit_negative": "--max-rule {rule} limit must be a non-negative integer",
        "cli_error": "pytexlogs failed: {type}: {msg} (set PYTEXLOGS_DEBUG=1 for a traceback)",
        "summary_title": "PyTeXLogs",
        "n_entries": "{n} entries",
        "n_errors": "{n} errors",
        "n_warnings": "{n} warnings",
        "n_hints": "{n} hints",
        "by_category": "By category",
        "by_parser": "By parser",
        "colon": ": ",
    },
}


def _msg(key: str, lang: str | None = None, **fields: str) -> str:
    """取本地化提示文案；未知语言回退中文。"""
    table = _MSG.get((lang or "zh").lower(), _MSG["zh"])
    return table[key].format(**fields)


#: 构建结局的人话解释（仅异常结局需要展示；ok/unknown 不打扰用户）。
_BUILD_OUTCOME_LABELS: dict[str, str] = {
    "zh": {
        "fatal": "构建失败，出现致命错误，未完成输出",
        "truncated": "日志不完整，构建可能被中止（未看到 Transcript written）",
        "no_output": "未产出任何页面（No pages of output）",
    },
    "en": {
        "fatal": "build failed with a fatal error, no output produced",
        "truncated": "incomplete log, the build was probably aborted (no Transcript written)",
        "no_output": "no pages of output",
    },
}


def _outcome_label(outcome: str, lang: str | None) -> str:
    """把 outcome 转成可读文案；未知语言/未知结局返回空串。"""
    return _BUILD_OUTCOME_LABELS.get((lang or "zh").lower(), _BUILD_OUTCOME_LABELS["zh"]).get(outcome, "")


def _warn_parse_failures(failures: Sequence[tuple[str, dict[str, str]]], lang: str) -> None:
    """CSV/SARIF 没有条目行可承载失败信息，改写 stderr，保证 stdout 载荷干净。"""
    for tool, exc in failures:
        print(
            _msg(
                "parse_failure_warning",
                lang,
                tool=tool,
                type=exc.get("type") or "Error",
                msg=exc.get("message") or "",
            ),
            file=sys.stderr,
        )


def _configure_logging() -> None:
    """CLI 入口配置一次 stderr 日志，保证异常至少有可见输出。

    handler 必须挂在 ``pytexlogs`` 根 logger 上：引擎/解析器用
    ``pytexlogs.core.*`` / ``pytexlogs.parsers.*``，挂在 ``pytexlogs.cli`` 上再
    ``propagate=False`` 会让它们的 debug/info 永远继承到 root 的 WARNING。
    """
    root = logging.getLogger("pytexlogs")
    level = logging.DEBUG if os.environ.get("PYTEXLOGS_DEBUG") else logging.WARNING
    if root.handlers:
        root.setLevel(level)
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


def _stdout_is_tty() -> bool:
    """安全判断 stdout 是否为终端；异常流对象按非 TTY 处理。"""
    try:
        return bool(sys.stdout.isatty())
    except AttributeError, ValueError:  # pragma: no cover - 异常流对象
        return False


def _rich_available() -> bool:
    """rich 仍是可选依赖；不可用时 CLI 必须无条件回落纯文本。"""
    try:
        import rich.console  # noqa: F401
    except Exception:
        return False
    return True


def _should_use_color(mode: str | None, fmt: str, output: Path | None) -> bool:
    """按 --color / NO_COLOR / FORCE_COLOR / TTY 决定文本摘要是否着色。

    - 非 text 格式与 --output 永远 plain（机器格式/落盘不能混 ANSI）。
    - always 优先于 NO_COLOR；auto 才看 NO_COLOR 与 TTY。
    - rich 缺失时即使 always 也回落 plain。
    """
    if fmt != "text" or output is not None:
        return False
    mode = (mode or "auto").lower()
    if mode == "never" or mode not in ("auto", "always"):
        return False
    if not _rich_available():
        return False
    if mode == "always":
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR") not in (None, "", "0"):
        return True
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    return _stdout_is_tty()


def _print_colored_summary(
    header_lines: list[tuple[str, str]],
    parsed_logs: list[ToolResultReport],
    summary_kwargs: dict[str, Any],
    width: int,
    *,
    force: bool,
    job_sections: list[tuple[str, str, list[ToolResultReport]]] | None = None,
) -> bool:
    """用 rich 直接渲染彩色摘要；成功返回 True，rich 不可用返回 False。

    CLI 的 plain 路径仍走 ``stream=StringIO``；这里只负责 TTY 显示，
    因此不返回字符串。``_RICH_CONSOLE`` 临时接管，结束后恢复，避免
    同进程多次调用（测试/嵌入式）互相污染。
    """
    try:
        from rich.console import Console
    except Exception:  # pragma: no cover - 可选依赖
        return False

    from ..display import printer as _printer

    old_console = getattr(_printer, "_RICH_CONSOLE", None)
    try:
        console = Console(
            highlight=False,
            markup=True,
            soft_wrap=False,
            width=width,
            force_terminal=True if force else None,
            color_system="truecolor" if force else None,
            no_color=False if force else None,
            # Windows Terminal 支持 ANSI；legacy_windows=True 会让 rich 剥掉
            # 所有样式，--color always 必须关闭它。
            legacy_windows=False,
        )
        _printer._RICH_CONSOLE = console
        for markup, _plain in header_lines:
            console.print(markup, width=width)
        console.print("")
        if job_sections:
            last = len(job_sections) - 1
            for index, (markup, _plain, reports) in enumerate(job_sections):
                if index:
                    console.print("")
                console.print(markup, width=width)
                section_kwargs = {**summary_kwargs, "show_footer": index == last}
                if reports:
                    section_kwargs["jobname"] = getattr(reports[0], "jobname", "") or section_kwargs.get("jobname")
                _printer.print_report_summary(reports, stream=None, **section_kwargs)
        else:
            _printer.print_report_summary(parsed_logs, stream=None, **summary_kwargs)
    finally:
        _printer._RICH_CONSOLE = old_console
    return True


def _job_sections(reports: list[ToolResultReport], lang: str) -> list[tuple[str, str, list[ToolResultReport]]]:
    """把多 job 结果按 ``(jobname, auxdir)`` 分组；单 job 返回空列表走旧渲染。"""
    groups: dict[tuple[str, str], list[ToolResultReport]] = {}
    for report in reports:
        key = (getattr(report, "jobname", "") or "", getattr(report, "auxdir", "") or "")
        groups.setdefault(key, []).append(report)
    if len(groups) < 2:
        return []

    from ..display.formatter import _markup_escape

    sections: list[tuple[str, str, list[ToolResultReport]]] = []
    for (jobname, auxdir), items in sorted(groups.items(), key=lambda item: item[0]):
        outcome = next(
            (item.outcome for item in items if getattr(item, "outcome", "") not in ("", "unknown")),
            "unknown",
        )
        fls_file = next((item.fls_file for item in items if getattr(item, "fls_file", "")), "")
        fls_field = f" · fls={Path(fls_file).name}" if fls_file else ""
        plain = _msg(
            "job_header",
            lang,
            job=jobname or "?",
            auxdir=auxdir or ".",
            outcome=outcome,
            fls=fls_field,
        )
        sections.append((f"[bold]{_markup_escape(plain)}[/]", plain, items))
    return sections


def _collect_fls_missing(results: Sequence[ToolResultReport]) -> tuple[list[str], list[str]]:
    """汇总各结果 ``.fls`` 的缺失 INPUT/OUTPUT；无 ``.fls`` 时返回空列表。"""
    from ..core.fls import inspect_fls

    inputs: set[str] = set()
    outputs: set[str] = set()
    seen: set[str] = set()
    for result in results:
        fls_file = getattr(result, "fls_file", "") or ""
        if not fls_file or fls_file in seen:
            continue
        seen.add(fls_file)
        report = inspect_fls(fls_file)
        inputs.update(report.missing_inputs)
        outputs.update(report.missing_outputs)
    return sorted(inputs), sorted(outputs)


def _iter_project_dirs(root: Path) -> list[Path]:
    """递归找出真正含日志/源码的目录，避免对空目录也跑一遍 pipeline。

    3.15 的 ``Path.walk`` 允许在遍历时裁剪 hidden 子目录，比先 ``rglob`` 出
    全部节点再过滤更直接；排序保持确定，避免不同文件系统返回顺序影响批量输出。
    """
    candidates: list[Path] = []
    for directory, dirnames, _files in root.walk():
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        if any(directory.glob("*.log")) or any(directory.glob("*.tex")):
            candidates.append(directory)
    return sorted(candidates, key=lambda p: (p != root, p.as_posix()))


class _CollectedResults(list[ToolResultReport]):
    """解析结果列表 + 收集到的缺失输入路径。

    保持 ``_collect_from_paths(paths, args)`` 的两参数签名不变：测试与
    下游可能 monkeypatch 该函数，新增关键字参数会让它们直接 TypeError。
    """

    def __init__(self) -> None:
        super().__init__()
        self.missing: list[str] = []


def _other_job_logs(d: Path, jobname: str) -> list[str]:
    """目录里不属于当前 jobname 的非空 ``.log`` 的 stem（排序、去重）。

    目录模式只消费 ``{jobname}.*``；同目录还有其它 job 的日志时必须让用户
    知道它们没有被解析，而不是静默消失。零字节占位日志不提示。
    """
    others: set[str] = set()
    for log in d.glob("*.log"):
        if not log.is_file() or log.stem == jobname:
            continue
        try:
            if log.stat().st_size > 0:
                others.add(log.stem)
        except OSError:
            continue
    return sorted(others)


def _collect_from_paths(paths: Sequence[str], args: Any) -> _CollectedResults:
    """从输入路径（文件/目录）收集解析结果。

    CLI 的规范类型是**报告模型**（``ToolResultReport``）：``run_pipeline`` 本来
    就产出它，单文件解析（``easy.parse_log_file``）再经
    ``ToolResultReport.from_parsed_log`` 折进来。0.5 在这里多绕了一层
    ``ToolResultReport → ToolResult → 再转回 dict``，同一份数据被抄了三遍。
    """
    from ..easy import parse_log_file as _parse_log_file

    all_results = _CollectedResults()
    # 流水线与展示层只在这一步之后才需要；放到函数内，让 ``--help`` /
    # ``--completion`` 这类不解析日志的命令省掉约 45 ms 的 engine 导入。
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
            all_results.append(ToolResultReport.from_parsed_log(parsed))
            continue
        p = Path(raw)
        if p.is_dir():
            dirs = _iter_project_dirs(p) if getattr(args, "recursive", False) else [p]
            for d in dirs:
                jobname = getattr(args, "jobname", None) or (
                    args.root_file.stem if getattr(args, "root_file", None) else None
                )
                jobname_here = jobname or _find_tex_in_dir(d) or _find_jobname_from_logs(d) or "pytexlogs_default"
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
                other_jobs = _other_job_logs(d, jobname_here)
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
            result = ToolResultReport.from_parsed_log(parsed)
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


def _subparser_for(parser: Any, name: str | None) -> Any:
    """按子命令名取回子 parser，用于把“多余参数”错误定位到出错层级。"""
    if not name:
        return None
    for action in getattr(parser, "_actions", ()):
        if getattr(action, "dest", None) == "subcmd":
            return getattr(action, "choices", {}).get(name)
    return None


def _report_from_results(
    results: Sequence[ToolResultReport],
    args: Any,
    outcome: str = "unknown",
) -> ParsedPipelineReport:
    """把 CLI 收集到的报告结果折成完整 ``ParsedPipelineReport``。

    ``--write-report`` 的职责是给下一次 ``--baseline`` 提供输入，因此只需要
    ``tool_results`` 完整；引用跟踪等流水线专属字段在单文件模式下本来就没有，
    这里明确标记为未跟踪，避免让报告消费者误以为执行过 aux 扫描。
    """
    paths = [Path(p) for p in (getattr(args, "paths", []) or []) if p and p != "-"]
    first = paths[0] if paths else None
    explicit_jobname = getattr(args, "jobname", None)
    explicit_root = getattr(args, "root_file", None)

    if first is not None and first.is_dir():
        auxdir = str(first)
        jobname = explicit_jobname or _find_tex_in_dir(first) or _find_jobname_from_logs(first) or "pytexlogs_default"
        root_file = str(explicit_root) if explicit_root else ""
    elif first is not None:
        auxdir = str(first.parent)
        jobname = explicit_jobname or first.stem
        root_file = str(explicit_root) if explicit_root else str(first)
    else:
        auxdir = str(Path.cwd())
        jobname = explicit_jobname or "pytexlogs_default"
        root_file = str(explicit_root) if explicit_root else ""

    severity_counts: dict[str, dict[str, int]] = {}
    for tr in results:
        category = tr.category or "unknown"
        bucket = severity_counts.setdefault(category, {level.value: 0 for level in LogLevel} | {"total": 0})
        for entry in tr.entries:
            bucket[entry.level] = bucket.get(entry.level, 0) + 1
            bucket["total"] += 1

    parse_failures: list[ParseFailure] = []
    log_file = ""
    for tr in results:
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
    from ..core.engine import aggregate_build_outcome_detail

    outcome_detail = aggregate_build_outcome_detail(results)

    return ParsedPipelineReport(
        pytexmk_version=__version__,
        jobname=jobname,
        root_file=root_file,
        auxdir=auxdir,
        pipeline=PipelineMeta(
            total_steps=len(results),
            attempted_steps=len(results),
            outcome=outcome,  # type: ignore[arg-type]  # 由 aggregate_build_outcome 保证取值
            log_available=log_available,
            log_file=log_file,
            diagnostics_complete=log_available and not parse_failures,
            parse_failures=parse_failures,
            outcome_detail=outcome_detail,
            references_tracked=False,
        ),
        severity_counts=severity_counts,
        tool_results=list(results),
        custom_fields={"source": "cli --write-report"},
    )


def _find_tex_in_dir(d: Path) -> str | None:
    """在目录里找「带 \\documentclass 的 .tex」的 stem；找不到再退回首个 .tex。"""
    candidates = sorted(d.glob("*.tex"))
    for f in candidates:
        try:
            # 只读头部即可判断 \documentclass；不要先把整份大文件读进内存。
            with f.open("r", encoding="utf-8", errors="ignore") as fh:
                head = fh.read(65536)
        except OSError:
            continue
        if "\\documentclass" in head:
            return f.stem
    return candidates[0].stem if candidates else None


def _find_jobname_from_logs(d: Path) -> str | None:
    """目录里没有 .tex 时，用体积最大的 .log 的 stem 作为 jobname。

    Build/Auxiliary 目录通常只有 ``main.log``，这是最常见的场景；取最大的
    那个可以避开 ``latexmk`` 留下的零字节占位日志。
    """
    logs = [p for p in d.glob("*.log") if p.is_file()]
    if not logs:
        return None

    def _size(path: Path) -> int:
        try:
            return path.stat().st_size
        except OSError:
            return -1

    return max(logs, key=_size).stem


def _open_entries(entries_info: Sequence[Any], args: Any) -> None:
    """对 ERROR 级别条目尝试打开编辑器跳转（默认只开第一条，--open-all 全开）。"""
    tokens = _detect_editor(getattr(args, "editor", None))
    if not tokens:
        logger.warning("未检测到可用编辑器（--editor=auto 失败），跳过 --open")
        return
    opened = 0
    skipped_no_file = 0
    open_all = bool(getattr(args, "open_all", False))
    for entry, _cat, _tool, _src in entries_info:
        entry_level = getattr(entry, "level", None)
        is_error = False
        if hasattr(entry_level, "value"):
            is_error = entry_level == LogLevel.ERROR
        elif isinstance(entry_level, str):
            is_error = entry_level == "error"
        if not is_error:
            continue
        file = getattr(entry, "file", None) or ""
        if not file:
            # 没有文件定位信息时打开 "unknown.tex" 只会让编辑器新建一个
            # 不存在的文件；跳过并继续找下一条可跳转的 ERROR。
            skipped_no_file += 1
            continue
        line = int(getattr(entry, "line", 0) or 1)
        cmd = _apply_editor_template(tokens, file, line)
        if getattr(args, "dry_run", False):
            print(f"[dry-run open] $ {' '.join(cmd)}", file=sys.stderr)
        else:
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as exc:
                logger.warning("启动编辑器失败: %s", exc)
        opened += 1
        if not open_all:
            break
    if skipped_no_file:
        print(
            _msg("open_skip_no_file", getattr(args, "lang", None), n=str(skipped_no_file)),
            file=sys.stderr,
        )
    if opened == 0:
        logger.info("没有 ERROR 条目可跳转")


def _aggregate_stats(results: list[ToolResultReport], group_by: str) -> dict[str, int]:
    """聚合报告结果的统计信息（按 category / parser / level 计数）。

    口径与 :func:`pytexlogs.aggregate_stats` 完全一致：category/parser 按条目数
    聚合（不是工具结果 +1），level 动态覆盖全部等级（含 font/graphic/page）。
    这里直接委托 easy 层，避免 CLI 与便捷 API 各维护一张计数表再次漂移。
    """
    from ..easy import aggregate_stats

    return aggregate_stats(results, group_by=group_by)  # type: ignore[arg-type]


def _entry_key(
    level: str, file: str | None, line: int | None, text: str, rule_id: str | None = None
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


def _filter_against_baseline(
    results: list[ToolResultReport],
    baseline_path: Path,
    *,
    on_degraded: Callable[[str], None] | None = None,
) -> list[ToolResultReport]:
    """只保留「上次报告里没有」的条目（新增或文本变化的回归）。"""
    from ..core.report import load_baseline_report

    report = load_baseline_report(baseline_path, on_degraded=on_degraded)
    seen: set[str] = set()
    for tr in report.tool_results:
        for e in tr.entries:
            seen.update(_entry_key(str(e.level), e.file, e.line, e.text, e.rule_id))

    filtered: list[ToolResultReport] = []
    for tr in results:
        kept = [
            e
            for e in tr.entries
            if not any(key in seen for key in _entry_key(str(e.level), e.file, e.line, e.text, e.rule_id))
        ]
        stats = dict(tr.stats)
        recompute_stats(kept, stats)
        filtered.append(dataclasses.replace(tr, entries=kept, stats=stats))
    return filtered


def _default_lang() -> str:
    """按环境变量/系统 locale 选摘要语言，默认中文。"""
    env = os.environ.get("PYTEXLOGS_LANG") or os.environ.get("LANG") or ""
    try:
        sys_lang = locale.getlocale()[0] or ""
    except Exception:
        sys_lang = ""
    if env.lower().startswith("en") or sys_lang.lower().startswith("en"):
        return "en"
    return "zh"


def _explicit_flags(raw_argv: Sequence[str]) -> set[str]:
    """提取命令行显式出现的 ``--flag``（含 ``--flag=value``）。"""
    return {token.split("=", 1)[0] for token in raw_argv if token.startswith("--")}


#: 配置项 → 对应命令行长选项，用于判定「CLI 显式 > 配置」。
_CONFIG_FLAGS: dict[str, str] = {
    "lang": "--lang",
    "width": "--width",
    "severity": "--severity",
    "fail_on": "--fail-on",
    "baseline": "--baseline",
    "max_entries": "--max-entries",
    "max_warnings": "--max-warnings",
    "max_non_error": "--max-non-error",
    "max_rule": "--max-rule",
}


def _explicit_config_flags(raw_argv: Sequence[str]) -> set[str]:
    """显式出现的配置项选项；argparse 的无歧义前缀归一到长选项名。

    ``--max-e 20`` 与 ``--max-entries 20`` 对 argparse 完全等价，只按完整串
    比对会让配置值静默盖掉用户显式写的缩写。多义前缀会被 argparse 直接判为
    用法错误，走不到这里，所以「唯一前缀」这一步不会认错选项。
    """
    flags = set(_CONFIG_FLAGS.values())
    explicit: set[str] = set()
    for token in _explicit_flags(raw_argv):
        if token in flags:
            explicit.add(token)
            continue
        matches = [flag for flag in flags if flag.startswith(token)]
        if len(matches) == 1:
            explicit.add(matches[0])
    return explicit


def _mentions_option(raw_argv: Sequence[str], flag: str) -> bool:
    """命令行是否显式提到 ``flag``；argparse 的无歧义前缀（如 ``--top-b``）也算。

    多义前缀会被 argparse 判为用法错误，走不到这里，所以前缀判定不会认错选项。
    ``--``（选项分隔符）长度不足，不会误判成任何长选项的前缀。
    """
    for token in _explicit_flags(raw_argv):
        if token == flag:
            return True
        if len(token) > 2 and flag.startswith(token):
            return True
    return False


def _budget_violations(
    results: Sequence[Any],
    *,
    max_warnings: int | None,
    max_rule_specs: Sequence[str],
    max_non_error: int | None = None,
    lang: str = "zh",
) -> list[str]:
    """按 ignore 之后的条目检查 CI 预算；返回超限说明（空表示通过）。"""
    messages: list[str] = []
    if max_warnings is not None:
        if max_warnings < 0:
            raise ValueError(_msg("budget_warnings_negative", lang))
        warning_count = sum(len(result.warnings) for result in results)
        if warning_count > max_warnings:
            messages.append(_msg("budget_warnings", lang, count=str(warning_count), limit=str(max_warnings)))

    if max_non_error is not None:
        if max_non_error < 0:
            raise ValueError(_msg("budget_non_error_negative", lang))
        non_error_count = sum(
            1 for result in results for entry in result.entries if getattr(entry, "level", "") != "error"
        )
        if non_error_count > max_non_error:
            messages.append(
                _msg(
                    "budget_non_error",
                    lang,
                    count=str(non_error_count),
                    limit=str(max_non_error),
                )
            )

    counts: dict[str, int] = {}
    for result in results:
        for entry in result.entries:
            rule = getattr(entry, "rule_id", None)
            if not rule:
                # 旧报告/手工构造的条目可能没有 rule_id；统一由 hints 的
                # 结构化优先回退补齐，避免 --max-rule 静默漏检。
                from ..hints import rule_id_for_entry_text

                rule = rule_id_for_entry_text(
                    getattr(entry, "text", "") or "",
                    getattr(entry, "error_pos_text", "") or "",
                    getattr(entry, "tool_name", "") or "",
                )
            if rule:
                counts[rule] = counts.get(rule, 0) + 1

    for spec in max_rule_specs:
        rule, sep, raw_limit = str(spec).partition("=")
        if not sep or not rule:
            raise ValueError(_msg("budget_spec", lang, spec=repr(str(spec))))
        try:
            limit = int(raw_limit)
        except ValueError as exc:
            raise ValueError(_msg("budget_limit_int", lang, rule=rule)) from exc
        if limit < 0:
            raise ValueError(_msg("budget_limit_negative", lang, rule=rule))
        actual = counts.get(rule, 0)
        if actual > limit:
            messages.append(_msg("budget_rule", lang, rule=rule, count=str(actual), limit=str(limit)))
    return messages


def _apply_project_config(args: Any, config: Any, raw_argv: Sequence[str]) -> None:
    """按「CLI 显式 > 配置 > argparse 默认」回填配置项。"""
    explicit = _explicit_config_flags(raw_argv)
    for attribute, flag in _CONFIG_FLAGS.items():
        if attribute == "max_rule":
            continue
        value = getattr(config, attribute)
        if value is None or flag in explicit:
            continue
        setattr(args, attribute, value)
    if config.max_rule and "--max-rule" not in explicit:
        args.max_rule = [f"{rule}={limit}" for rule, limit in config.max_rule]
    args.ignore_rules = getattr(config, "ignore", ())


def _print_ignored(counts: Sequence[int], lang: str) -> None:
    """把 ignore 规则命中统计写到 stderr，保持 stdout 的 JSON/CSV 纯净。"""
    total = sum(counts)
    detail = ", ".join(
        _msg("ignored_detail", lang, index=str(index), count=str(count)) for index, count in enumerate(counts, 1)
    )
    suffix = _msg("ignored_wrap", lang, detail=detail) if detail else ""
    print(_msg("ignored_summary", lang, n=str(total)) + suffix, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """CLI 主函数：解析参数、执行子命令、返回退出码。"""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # 版本快速路径：绕开 argparse 构造与整条 CLI 导入图（engine/exporters/parser）。
    # 只匹配「唯一参数」场景，`check --version` 之类仍交给 argparse，行为完全一致；
    # 输出与 argparse 的 version action 逐字节相同（含换行、exit code 0）。
    if raw_argv == ["--version"]:
        sys.stdout.write(f"pytexlogs {__version__}\n")
        return 0

    _configure_logging()
    parser = build_parser()
    try:
        # 裸路径（``pytexlogs main.log``）在解析前补成 ``check main.log``：
        # 顶层 parser 没有 paths 位置参数，否则会以 invalid choice 退出。
        # 用 parse_known_args 是为了把“子命令后的多余参数”错误交回子 parser，
        # 让 ``check --bad-flag`` 打印 check 的 help，而不是顶层 help。
        args, extras = parser.parse_known_args(_normalize_argv(raw_argv))
        if extras:
            target = _subparser_for(parser, getattr(args, "subcmd", None)) or parser
            target.error(f"unrecognized arguments: {' '.join(extras)}")
    except SystemExit as e:
        return int(e.code) if e.code is not None else 2

    if getattr(args, "completion", None):
        from .completion import render_completion

        # 补全脚本必须是纯文本，不能混入语言/版本/摘要输出。
        sys.stdout.write(render_completion(args.completion, parser))
        return 0

    from ..config import ConfigError, load_config

    error_lang = getattr(args, "lang", None) or _default_lang()
    try:
        project_config = load_config(
            getattr(args, "config", None),
            no_config=bool(getattr(args, "no_config", False)),
            lang=error_lang,
        )
    except ConfigError as exc:
        print(_msg("config_error", error_lang, msg=str(exc)), file=sys.stderr)
        return 2
    for warning in project_config.warnings:
        print(warning, file=sys.stderr)
    _apply_project_config(args, project_config, raw_argv)

    lang = getattr(args, "lang", None) or _default_lang()
    if getattr(args, "subcmd", None) == "diff":
        from .diff_cli import run_diff

        return run_diff(args, lang)

    from ..display import set_summary_language

    set_summary_language(lang)

    paths = getattr(args, "paths", []) or []
    if paths.count("-") > 1:
        print(_msg("stdin_repeated", lang), file=sys.stderr)
        return 2

    severity = getattr(args, "severity", "error+warning")
    fmt = getattr(args, "fmt", "text")
    max_entries = getattr(args, "max_entries", None)
    if max_entries is None:
        max_entries = 10
    # 负数没有可解释的语义（0 才是“不限制”），静默当成“一条都不展示”只会误导；
    # 配置侧对负数直接报 ConfigError，命令行这里保持同一口径。
    if max_entries < 0:
        print(_msg("max_entries_negative", lang), file=sys.stderr)
        return 2
    top_boxes = getattr(args, "top_boxes", None)
    if top_boxes is None:
        top_boxes = 5
    show_hints = not getattr(args, "no_hints", False)
    min_level = _SEVERITY_LEVEL.get(severity, LogLevel.WARNING)
    # --severity info/all 已经让过滤层保留提示级；展示层必须同步打开，
    # 否则用户看到“按 info 过滤”却只有 error/warning 两组。
    show_info = min_level.severity >= LogLevel.INFO.severity
    # --top-boxes 只对文本摘要生效，且需要排版条目通过 severity 过滤；
    # 用户显式请求但当前 severity 必然让排行空转时，先提示而不是静默无输出。
    if (
        _mentions_option(raw_argv, "--top-boxes")
        and top_boxes
        and fmt == "text"
        and min_level.severity < LogLevel.TYPESET.severity
    ):
        print(_msg("top_boxes_hint", lang), file=sys.stderr)

    try:
        if args.subcmd is None:
            parser.print_help()
            return 0

        if args.subcmd == "cache":
            from .cache_cli import run_cache

            return run_cache(args, lang)

        if args.subcmd == "doctor":
            from .doctor import run_doctor

            return run_doctor(args, lang)

        if args.subcmd == "explain":
            from ..hints import hint_for_text

            text = " ".join(getattr(args, "text", []) or [])
            if not text:
                print(_msg("explain_empty", lang), file=sys.stderr)
                return 2
            hint = hint_for_text(
                text,
                jobname=getattr(args, "jobname", None),
                root_file=str(args.root_file) if getattr(args, "root_file", None) else None,
                language=lang,
                tool_name=getattr(args, "tool", None),
            )
            if hint is None:
                print(_msg("explain_none", lang), file=sys.stderr)
                return 1
            print(hint.text)
            for cmd in hint.commands:
                print(f"  $ {cmd}")
            return 0

        results = _collect_from_paths(paths, args)
        missing_inputs: list[str] = list(getattr(results, "missing", []))
        # 显式 stdin（``-``）为空时不能再回退扫描 cwd：否则会把“空管道”
        # 静默变成“解析当前目录”，甚至用 cwd 的错误覆盖 stdin 的退出码。
        if not results and "-" not in paths:
            cwd = Path.cwd()
            # 纯日志目录（如 Build/ 只有 main.log）同样值得回退；回退必须
            # 明示，否则路径写错时用户不知道解析的其实是当前目录。
            if _find_tex_in_dir(cwd) or _find_jobname_from_logs(cwd):
                print(_msg("cwd_fallback", lang, cwd=str(cwd)), file=sys.stderr)
                results = _collect_from_paths([str(cwd)], args)

        # 构建结局与“过滤前条目数”必须在 baseline/severity/ignore 之前取：
        # 它们是构建事实，不应随展示过滤而变化。
        from ..core.engine import aggregate_build_outcome, aggregate_build_outcome_detail

        build_outcome = aggregate_build_outcome(results)
        collected_entries = sum(len(r.entries) for r in results)
        fls_missing_inputs, fls_missing_outputs = _collect_fls_missing(results)

        write_report_path = getattr(args, "write_report", None)
        if write_report_path is not None:
            from ..core.report import _write_report_impl

            written, write_error = _write_report_impl(
                _report_from_results(results, args, build_outcome),
                write_report_path,
            )
            if written is None:
                print(_msg("report_write_failed", lang, msg=write_error or "unknown error"), file=sys.stderr)
                return 2

        baseline = getattr(args, "baseline", None)
        degraded_baselines: list[str] = []
        if baseline:
            if not Path(baseline).exists():
                # 早退而不是让 FileNotFoundError 冒到顶层：后者会打出“CLI 异常”
                # 与堆栈，用户看不到真正的原因（路径写错还是没导出过）。
                print(_msg("baseline_missing", lang, path=str(baseline)), file=sys.stderr)
                return 2
            try:
                results = _filter_against_baseline(
                    results,
                    Path(baseline),
                    on_degraded=degraded_baselines.append,
                )
            except (ValueError, TypeError) as exc:
                # TypeError 来自顶层不是 JSON object（数组/标量）；与格式错误一样
                # 走可读用法错误，不冒到顶层通用处理器打印堆栈。
                logger.debug("baseline 不可用: %s", exc)
                print(_msg("baseline_invalid", lang, path=str(baseline)), file=sys.stderr)
                return 2
            for path in degraded_baselines:
                print(_msg("baseline_degraded", lang, path=path), file=sys.stderr)
            if degraded_baselines and getattr(args, "strict_baseline", False):
                return 2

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
            _print_ignored(ignore_counts, lang)

        # 预算口径：ignore 之后、severity 之前，与“构建事实”保持独立。
        budget_results = results

        def _has_errors() -> bool:
            return any(r.errors for r in results)

        def _has_warnings() -> bool:
            return any(r.warnings for r in results)

        entries_info: list[Any] = []
        # 被 --severity / --baseline 过滤到空的解析结果不再占一行统计：
        # 否则摘要会打印 "By category: compile=1" 却一条条目都没有，看着像解析成功。
        # 但解析失败（parse_exception 非空、entries 为空）必须保留：它是用户与 CI
        # 唯一能看到解析器崩溃的信号，不能因为“没有条目”被静默丢弃。
        filtered_for_output = [r for r in filter_by_level(results, min_level) if r.entries or r.parse_exception]
        parse_failures: list[tuple[str, dict[str, str]]] = []
        for _result in filtered_for_output:
            if _result.parse_exception:
                parse_failures.append((_result.tool_name or "unknown", _result.parse_exception))
        has_displayable_entries = any(r.entries for r in filtered_for_output)
        if getattr(args, "do_open", False):
            # 只有 --open 需要扁平条目列表；JSON/CSV/SARIF 与普通文本摘要不必
            # 为一份大报告再遍历/过滤一遍全部条目。
            entries_info, _ = _flatten_entries(filtered_for_output, "all")

        output_text = ""
        printed_color = False
        if fmt == "json":
            from ..exporters.json_exporter import to_json

            output_text = to_json(filtered_for_output, language=lang, include_hints=show_hints)
        elif fmt == "csv":
            from ..exporters.csv_exporter import to_csv

            output_text = to_csv(filtered_for_output, language=lang, include_hints=show_hints)
            _warn_parse_failures(parse_failures, lang)
        elif fmt == "sarif":
            from ..exporters.sarif_exporter import to_sarif

            output_text = _json.dumps(
                to_sarif(
                    filtered_for_output,
                    language=lang,
                    include_hints=show_hints,
                    rule_id_style=getattr(args, "sarif_rule_style", "rule") or "rule",
                ),
                ensure_ascii=False,
                indent=2,
            )
            _warn_parse_failures(parse_failures, lang)
        else:
            from ..display import CATEGORY_LABEL, print_report_summary
            from ..display.formatter import (
                COLOR_DIM,
                COLOR_ERROR,
                COLOR_INFO,
                COLOR_WARNING,
                display_width,
                resolve_summary_width,
            )
            from ..display.formatter import _t as _summary_t

            lines: list[str] = []
            layout_width = resolve_summary_width(getattr(args, "width", None))
            if has_displayable_entries:
                # 只统计真正有展示条目的结果；解析失败的 0 条目结果不应
                # 冒出一行 "compile=0"。
                stats_c = {k: v for k, v in _aggregate_stats(filtered_for_output, group_by="category").items() if v}
                stats_p = {k: v for k, v in _aggregate_stats(filtered_for_output, group_by="parser").items() if v}
                level_stats = _aggregate_stats(filtered_for_output, group_by="level")
                n_errors = level_stats.get("error", 0)
                n_warnings = level_stats.get("warning", 0)
                n_hints = sum(v for k, v in level_stats.items() if k not in ("error", "warning"))
                total_entries = sum(level_stats.values())

                header_lines: list[tuple[str, str]] = []

                def _append_segments(
                    prefix_plain: str,
                    prefix_markup: str,
                    segments: list[tuple[str, str]],
                ) -> None:
                    """统计行以「段」为最小单位折行，避免把 ``3 个警告`` 拆开。

                    同时维护 plain 与 rich markup 两条线；续行缩进与首行正文
                    起始列对齐，段之间用 `` · `` 连接。
                    """
                    continuation = " " * display_width(prefix_plain)
                    line_plain = prefix_plain + segments[0][0]
                    line_markup = prefix_markup + segments[0][1]
                    for seg_plain, seg_markup in segments[1:]:
                        candidate = f"{line_plain} · {seg_plain}"
                        if display_width(candidate) <= layout_width:
                            line_plain = candidate
                            line_markup += f"[{COLOR_DIM}] · [/]{seg_markup}"
                        else:
                            header_lines.append((line_markup, line_plain))
                            line_plain = continuation + seg_plain
                            line_markup = continuation + seg_markup
                    header_lines.append((line_markup, line_plain))

                n_entries_text = _msg("n_entries", lang, n=total_entries)
                n_errors_text = _msg("n_errors", lang, n=n_errors)
                n_warnings_text = _msg("n_warnings", lang, n=n_warnings)
                header_segments = [
                    (n_entries_text, n_entries_text),
                    (n_errors_text, f"[{COLOR_ERROR}]{n_errors_text}[/]"),
                    (n_warnings_text, f"[{COLOR_WARNING}]{n_warnings_text}[/]"),
                ]
                if n_hints:
                    n_hints_text = _msg("n_hints", lang, n=n_hints)
                    header_segments.append((n_hints_text, f"[{COLOR_INFO}]{n_hints_text}[/]"))
                summary_title = _msg("summary_title", lang)
                _append_segments(
                    f"{summary_title} · ",
                    f"[bold]{summary_title}[/][{COLOR_DIM}] · [/]",
                    header_segments,
                )

                if stats_c:
                    cat_segments: list[tuple[str, str]] = []
                    for key, value in stats_c.items():
                        label = _summary_t(CATEGORY_LABEL.get(key, key))
                        cat_segments.append((f"{label} {value}", f"[bold]{label}[/] {value}"))
                    _append_segments(
                        f"    {_msg('by_category', lang)}{_msg('colon', lang)}",
                        f"    [{COLOR_DIM}]{_msg('by_category', lang)}{_msg('colon', lang)}[/]",
                        cat_segments,
                    )
                if stats_p:
                    parser_segments = [(f"{key} {value}", f"[bold]{key}[/] {value}") for key, value in stats_p.items()]
                    _append_segments(
                        f"    {_msg('by_parser', lang)}{_msg('colon', lang)}",
                        f"    [{COLOR_DIM}]{_msg('by_parser', lang)}{_msg('colon', lang)}[/]",
                        parser_segments,
                    )
                hint_jobname = getattr(args, "jobname", None)
                if not hint_jobname:
                    # 单文件/目录输入通常没有显式 --jobname；从 source_path 的
                    # 文件名推断 main，避免 hint 使用子文件 intro.tex 当 jobname。
                    for _result in filtered_for_output:
                        if _result.source_path:
                            hint_jobname = Path(_result.source_path).stem
                            break
                hint_root_file = str(args.root_file) if getattr(args, "root_file", None) else None
                summary_kwargs: dict[str, Any] = {
                    "use_logger": False,
                    "non_quiet": min_level != LogLevel.ERROR,
                    "show_info": show_info,
                    "max_entries": max_entries or None,
                    "top_boxes": max(0, top_boxes),
                    "min_box_pt": max(0.0, float(getattr(args, "min_box_pt", 0.0) or 0.0)),
                    "show_context": bool(getattr(args, "context", False)),
                    "show_hints": show_hints,
                    "language": lang,
                    "jobname": hint_jobname,
                    "root_file": hint_root_file,
                    "width": layout_width,
                }
                color_mode = (getattr(args, "color", "auto") or "auto").lower()
                job_sections = _job_sections(filtered_for_output, lang)
                if _should_use_color(color_mode, fmt, getattr(args, "output", None)):
                    printed_color = _print_colored_summary(
                        header_lines,
                        filtered_for_output,
                        summary_kwargs,
                        layout_width,
                        force=color_mode == "always" or os.environ.get("FORCE_COLOR") not in (None, "", "0"),
                        job_sections=job_sections or None,
                    )
                if not printed_color:
                    # stream=StringIO：禁止 print_summary 直接写 stdout，否则它自己
                    # 打印一遍、我们再把返回值拼进 output_text，等于同条警告两遍。
                    lines.append("\n".join(plain for _, plain in header_lines))
                    if job_sections:
                        last_section = len(job_sections) - 1
                        for index, (_markup, header_plain, reports) in enumerate(job_sections):
                            section_kwargs = {**summary_kwargs, "show_footer": index == last_section}
                            if reports:
                                section_kwargs["jobname"] = getattr(reports[0], "jobname", "") or section_kwargs.get(
                                    "jobname"
                                )
                            with _w.catch_warnings():
                                _w.simplefilter("ignore", DeprecationWarning)
                                section_str = print_report_summary(
                                    reports,
                                    stream=io.StringIO(),
                                    **section_kwargs,
                                )
                            lines.append("")
                            lines.append(header_plain)
                            lines.append(section_str.rstrip())
                    else:
                        with _w.catch_warnings():
                            _w.simplefilter("ignore", DeprecationWarning)
                            summary_str = print_report_summary(
                                filtered_for_output,
                                stream=io.StringIO(),
                                **summary_kwargs,
                            )
                        lines.append("")
                        lines.append(summary_str.rstrip())

            tail_lines: list[str] = []
            if parse_failures:
                tail_lines.append(_msg("parse_failures_header", lang))
                tail_lines.extend(
                    f"{tool}: {exc.get('type') or 'Error'}: {exc.get('message') or ''}" for tool, exc in parse_failures
                )
                if not has_displayable_entries:
                    tail_lines.append(_msg("parse_failures_only", lang))
            elif not filtered_for_output:
                if not results:
                    tail_lines.append(_msg("no_results", lang))
                elif collected_entries:
                    # 确有条目被 --baseline/--severity 过滤掉，才提这两个开关。
                    tail_lines.append(_msg("no_new_entries", lang))
                else:
                    # 日志本身干净：不能再提示“被 baseline 过滤”，那会误导成配置问题。
                    tail_lines.append(_msg("clean", lang))
            outcome_detail = _outcome_label(build_outcome, lang)
            if outcome_detail:
                evidence = aggregate_build_outcome_detail(results)
                if evidence:
                    outcome_detail = (
                        f"{outcome_detail}；{evidence}" if lang != "en" else f"{outcome_detail}; {evidence}"
                    )
                tail_lines.append(_msg("build_outcome", lang, detail=outcome_detail))
            if fls_missing_inputs or fls_missing_outputs:
                fls_names = sorted(
                    {Path(result.fls_file).name for result in results if getattr(result, "fls_file", "")}
                )
                tail_lines.append(
                    _msg(
                        "fls_missing",
                        lang,
                        inputs=str(len(fls_missing_inputs)),
                        outputs=str(len(fls_missing_outputs)),
                        fls=", ".join(fls_names),
                    )
                )
            if missing_inputs:
                tail_lines.append(
                    _msg(
                        "missing_input_summary",
                        lang,
                        n=str(len(missing_inputs)),
                        paths=", ".join(missing_inputs),
                    )
                )

            if printed_color:
                # 彩色路径已经直接打印 header + summary；解析失败等尾巴仍是
                # 纯文本，单独写出，避免 rich 把 [E] 之类当成 markup。
                if tail_lines:
                    sys.stdout.write("\n".join(tail_lines))
                    if not tail_lines[-1].endswith("\n"):
                        sys.stdout.write("\n")
                output_text = "\n".join(tail_lines)
            else:
                lines.extend(tail_lines)
                output_text = "\n".join(lines)

        if getattr(args, "output", None) is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(output_text, encoding="utf-8")
        elif not printed_color:
            sys.stdout.write(output_text)
            if not output_text.endswith("\n"):
                sys.stdout.write("\n")

        if getattr(args, "do_open", False):
            _open_entries(entries_info, args)

        if args.subcmd == "check":
            # 解析器崩溃默认只影响输出、不影响退出码（0.6.4 契约）；
            # CI 需要把“解析失败”也当失败时显式打开 --fail-on-parse-error。
            if getattr(args, "fail_on_missing_input", False) and missing_inputs:
                return 1
            if getattr(args, "fail_on_fls_missing", False) and (fls_missing_inputs or fls_missing_outputs):
                return 1
            if getattr(args, "fail_on_parse_error", False) and any(r.parse_exception for r in results):
                return 1
            if getattr(args, "fail_on_no_output", False) and build_outcome in {"fatal", "truncated", "no_output"}:
                return 1
            try:
                budget_messages = _budget_violations(
                    budget_results,
                    max_warnings=getattr(args, "max_warnings", None),
                    max_rule_specs=getattr(args, "max_rule", ()) or (),
                    max_non_error=getattr(args, "max_non_error", None),
                    lang=lang,
                )
            except ValueError as exc:
                print(_msg("invalid_argument", lang, msg=str(exc)), file=sys.stderr)
                return 2
            if budget_messages:
                for message in budget_messages:
                    print(message, file=sys.stderr)
                return 1
            fail_on = getattr(args, "fail_on", "error")
            if fail_on == "warning":
                return 1 if (_has_errors() or _has_warnings()) else 0
            return 1 if _has_errors() else 0
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 — CLI 顶层兜底：必须给用户可见诊断
        logger.exception("CLI 异常")
        print(
            _msg("cli_error", lang, type=type(exc).__name__, msg=str(exc)),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
