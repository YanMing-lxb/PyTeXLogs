"""纯渲染器：分组、折行、截断、配色标记全部在这里完成，不打印、不碰控制台。

输入可以是 :class:`ParsedLog` / :class:`ToolResultReport` / :class:`ToolResult` /
:class:`LogEntry` 或上述对象的列表；入口处统一归一化成
``ParsedLog`` 列表。产物是 :class:`RenderSummary`，由输出终端（sink）落地。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from ..core.level_meta import LEVEL_DISPLAY
from ..core.models import (
    LogEntry,
    ParsedLog,
    ReferencesReport,
    ToolResult,
    ToolResultReport,
)
from . import formatter as _formatter
from .formatter import (
    CATEGORY_LABEL,
    CATEGORY_ORDER,
    COLOR_ACCENT,
    COLOR_DIM,
    ENTRY_INDENT,
    _format_entry_lines,
    _format_footer_lines,
    _format_hint_lines,
    _format_title_rule,
    _format_top_boxes,
    _group_by,
    _markup_escape,
    _measure,
    _t,
    resolve_summary_width,
)
from .model import LineKind, RenderLine, RenderSummary, SummaryMeta


def _entry_as_log_entry(entry: LogEntry) -> LogEntry:
    """条目本就是 :class:`LogEntry`，退化为恒等。"""
    return entry


def _parsed_log_from_entries(
    entries: list[LogEntry],
    *,
    tool_name: str = "",
    category: str = "",
    importance: str = "low",
    source_path: str = "",
) -> ParsedLog:
    return ParsedLog(
        entries=list(entries),
        tool_name=tool_name,
        category=category,
        importance=importance,  # type: ignore[arg-type]
        source_path=source_path,
    )


def _parsed_log_from_result(result: ToolResult) -> ParsedLog:
    """把 ``ToolResult`` 归一成 ``ParsedLog``，供摘要渲染复用。"""
    stats = {"entries_count": result.stats.entries_count, **result.stats.stats}
    return ParsedLog(
        entries=list(result.entries),
        tool_name=result.tool_name,
        category=result.category,
        importance=result.importance,
        source_path=result.source_path,
        stats=stats,
    )


def _as_parsed_logs(items: Iterable[Any]) -> list[ParsedLog]:
    """把混合列表逐项归一成 ``ParsedLog``；无法识别的类型抛 TypeError。"""
    parsed_logs: list[ParsedLog] = []
    loose_entries: list[LogEntry] = []
    for item in items:
        if isinstance(item, ParsedLog):
            parsed_logs.append(item)
        elif isinstance(item, ToolResultReport):
            parsed_logs.append(item.to_parsed_log())
        elif isinstance(item, ToolResult):
            parsed_logs.append(_parsed_log_from_result(item))
        elif isinstance(item, LogEntry):
            loose_entries.append(item)
        else:
            raise TypeError(
                f"摘要渲染列表项不支持 {type(item).__name__}；支持 ParsedLog / ToolResult / ToolResultReport / LogEntry"
            )
    if loose_entries:
        parsed_logs.append(_parsed_log_from_entries(loose_entries))
    return parsed_logs


def _normalize_records(records: Any) -> list[ParsedLog]:
    """把单个对象或列表统一归一成 ``ParsedLog`` 列表。"""
    if isinstance(records, list):
        return _as_parsed_logs(records)
    if isinstance(records, (ParsedLog, ToolResultReport, ToolResult, LogEntry)):
        return _as_parsed_logs([records])
    raise TypeError(
        f"摘要渲染不支持 {type(records).__name__}；支持 ParsedLog / ToolResult / ToolResultReport / LogEntry / 上述列表"
    )


def render_summary(
    records: Any,
    *,
    width: int | None = None,
    max_entries: int | None = None,
    show_hints: bool = False,
    show_info: bool = False,
    non_quiet: bool = True,
    show_footer: bool = True,
    show_context: bool = False,
    hint_style: str = "brief",
    jobname: str | None = None,
    root_file: str | None = None,
    language: str | None = None,
    translate_fn: Callable[[str], str] | None = None,
    text_len_fn: Callable[[str], int] | None = None,
    top_boxes: int = 0,
    min_box_pt: float = 0.0,
    refs: ReferencesReport | None = None,
) -> RenderSummary:
    """分组、折行、截断、配色标记全部算成 :class:`RenderLine`；不打印、不碰控制台。

    语言仍走 formatter 现有 contextvar 机制；渲染器本身不存全局控制台状态。
    """
    lang_token: Any = None
    tfn_token: Any = None
    if language is not None or translate_fn is not None:
        lang_token = _formatter._LANG.set((language or _formatter._LANG.get()).lower())
        tfn_token = _formatter._TRANSLATE_FN.set(translate_fn)

    lines: list[RenderLine] = []
    counts: dict[str, int] = {}
    try:
        layout_width = resolve_summary_width(width)
        display_cwd = str(Path.cwd())
        parsed_logs = _normalize_records(records)
        grouped = _group_by(parsed_logs)

        #: ``_group_by`` 只保留 entry；hint 需要知道来源工具，才能把 Biber 的
        #: ``WARN -`` 之类规则限制在 Biber 日志里。用对象身份映射，不改 LogEntry。
        entry_tools: dict[int, str] = {}
        for plog in parsed_logs:
            tool = getattr(plog, "tool_name", "") or ""
            if tool:
                entry_tools.update({id(entry): tool for entry in plog.entries})
        #: 同一规则、同一文案的 hint 只显示一次：biblatex 的 undefined citation
        #: 会同时出现在 .blg 与 .log，两条重复提示只会让用户以为有两个问题。
        seen_hints: set[str] = set()

        levels_to_show: list[str] = []
        if non_quiet:
            levels_to_show = ["error", "warning"]
            if show_info:
                # 提示级：排版/字体/图形/页面只有在 --show-info 下展开，
                # 否则 Overfull、缺字体等会被整组丢弃、用户完全看不到。
                levels_to_show.extend(["info", "typesetting", "font", "graphic", "page"])
        else:
            levels_to_show = ["error"]

        first_level = True
        for level in levels_to_show:
            categories_data = grouped[level]
            total_entries = sum(len(categories_data[cat]) for cat in CATEGORY_ORDER)
            if total_entries == 0:
                continue

            if not first_level:
                lines.append(RenderLine("", "", LineKind.SEPARATOR, level))
            first_level = False
            counts[level] = total_entries

            level_meta = LEVEL_DISPLAY[level]
            level_title = _t(level_meta.title)
            title_plain = f"{level_title} · {total_entries}"
            head_markup, head_plain = _format_title_rule(title_plain, layout_width, level_meta.title_style, text_len_fn)
            lines.append(RenderLine(head_markup, head_plain, LineKind.TITLE, level))

            for cat in CATEGORY_ORDER:
                entries = categories_data[cat]
                if not entries:
                    continue

                cat_label_text = _t(CATEGORY_LABEL.get(cat, cat))
                cat_label = f"[{cat_label_text}]"
                cat_prefix = f"+-- {cat_label} · {len(entries)} "
                dashes_count = max(0, layout_width - _measure(cat_prefix, text_len_fn))
                cat_plain = f"{cat_prefix}{'-' * dashes_count}"
                cat_markup = (
                    f"[bold {COLOR_ACCENT}]+--[/] [bold]{_markup_escape(cat_label)}[/] "
                    f"[{COLOR_DIM}]· {len(entries)}[/] [bold {COLOR_ACCENT}]{'-' * dashes_count}[/]"
                )
                lines.append(RenderLine(cat_markup, cat_plain, LineKind.GROUP, level))

                for index, entry in enumerate(entries, start=1):
                    # 0 与 None 一样表示全量：CLI、项目配置和库调用三处口径一致，
                    # 负数在 CLI/配置层已被拒绝，这里也按全量兜底而不是“一条不显示”。
                    if max_entries is not None and max_entries > 0 and index > max_entries:
                        hidden = len(entries) - (index - 1)
                        more_full = " " * ENTRY_INDENT + _t("… 还有 {n} 条（--max-entries 0 查看全部）").format(
                            n=hidden
                        )
                        more_short = " " * ENTRY_INDENT + _t("… 还有 {n} 条（--max-entries 0）").format(n=hidden)
                        more_plain = more_full if _measure(more_full, text_len_fn) <= layout_width else more_short
                        lines.append(
                            RenderLine(
                                f"[{COLOR_DIM}]{_markup_escape(more_plain)}[/]",
                                more_plain,
                                LineKind.ENTRY,
                                level,
                            )
                        )
                        break

                    for entry_markup, entry_plain in _format_entry_lines(
                        entry,
                        display_cwd,
                        layout_width,
                        text_len_fn,
                        show_context=show_context,
                    ):
                        lines.append(RenderLine(entry_markup, entry_plain, LineKind.ENTRY, level))

                    if show_hints and level in ("error", "warning"):
                        from ..core.hints import hint_for_entry

                        hint = hint_for_entry(
                            entry,
                            jobname=jobname,
                            root_file=root_file,
                            tool_name=entry_tools.get(id(entry)),
                            language=_formatter._LANG.get(),
                        )
                        if hint is not None:
                            if hint_style == "full":
                                hint_lines = [hint.text, *(f"$ {command}" for command in hint.commands)]
                            else:
                                hint_lines = [hint.brief or hint.text]
                            hint_body = "\n".join(hint_lines)
                            dedupe_key = f"{hint.rule_id}|{' '.join(hint_body.split()).lower()}"
                            if dedupe_key in seen_hints:
                                continue
                            seen_hints.add(dedupe_key)
                            for hint_markup, hint_plain in _format_hint_lines(hint_body, layout_width, text_len_fn):
                                lines.append(RenderLine(hint_markup, hint_plain, LineKind.HINT, level))

        if refs is not None and refs.tracked:
            ref_label = _t("参考文献")
            pian_t = _t("篇")

            def _with_pian(value: int) -> str:
                return f"{value} {pian_t}".strip() if pian_t else str(value)

            body = (
                f"{_t('共')} {_with_pian(refs.total)}"
                f" · {_t('新增')} {refs.added_count}"
                f" · {_t('移除')} {refs.removed_count}"
                f" · {_t('未变动')} {_with_pian(refs.unchanged_count)}"
            )
            ref_plain = f"    [{ref_label}] {body}"
            ref_markup = f"[bold]    {_markup_escape(f'[{ref_label}]')} [/]{_markup_escape(body)}"
            if lines:
                lines.append(RenderLine("", "", LineKind.SEPARATOR, None))
            lines.append(RenderLine(ref_markup, ref_plain, LineKind.REFS, None))

        if top_boxes > 0 and "typesetting" in levels_to_show:
            box_entries = [entry for cat in CATEGORY_ORDER for entry in grouped["typesetting"][cat]]
            box_block = _format_top_boxes(
                box_entries,
                top_n=top_boxes,
                width=layout_width,
                text_len_fn=text_len_fn,
                cwd=display_cwd,
                min_box_pt=min_box_pt,
            )
            for line, plain in box_block:
                lines.append(RenderLine(line, plain, LineKind.REFS, None))

        if show_footer:
            has_errors = any(grouped["error"][cat] for cat in CATEGORY_ORDER)
            last_is_rule = bool(lines and lines[-1].plain == "-" * layout_width)
            if not last_is_rule:
                if lines:
                    lines.append(RenderLine("", "", LineKind.SEPARATOR, None))
                lines.append(
                    RenderLine(
                        f"[{COLOR_DIM}]{'-' * layout_width}[/]",
                        "-" * layout_width,
                        LineKind.SEPARATOR,
                        None,
                    )
                )
            for footer_markup, footer_plain in _format_footer_lines(has_errors, layout_width, text_len_fn):
                lines.append(RenderLine(footer_markup, footer_plain, LineKind.FOOTER, None))

        counts["total"] = sum(counts.values())
        meta = SummaryMeta(
            jobname=jobname,
            root_file=root_file,
            width=layout_width,
            language=_formatter._LANG.get(),
            cwd=display_cwd,
        )
        return RenderSummary(lines=lines, counts=counts, meta=meta)
    finally:
        if lang_token is not None:
            _formatter._LANG.reset(lang_token)
        if tfn_token is not None:
            _formatter._TRANSLATE_FN.reset(tfn_token)
