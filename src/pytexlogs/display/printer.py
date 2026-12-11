"""终端输出逻辑：打印摘要、显示日志条目、编辑器跳转。"""

import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from ..core.models import (
    LogEntry,
    ParsedLog,
    ReportEntry,
    ToolResult,
    ToolResultReport,
    level_from_value,
)
from . import formatter as _formatter
from .formatter import (
    _LEVEL_DISPLAY,
    CATEGORY_LABEL,
    CATEGORY_ORDER,
    COLOR_ACCENT,
    COLOR_DIM,
    COLOR_ERROR,
    COLOR_GREEN,
    ENTRY_INDENT,
    _display_path,
    _format_entry_lines,
    _format_hint_lines,
    _format_ref_block,
    _format_title_rule,
    _format_top_boxes,
    _format_top_cited,
    _group_by,
    _markup_escape,
    _measure,
    _strip_rich_markup,
    _t,
    _wrap_text,
    resolve_summary_width,
)

logger = logging.getLogger(__name__)


def _log_fn(level: str) -> Callable[[str], None]:
    """按等级元数据取日志方法；提示级统一走 info，避免误记成 warning。"""
    return getattr(logger, _LEVEL_DISPLAY[level].logger_level)


_RICH_CONSOLE: Any = None


class _FallbackConsole:
    """PyTeXLogs 无 rich 时的最小兼容桩。

    ``emit`` 在 fallback 分支传入的是已经构造好的 plain 文本，不能再做 markup
    正则剥离，否则 ``[E]`` / ``[一般编译]`` 这类字面标签会被误删。
    """

    def print(self, *objects: Any, **kwargs: Any) -> None:
        if len(objects) == 0:
            print(end=kwargs.get("end", "\n"))
            return
        print(
            kwargs.get("sep", " ").join(str(o) for o in objects),
            end=kwargs.get("end", "\n"),
        )


def _stdout_wants_plain_text() -> bool:
    """判断当前 stdout 是否需要降级为纯文本输出。

    重定向到文件/管道（CI 日志、``| grep``）时 rich 只会退化成无样式文本，
    却仍要付 ``rich.console`` 的导入与渲染成本；此时直接用纯文本桩更快，
    且输出与 rich 去样式后的结果一致。用户显式设置 ``FORCE_COLOR`` 时
    仍交给 rich，保留强制着色能力。
    """
    if os.environ.get("FORCE_COLOR"):
        return False
    try:
        return not sys.stdout.isatty()
    except AttributeError, ValueError:  # pragma: no cover - 异常流对象
        return True


def _get_console() -> Any:
    """惰性创建 rich Console；未安装 rich 或非 TTY 时回退到纯文本桩。

    不在模块导入时急切 import rich：``run_pipeline`` 会在模块顶层 import 本模块，
    但只跑解析/导出、不打印摘要的调用方不应为可选依赖付出启动开销。
    """
    global _RICH_CONSOLE
    if _RICH_CONSOLE is not None:
        return _RICH_CONSOLE
    if _stdout_wants_plain_text():
        _RICH_CONSOLE = _FallbackConsole()
        return _RICH_CONSOLE
    try:
        from rich.console import Console

        _RICH_CONSOLE = Console(
            highlight=False,
            markup=True,
            soft_wrap=False,
            # Windows 11 / Windows Terminal 支持 ANSI；rich 默认按 legacy
            # Windows 控制台处理会直接剥掉颜色，必须显式关闭。
            legacy_windows=False,
        )
    except Exception:
        _RICH_CONSOLE = _FallbackConsole()
    return _RICH_CONSOLE


def _print_to_stream(stream: IO[str], markup: str, plain: str) -> None:
    """将输出写到 stream：优先使用调用方给定的 plain，避免误删字面方括号。

    类别标签 ``[一般编译]`` 与级别符号 ``[E]`` 在结构上也是方括号文本；再用
    rich 的正则去剥 markup 会把它们一并删掉。
    """
    stripped = plain if plain else _strip_rich_markup(markup)
    stream.write(stripped)
    if not stripped.endswith("\n"):
        stream.write("\n")


def log_editor_jumps(entries: list[LogEntry], logger: logging.Logger | None = None, level: int = logging.INFO) -> None:
    logger = logger or logging.getLogger("pytexlogs")
    sorted_entries = sorted(entries, key=lambda e: (e.level.value, e.file, e.line))
    for e in sorted_entries:
        pathname = _display_path(str(e.file or ""), str(Path.cwd()))
        msg = f"{pathname}:{e.line}: {e.text}"
        logger.log(level, msg)


_FOOTER_ERROR_TEXT = "先修上面的 ERROR（按 file:line 定位）再重跑；只剩排版/字体警告且 PDF 正常时可继续。"
_FOOTER_OK_TEXT = "按 file:line 核对上面的警告；仅排版/字体类且 PDF 正常时可继续。"


def _footer_text(has_errors: bool = False) -> str:
    """返回页脚正文；语言切换走当前上下文的翻译函数。"""
    return _t(_FOOTER_ERROR_TEXT if has_errors else _FOOTER_OK_TEXT)


def format_footer(has_errors: bool = False, *, language: str | None = None) -> str:
    """统一的「下一步」页脚：只给动作，不重复计数。

    PyTeXMK 以前在摘要后自己拼「8 个警告、3 个错误，可运行 pytexmk -r」，
    与 pytexlogs 的摘要标题计数重复，还给出第二个出口。计数交给分组标题，
    页脚只保留一条可执行建议；没有 ERROR 时不再让人去修不存在的东西。

    language: 仅本次调用临时覆盖语言（zh/en），返回前恢复；``None`` 沿用
    当前上下文（``set_summary_language``）。显式指定语言时与 ``print_summary``
    一致：临时清空注入的 translate_fn，使用内置中英对照表，调用方不必再
    自己维护一份英文页脚。
    """
    if language is None:
        return _t("下一步：") + _footer_text(has_errors)
    lang_token = _formatter._LANG.set(language.lower())
    tfn_token = _formatter._TRANSLATE_FN.set(None)
    try:
        return _t("下一步：") + _footer_text(has_errors)
    finally:
        _formatter._LANG.reset(lang_token)
        _formatter._TRANSLATE_FN.reset(tfn_token)


def _format_footer_lines(
    has_errors: bool,
    width: int,
    text_len_fn: Callable[[str], int] | None = None,
) -> list[tuple[str, str]]:
    """返回 ``(markup, plain)`` 页脚行：0 列标签 + 8 列正文悬挂对齐。

    页脚是独立块，不再复用 hint 的 ``↳``；标签与正文连写，
    续行与正文起始列（标签宽度）对齐。
    """
    label = _t("下一步：")
    text = _footer_text(has_errors)
    prefix_plain = label
    chunks = _wrap_text(
        text,
        max(4, width - _measure(prefix_plain, text_len_fn)),
        text_len_fn,
    )
    first_plain = prefix_plain + chunks[0]
    first_markup = f"[bold {COLOR_GREEN}]{_markup_escape(label)}[/]{_markup_escape(chunks[0])}"
    result: list[tuple[str, str]] = [(first_markup, first_plain)]
    continuation = " " * _measure(prefix_plain, text_len_fn)
    for chunk in chunks[1:]:
        result.append((continuation + _markup_escape(chunk), continuation + chunk))
    return result


def print_summary(
    parsed_logs: list[ParsedLog],
    ref_change_report: str | None = None,
    non_quiet: bool = True,
    use_logger: bool = True,
    show_info: bool = False,
    ref_added_keys: list[str] | None = None,
    ref_removed_keys: list[str] | None = None,
    ref_total: int | None = None,
    ref_unchanged: int | None = None,
    ref_key_counts: dict[str, int] | None = None,
    text_len_fn: Callable[[str], int] | None = None,
    *,
    language: str | None = None,
    translate_fn: Callable[[str], str] | None = None,
    stream: IO[str] | None = None,
    max_entries: int | None = None,
    show_hints: bool = False,
    hint_style: str = "brief",
    show_footer: bool = True,
    jobname: str | None = None,
    root_file: str | None = None,
    width: int | None = None,
    top_boxes: int = 0,
    min_box_pt: float = 0.0,
    show_context: bool = False,
) -> str:
    """按类别/等级分组打印日志摘要并返回拼接字符串。

    Args:
        max_entries: 每个「等级 × 类别」分组最多展示的条目数；``None`` 或 ``0``
            表示全量（与 CLI ``--max-entries 0``、配置 ``max_entries = 0`` 同义）。
            超出部分折叠为一行「还有 N 条」，避免几十条 overfull 淹没真正的错误。
        show_hints: 是否为 ERROR/WARNING 条目追加一行可执行建议（见 :mod:`pytexlogs.hints`）。
        hint_style: ``"brief"``（默认）只输出一行说明；``"full"`` 追加完整排查步骤与命令，
            供 ``-r --verbose`` 或排障时使用。
        show_footer: 末尾是否打印独立的「下一步」块（分隔线 + 0 列标签）；调用方不应再自己拼计数。
        jobname: 可选项目 jobname，用于把 hint 里的 ``biber <jobname>`` 替换正确。
        root_file: 可选主 ``.tex`` 路径；子文件条目不能自己充当项目根文件。
        width: 版式宽度；``None`` 沿用 :data:`SUMMARY_TOTAL_LEN`（74）。PyTeXMK 等
            调用方可按自身控制台宽度传入，小于 ``MIN_SUMMARY_WIDTH`` 时自动收敛。
        top_boxes: 在摘要末尾追加「最宽盒子 Top N」；只有本次渲染包含
            ``typesetting`` 等级（即 ``--show-info``）时才生效，默认 0 保持旧版式。
        min_box_pt: ``top_boxes`` 排行时过滤 ``magnitude_pt`` 低于该值的条目；
            默认 0 表示不过滤。
        show_context: 在 ERROR 条目下折叠展示 ``Runaway argument?`` 等上下文行。
        language / translate_fn: 仅本次渲染临时覆盖当前上下文的语言/翻译函数；
            返回前恢复，线程或协程并发调用不会互相串语言。
    """
    lang_token: Any = None
    tfn_token: Any = None
    if language is not None or translate_fn is not None:
        lang_token = _formatter._LANG.set((language or _formatter._LANG.get()).lower())
        tfn_token = _formatter._TRANSLATE_FN.set(translate_fn)

    def _out(markup: str, plain: str) -> None:
        if stream is not None:
            _print_to_stream(stream, markup, plain)

    try:
        layout_width = resolve_summary_width(width)
        display_cwd = str(Path.cwd())
        grouped = _group_by(parsed_logs)
        output_lines: list[str] = []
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

        def emit(markup: str, plain: str, log_fn: Callable[[str], None] | None = None) -> None:
            """三路输出的唯一入口：logger / stream / rich console，同时记进返回值。

            0.5 把这套 if/elif/else 逐条复制了 12 处，任何一处忘改就会让终端与
            日志里的同一段内容不一致；收敛到这里后只有这一份分派逻辑。
            """
            output_lines.append(plain)
            if use_logger:
                (log_fn or logger.info)(plain)
            elif stream is not None:
                _out(markup, plain)
            else:
                console = _get_console()
                if isinstance(console, _FallbackConsole):
                    console.print(plain)
                else:
                    console.print(markup, width=layout_width)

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
                emit("", "")
            first_level = False

            level_meta = _LEVEL_DISPLAY[level]
            log_fn = _log_fn(level)
            level_title = _t(level_meta.title)
            title_plain = f"{level_title} · {total_entries}"
            head_markup, head_plain = _format_title_rule(title_plain, layout_width, level_meta.title_style, text_len_fn)
            emit(head_markup, head_plain, log_fn)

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
                emit(cat_markup, cat_plain, log_fn)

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
                        emit(f"[{COLOR_DIM}]{_markup_escape(more_plain)}[/]", more_plain, log_fn)
                        break

                    for entry_markup, entry_plain in _format_entry_lines(
                        entry,
                        display_cwd,
                        layout_width,
                        text_len_fn,
                        show_context=show_context,
                    ):
                        emit(entry_markup, entry_plain, log_fn)

                    if show_hints and level in ("error", "warning"):
                        from ..hints import hint_for_entry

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
                                emit(hint_markup, hint_plain)

        has_refs = bool(
            ref_change_report or ref_added_keys or ref_removed_keys or (ref_total and ref_total > 0) or ref_key_counts
        )
        if has_refs:
            if output_lines:
                emit("", "")
            emit(f"[{COLOR_DIM}]{'-' * layout_width}[/]", "-" * layout_width)

        if ref_change_report:
            emit(ref_change_report, ref_change_report)

        if ref_added_keys:
            ref_label = _t("参考文献")
            added_t = _t("新增")
            added_header = f"[{ref_label}] {added_t} {len(ref_added_keys)}:"
            added_block_markup = _format_ref_block(
                added_header,
                sorted(ref_added_keys),
                symbol_style=f"bold {COLOR_GREEN}",
                symbol="[+]",
                width=layout_width,
                indent="    ",
                text_len_fn=text_len_fn,
            )
            for line, plain in added_block_markup:
                emit(line, plain)

        if ref_removed_keys:
            ref_label = _t("参考文献")
            removed_t = _t("移除")
            removed_header = f"[{ref_label}] {removed_t} {len(ref_removed_keys)}:"
            removed_block_markup = _format_ref_block(
                removed_header,
                sorted(ref_removed_keys),
                symbol_style=f"bold {COLOR_ERROR}",
                symbol="[-]",
                width=layout_width,
                indent="    ",
                text_len_fn=text_len_fn,
            )
            for line, plain in removed_block_markup:
                emit(line, plain)

        if ref_total and ref_total > 0:
            ref_label = _t("参考文献")
            total_t = _t("共")
            unchanged_t = _t("未变动")
            pian_t = _t("篇")
            comma = _t("，")
            comma_sep = ", " if comma == "," else comma
            if pian_t:
                body = f"{total_t} {ref_total} {pian_t}{comma_sep}{unchanged_t} {ref_unchanged or 0} {pian_t}"
            else:
                body = f"{total_t} {ref_total}{comma_sep}{unchanged_t} {ref_unchanged or 0}"
            total_plain = f"    [{ref_label}] {body}"
            total_markup = f"[bold]    {_markup_escape(f'[{ref_label}]')} [/]{_markup_escape(body)}"
            emit(total_markup, total_plain)

        if ref_key_counts and len(ref_key_counts) > 0:
            top_block_markup = _format_top_cited(
                ref_key_counts,
                top_n=5,
                width=layout_width,
                text_len_fn=text_len_fn,
            )
            for line, plain in top_block_markup:
                emit(line, plain)

        if top_boxes > 0 and "typesetting" in levels_to_show:
            box_entries = [entry for cat in CATEGORY_ORDER for entry in grouped["typesetting"][cat]]
            for line, plain in _format_top_boxes(
                box_entries,
                top_n=top_boxes,
                width=layout_width,
                text_len_fn=text_len_fn,
                cwd=display_cwd,
                min_box_pt=min_box_pt,
            ):
                emit(line, plain)

        if show_footer:
            has_errors = any(grouped["error"][cat] for cat in CATEGORY_ORDER)
            last_is_rule = bool(output_lines and output_lines[-1] == "-" * layout_width)
            if not last_is_rule:
                if output_lines:
                    emit("", "")
                emit(f"[{COLOR_DIM}]{'-' * layout_width}[/]", "-" * layout_width)
            for footer_markup, footer_plain in _format_footer_lines(has_errors, layout_width, text_len_fn):
                emit(footer_markup, footer_plain)

        return "\n".join(output_lines)
    finally:
        if lang_token is not None:
            _formatter._LANG.reset(lang_token)
        if tfn_token is not None:
            _formatter._TRANSLATE_FN.reset(tfn_token)


def print_report_summary(
    reports: list[ToolResultReport],
    *args: Any,
    **kwargs: Any,
) -> str:
    """直接接收报告模型（``ToolResultReport``）的摘要入口。

    旧 ``print_summary`` 仍接收 ``ParsedLog``；本函数只负责把报告条目归一成
    展示条目，参数原样透传，保证 engine/CLI 不再各自复制转换逻辑。
    """
    return print_summary([_parsed_log_from_report(report) for report in reports], *args, **kwargs)


def _entry_as_log_entry(entry: LogEntry | ReportEntry) -> LogEntry:
    """把报告条目（字符串等级）归一成运行时条目（LogLevel 枚举）。"""
    if isinstance(entry, LogEntry):
        return entry
    return LogEntry(
        level=level_from_value(entry.level),
        file=entry.file or "",
        line=entry.line or 0,
        text=entry.text or "",
        error_pos_text=entry.error_pos_text or "",
        rule_id=entry.rule_id,
        line_end=entry.line_end,
        page=entry.page,
        metrics=entry.metrics,
        context=entry.context,
    )


def _parsed_log_from_entries(
    entries: list[LogEntry | ReportEntry],
    *,
    tool_name: str = "",
    category: str = "",
    importance: str = "low",
    source_path: str = "",
) -> ParsedLog:
    return ParsedLog(
        entries=[_entry_as_log_entry(entry) for entry in entries],
        tool_name=tool_name,
        category=category,
        importance=importance,  # type: ignore[arg-type]
        source_path=source_path,
    )


def _parsed_log_from_report(result: ToolResultReport) -> ParsedLog:
    """把 ``ToolResultReport`` 归一成 ``ParsedLog``。"""
    return _parsed_log_from_entries(
        result.entries,
        tool_name=result.tool_name,
        category=result.category,
        importance=result.importance,
        source_path=result.source_path or "",
    )


def _parsed_log_from_result(result: ToolResult) -> ParsedLog:
    """把 ``ToolResult`` 归一成 ``ParsedLog``，供摘要打印复用。"""
    stats = {"entries_count": result.stats.entries_count, **result.stats.stats}
    return ParsedLog(
        entries=list(result.entries),
        tool_name=result.tool_name,
        category=result.category,
        importance=result.importance,
        source_path=result.source_path,
        stats=stats,
    )


def show_log_entries(
    entries_or_parsed_logs: Any,
    use_logger: bool = True,
    show_info: bool = False,
    non_quiet: bool = True,
    text_len_fn: Callable[[str], int] | None = None,
    *,
    language: str | None = None,
    translate_fn: Callable[[str], str] | None = None,
    width: int | None = None,
) -> None:
    if language is not None:
        _formatter.set_summary_language(language, translate_fn=translate_fn)
    parsed_logs: list[ParsedLog]
    if isinstance(entries_or_parsed_logs, ToolResultReport):
        parsed_logs = [_parsed_log_from_report(entries_or_parsed_logs)]
    elif isinstance(entries_or_parsed_logs, ToolResult):
        parsed_logs = [_parsed_log_from_result(entries_or_parsed_logs)]
    elif isinstance(entries_or_parsed_logs, ParsedLog):
        parsed_logs = [entries_or_parsed_logs]
    elif isinstance(entries_or_parsed_logs, list):
        parsed_logs = []
        loose_entries: list[LogEntry | ReportEntry] = []
        for item in entries_or_parsed_logs:
            if isinstance(item, ParsedLog):
                parsed_logs.append(item)
            elif isinstance(item, ToolResultReport):
                parsed_logs.append(_parsed_log_from_report(item))
            elif isinstance(item, ToolResult):
                parsed_logs.append(_parsed_log_from_result(item))
            elif isinstance(item, (LogEntry, ReportEntry)):
                loose_entries.append(item)
            else:
                raise TypeError(
                    "show_log_entries 列表项不支持 "
                    f"{type(item).__name__}；支持 ParsedLog / ToolResult / "
                    "ToolResultReport / LogEntry / ReportEntry"
                )
        if loose_entries:
            parsed_logs.append(_parsed_log_from_entries(loose_entries))
    elif isinstance(entries_or_parsed_logs, (LogEntry, ReportEntry)):
        parsed_logs = [_parsed_log_from_entries([entries_or_parsed_logs])]
    else:
        raise TypeError(
            "show_log_entries 不支持 "
            f"{type(entries_or_parsed_logs).__name__}；支持 ParsedLog / ToolResult / "
            "ToolResultReport / LogEntry / ReportEntry / 上述列表"
        )
    print_summary(
        parsed_logs=parsed_logs,
        use_logger=use_logger,
        non_quiet=non_quiet,
        show_info=show_info,
        ref_change_report=None,
        ref_added_keys=None,
        ref_removed_keys=None,
        ref_total=None,
        ref_unchanged=None,
        ref_key_counts=None,
        text_len_fn=text_len_fn,
        width=width,
    )
