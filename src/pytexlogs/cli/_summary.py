"""CLI 渲染层：文本摘要（彩色/纯文本双路径）与 JSON 导出、尾巴信息组装。

仍属 CLI 边界：构造 console、决定输出文案；统计口径来自 ``core.stats``，
多 job 分组来自 ``display.sections``，本模块不重复实现分组或计数。
"""

from __future__ import annotations

import os
import sys
import warnings as _w
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.models import LogLevel
from ..core.stats import aggregate_stats
from ..display.sections import job_sections
from .args import _SEVERITY_LEVEL
from .bootstrap import build_console as _build_console
from .bootstrap import should_use_color as _should_use_color
from .views import _msg, _outcome_label

__all__ = ["Rendered", "emit", "render_json", "render_text"]


@dataclass
class Rendered:
    """渲染结果：``output_text`` 为待写出内容；``printed_color`` 表示彩色路径已直打。"""

    output_text: str
    printed_color: bool


def _resolve_min_level(args: Any) -> LogLevel:
    severity = getattr(args, "severity", "error+warning")
    return _SEVERITY_LEVEL.get(severity, LogLevel.WARNING)


def render_json(prepared: Any, args: Any, lang: str) -> str:
    from ..exporters.json import to_json

    show_hints = not getattr(args, "no_hints", False)
    return to_json(prepared.filtered, language=lang, include_hints=show_hints)


def render_text(prepared: Any, args: Any, lang: str) -> Rendered:
    from ..display import (
        CATEGORY_LABEL,
        ConsoleSink,
        LineKind,
        RenderLine,
        format_summary_plain,
        render_summary,
    )
    from ..display.formatter import (
        COLOR_DIM,
        COLOR_ERROR,
        COLOR_INFO,
        COLOR_WARNING,
        display_width,
        resolve_summary_width,
    )
    from ..display.formatter import _t as _summary_t

    min_level = _resolve_min_level(args)
    max_entries = getattr(args, "max_entries", None)
    if max_entries is None:
        max_entries = 10
    top_boxes = getattr(args, "top_boxes", None)
    if top_boxes is None:
        top_boxes = 5
    show_hints = not getattr(args, "no_hints", False)
    show_info = min_level.severity >= LogLevel.INFO.severity

    lines: list[str] = []
    layout_width = resolve_summary_width(getattr(args, "width", None))
    printed_color = False
    output_text = ""

    if prepared.has_displayable:
        # 只统计真正有展示条目的结果；解析失败的 0 条目结果不应冒出一行 "compile=0"。
        stats_c = {k: v for k, v in aggregate_stats(prepared.filtered, group_by="category").items() if v}
        stats_p = {k: v for k, v in aggregate_stats(prepared.filtered, group_by="parser").items() if v}
        level_stats = aggregate_stats(prepared.filtered, group_by="level")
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
            for _result in prepared.filtered:
                if _result.source_path:
                    hint_jobname = Path(_result.source_path).stem
                    break
        hint_root_file = str(args.root_file) if getattr(args, "root_file", None) else None
        summary_kwargs: dict[str, Any] = {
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
        sections = job_sections(prepared.filtered, lang)
        if _should_use_color(color_mode, "text", getattr(args, "output", None)):
            force = color_mode == "always" or os.environ.get("FORCE_COLOR") not in (None, "", "0")
            console = _build_console(layout_width, force=force)
            sink = ConsoleSink(console)
            for markup, plain in header_lines:
                sink.emit(RenderLine(markup, plain, LineKind.HEADER))
            console.print("")
            if sections:
                last_section = len(sections) - 1
                for index, (markup, _header_plain, reports) in enumerate(sections):
                    if index:
                        console.print("")
                    console.print(markup)
                    section_kwargs = {**summary_kwargs, "show_footer": index == last_section}
                    if reports:
                        section_kwargs["jobname"] = getattr(reports[0], "jobname", "") or section_kwargs.get("jobname")
                    summary = render_summary(reports, **section_kwargs)
                    for line in summary.lines:
                        sink.emit(line)
            else:
                summary = render_summary(prepared.filtered, **summary_kwargs)
                for line in summary.lines:
                    sink.emit(line)
            printed_color = True
        else:
            # plain 路径：渲染器只出 RenderSummary，纯文本由 format_summary_plain 拼接，
            # 不直接写 stdout，避免同条警告被打印两遍。
            lines.append("\n".join(plain for _, plain in header_lines))
            if sections:
                last_section = len(sections) - 1
                for index, (_markup, header_plain, reports) in enumerate(sections):
                    section_kwargs = {**summary_kwargs, "show_footer": index == last_section}
                    if reports:
                        section_kwargs["jobname"] = getattr(reports[0], "jobname", "") or section_kwargs.get("jobname")
                    with _w.catch_warnings():
                        _w.simplefilter("ignore", DeprecationWarning)
                        section_summary = render_summary(reports, **section_kwargs)
                    lines.append("")
                    lines.append(header_plain)
                    lines.append(format_summary_plain(section_summary).rstrip())
            else:
                with _w.catch_warnings():
                    _w.simplefilter("ignore", DeprecationWarning)
                    summary = render_summary(prepared.filtered, **summary_kwargs)
                lines.append("")
                lines.append(format_summary_plain(summary).rstrip())

    tail_lines: list[str] = _tail_lines(prepared, args, lang)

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

    return Rendered(output_text=output_text, printed_color=printed_color)


def _tail_lines(prepared: Any, args: Any, lang: str) -> list[str]:
    """组装解析失败 / 无结果 / 构建结局 / FLS 缺失 / 缺失输入等尾巴信息。"""
    from ..core.engine import aggregate_build_outcome_detail

    tail_lines: list[str] = []
    if prepared.parse_failures:
        tail_lines.append(_msg("parse_failures_header", lang))
        tail_lines.extend(
            f"{tool}: {exc.get('type') or 'Error'}: {exc.get('message') or ''}" for tool, exc in prepared.parse_failures
        )
        if not prepared.has_displayable:
            tail_lines.append(_msg("parse_failures_only", lang))
    elif not prepared.filtered:
        if not prepared.results:
            tail_lines.append(_msg("no_results", lang))
        elif prepared.collected_entries:
            # 确有条目被 --baseline/--severity 过滤掉，才提这两个开关。
            tail_lines.append(_msg("no_new_entries", lang))
        else:
            # 日志本身干净：不能再提示“被 baseline 过滤”，那会误导成配置问题。
            tail_lines.append(_msg("clean", lang))

    outcome_detail = _outcome_label(prepared.build_outcome, lang)
    if outcome_detail:
        evidence = aggregate_build_outcome_detail(prepared.results)
        if evidence:
            outcome_detail = f"{outcome_detail}；{evidence}" if lang != "en" else f"{outcome_detail}; {evidence}"
        tail_lines.append(_msg("build_outcome", lang, detail=outcome_detail))

    if prepared.fls_inputs or prepared.fls_outputs:
        fls_names = sorted(
            {Path(result.fls_file).name for result in prepared.results if getattr(result, "fls_file", "")}
        )
        tail_lines.append(
            _msg(
                "fls_missing",
                lang,
                inputs=str(len(prepared.fls_inputs)),
                outputs=str(len(prepared.fls_outputs)),
                fls=", ".join(fls_names),
            )
        )
    if prepared.missing_inputs:
        tail_lines.append(
            _msg(
                "missing_input_summary",
                lang,
                n=str(len(prepared.missing_inputs)),
                paths=", ".join(prepared.missing_inputs),
            )
        )
    return tail_lines


def emit(output_text: str, output: Any, printed_color: bool) -> None:
    """把渲染结果写到输出文件或 stdout；彩色路径已直打，不再重复写 stdout。"""
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(output_text, encoding="utf-8")
    elif not printed_color:
        sys.stdout.write(output_text)
        if not output_text.endswith("\n"):
            sys.stdout.write("\n")
