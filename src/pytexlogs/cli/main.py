"""CLI 主路由：解析参数、加载配置、按子命令分发。

领域流程（基线去重、预算评估、FLS 汇总、路径发现）在 ``core``，渲染分组在
``display``，命令编排与管线在 ``cli/commands`` 与 ``cli/_pipeline``；本模块只做
引导、配置回填和退出码兜底。
"""

from __future__ import annotations

import logging
import sys

from ..base.version import __version__
from ..core.models import LogLevel
from ._adapters import apply_project_config, mentions_option, subparser_for
from ._pipeline import _BaselineUnavailable, _ReportWriteError
from .args import _SEVERITY_LEVEL, build_parser
from .bootstrap import configure_logging
from .bootstrap import default_lang as _default_lang
from .views import _msg

__all__ = ["main"]

logger = logging.getLogger("pytexlogs.cli")


def main(argv: list[str] | None = None) -> int:
    """CLI 主函数：解析参数、执行子命令、返回退出码。"""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # 版本快速路径：绕开 argparse 构造与整条 CLI 导入图（engine/exporters/parser）。
    # 只匹配「唯一参数」场景，`check --version` 之类仍交给 argparse，行为完全一致；
    # 输出与 argparse 的 version action 逐字节相同（含换行、exit code 0）。
    if raw_argv == ["--version"]:
        sys.stdout.write(f"pytexlogs {__version__}\n")
        return 0

    configure_logging()
    parser = build_parser()
    try:
        # 裸路径（``pytexlogs main.log``）在解析前补成 ``check main.log``：
        # 顶层 parser 没有 paths 位置参数，否则会以 invalid choice 退出。
        # 用 parse_known_args 是为了把“子命令后的多余参数”错误交回子 parser，
        # 让 ``check --bad-flag`` 打印 check 的 help，而不是顶层 help。
        from .args import _normalize_argv

        args, extras = parser.parse_known_args(_normalize_argv(raw_argv))
        if extras:
            target = subparser_for(parser, getattr(args, "subcmd", None)) or parser
            target.error(f"unrecognized arguments: {' '.join(extras)}")
    except SystemExit as e:
        return int(e.code) if e.code is not None else 2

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
    apply_project_config(args, project_config, raw_argv)

    lang = getattr(args, "lang", None) or _default_lang()

    from ..display import set_summary_language

    set_summary_language(lang)

    subcmd = getattr(args, "subcmd", None)
    try:
        if subcmd == "diff":
            from .commands import diff

            return diff.run(args, lang)

        if subcmd == "explain":
            from .commands import explain

            return explain.run(args, lang)

        if subcmd is None:
            parser.print_help()
            return 0

        # 以下命令共用「收集 → 基线 → ignore → severity → 渲染」管线；这里只做
        # 输入层校验，具体编排见 commands/check|summary|export 与 _pipeline。
        paths = getattr(args, "paths", []) or []
        if paths.count("-") > 1:
            print(_msg("stdin_repeated", lang), file=sys.stderr)
            return 2

        max_entries = getattr(args, "max_entries", None)
        if max_entries is None:
            max_entries = 10
        # 负数没有可解释的语义（0 才是“不限制”），静默当成“一条都不展示”只会误导；
        # 配置侧对负数直接报 ConfigError，命令行这里保持同一口径。
        if max_entries < 0:
            print(_msg("max_entries_negative", lang), file=sys.stderr)
            return 2

        severity = getattr(args, "severity", "error+warning")
        min_level = _SEVERITY_LEVEL.get(severity, LogLevel.WARNING)
        top_boxes = getattr(args, "top_boxes", None)
        if top_boxes is None:
            top_boxes = 5
        # --top-boxes 只对文本摘要生效，且需要排版条目通过 severity 过滤；
        # 用户显式请求但当前 severity 必然让排行空转时，先提示而不是静默无输出。
        if (
            mentions_option(raw_argv, "--top-boxes")
            and top_boxes
            and getattr(args, "fmt", "text") == "text"
            and min_level.severity < LogLevel.TYPESET.severity
        ):
            print(_msg("top_boxes_hint", lang), file=sys.stderr)

        from .commands import check, export, summary

        if subcmd == "check":
            return check.run(args, lang, raw_argv)
        if subcmd == "summary":
            return summary.run(args, lang, raw_argv)
        if subcmd == "export":
            return export.run(args, lang, raw_argv)
        return 0
    except (_ReportWriteError, _BaselineUnavailable) as _exc:
        # 可读报错已在管线内写到 stderr，这里只转退出码 2，不再叠加通用诊断。
        return 2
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
