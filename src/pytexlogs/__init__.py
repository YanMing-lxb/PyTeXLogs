"""pytexlogs 公共 API；下划线前缀模块为内部实现，外部禁止 import。.

Architecture rule (DO NOT BREAK):
  - 本包为「潜在独立第三方库 pytexlogs」：未来可直接整体复制到任意 Python 项目，作为顶级包 import。
  - **禁止使用双点级别的相对 import（任何跳出子包的 from <parent-pkg> ...）**，因为当它作为顶级包时上级目录不存在。
  - 禁止直接 import 上层调用方包的 language / version / config 等模块；
    外部依赖必须通过 run_pipeline 的可空参数注入（默认纯英文/unknown）。
  - 禁止在本包外新建 `log_parser.py` 薄转发文件；所有外部使用必须走本 __all__ 列表中的公共 API。

惰性导出（0.6.5 起）：
  本模块只急切导入 ``version``，其余名字通过 PEP 562 ``__getattr__`` 按需加载。
  这样 ``import pytexlogs`` 不再为 ``--version`` / 帮助页付出全部模块的导入成本，
  而 ``from pytexlogs import X`` 与属性访问的语义保持不变（首次访问时导入并缓存）。
  新增公共名字时，必须同时补进 ``__all__`` 与 ``_LAZY``，否则访问会抛 AttributeError。
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from .base.version import __version__

__all__ = [
    "__version__",
    "BIBER_WARNING_HINTS",
    "BIBTEX_ERROR_HINTS",
    "CATEGORY_LABEL",
    "CATEGORY_ORDER",
    "IMPORTANCE_LABEL",
    "LATEX_LOG_HINTS",
    "LEVEL_DISPLAY",
    "LEVEL_LABEL",
    "LEVEL_NAME",
    "LEVEL_ORDER",
    "PROJECT_STATE_FILENAME",
    "REPORT_FILENAME_TEMPLATE",
    "SCHEMA_VERSION",
    "AsymptoteParser",
    "BaseLogParser",
    "BiberParser",
    "BibtexParser",
    "ColorPolicy",
    "Config",
    "ConfigError",
    "config_fingerprint",
    "ConsoleSink",
    "GlossariesParser",
    "Hint",
    "IgnoreSpec",
    "LatexLogParser",
    "LineKind",
    "LogEntry",
    "LogLevel",
    "LogParserManager",
    "LogParserRegistry",
    "LogParserSpec",
    "LoggerSink",
    "MakeindexParser",
    "MintedParser",
    "NomenclParser",
    "ParsedLog",
    "ParsedPipelineReport",
    "ParseError",
    "ParseFailure",
    "PipelineMeta",
    "PlainSink",
    "ProjectStateStore",
    "PythontexParser",
    "RefChangeTracker",
    "RenderLine",
    "RenderSummary",
    "ReportWriteResult",
    "ToolResult",
    "ToolResultReport",
    "ToolResultStats",
    "XindyParser",
    "build_default_console",
    "detect_missing_package",
    "filter_severity",
    "find_config_file",
    "format_footer",
    "format_summary_ansi",
    "format_summary_markup",
    "format_summary_plain",
    "format_diagnostic_notice",
    "hint_for_entry",
    "hint_for_text",
    "load_entry_points",
    "load_report",
    "level_from_value",
    "load_config",
    "parse_auxdir",
    "parse_log_file",
    "parse_log_text",
    "plan_default_steps",
    "print_summary",
    "render_summary",
    "render_diagnostic_notice",
    "report_to_issues",
    "run_pipeline",
    "run_persisted_report",
    "set_summary_language",
    "sniff_bib_tool",
    "sniff_index_tool",
    "sniff_tex_engine",
    "to_json",
    "write_report",
]

#: 公共名字 → 所在子模块（相对本包）。按模块分组排列，便于审阅与新增。
_LAZY: dict[str, str] = {
    "run_pipeline": "core.engine",
    "run_persisted_report": "core.engine",
    "plan_default_steps": "core.logkind",
    "sniff_bib_tool": "core.logkind",
    "sniff_index_tool": "core.logkind",
    "sniff_tex_engine": "core.logkind",
    "LogParserManager": "core.manager",
    "BaseLogParser": "core.models",
    "LogEntry": "core.models",
    "LogLevel": "core.models",
    "ParsedLog": "core.models",
    "ParsedPipelineReport": "core.models",
    "ParseError": "core.models",
    "ParseFailure": "core.models",
    "PipelineMeta": "core.models",
    "REPORT_FILENAME_TEMPLATE": "core.models",
    "ReportWriteResult": "core.models",
    "ToolResult": "core.models",
    "ToolResultReport": "core.models",
    "ToolResultStats": "core.models",
    "level_from_value": "core.models",
    "report_to_issues": "core.models",
    "LEVEL_DISPLAY": "core.level_meta",
    "LEVEL_LABEL": "core.level_meta",
    "LEVEL_NAME": "core.level_meta",
    "LEVEL_ORDER": "core.level_meta",
    "RefChangeTracker": "core.refs",
    "LogParserRegistry": "core.registry",
    "LogParserSpec": "core.registry",
    "load_entry_points": "core.registry",
    "load_report": "core.report",
    "write_report": "core.report",
    "PROJECT_STATE_FILENAME": "core.state",
    "SCHEMA_VERSION": "core.state",
    "ProjectStateStore": "core.state",
    "Config": "config.model",
    "ConfigError": "config.model",
    "IgnoreSpec": "config.model",
    "find_config_file": "config.loader",
    "config_fingerprint": "config.loader",
    "load_config": "config.loader",
    "CATEGORY_LABEL": "display",
    "CATEGORY_ORDER": "display",
    "IMPORTANCE_LABEL": "display",
    "set_summary_language": "base.i18n",
    "ColorPolicy": "display.sinks",
    "ConsoleSink": "display.sinks",
    "LoggerSink": "display.sinks",
    "PlainSink": "display.sinks",
    "build_default_console": "display.sinks",
    "LineKind": "display.model",
    "RenderLine": "display.model",
    "RenderSummary": "display.model",
    "render_summary": "display.renderer",
    "format_footer": "display.printer",
    "format_summary_ansi": "display.printer",
    "format_summary_markup": "display.printer",
    "format_summary_plain": "display.printer",
    "format_diagnostic_notice": "display.printer",
    "render_diagnostic_notice": "display.printer",
    "print_summary": "display.printer",
    "filter_severity": "easy",
    "parse_auxdir": "easy",
    "parse_log_file": "easy",
    "parse_log_text": "easy",
    "to_json": "exporters",
    "Hint": "core.hints",
    "detect_missing_package": "core.hints",
    "hint_for_entry": "core.hints",
    "hint_for_text": "core.hints",
    "AsymptoteParser": "parsers.asymptote",
    "BIBER_WARNING_HINTS": "parsers.biber",
    "BiberParser": "parsers.biber",
    "BIBTEX_ERROR_HINTS": "parsers.bibtex",
    "BibtexParser": "parsers.bibtex",
    "GlossariesParser": "parsers.glossaries",
    "LATEX_LOG_HINTS": "parsers.latex",
    "LatexLogParser": "parsers.latex",
    "MakeindexParser": "parsers.makeindex",
    "MintedParser": "parsers.minted",
    "NomenclParser": "parsers.nomencl",
    "PythontexParser": "parsers.pythontex",
    "XindyParser": "parsers.xindy",
}


def __getattr__(name: str) -> Any:
    """按需导入并缓存公共名字（PEP 562）。

    未在 ``_LAZY`` 中登记的名字一律抛 ``AttributeError``，保持「拼错名字立刻报错」
    的直觉；解析成功后写回模块 ``globals()``，后续访问走普通属性查找。
    """
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f".{module_name}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """让 ``dir()``/IDE 补全看到完整公共 API，而不是只有已加载的名字。"""
    return sorted(__all__)


if TYPE_CHECKING:  # pragma: no cover - 仅供类型检查器与 IDE 使用
    from .config.loader import config_fingerprint, find_config_file, load_config
    from .config.model import Config, ConfigError, IgnoreSpec
    from .core.engine import run_persisted_report, run_pipeline
    from .core.hints import Hint, detect_missing_package, hint_for_entry, hint_for_text
    from .core.level_meta import LEVEL_DISPLAY, LEVEL_LABEL, LEVEL_NAME, LEVEL_ORDER
    from .core.logkind import (
        plan_default_steps,
        sniff_bib_tool,
        sniff_index_tool,
        sniff_tex_engine,
    )
    from .core.manager import LogParserManager
    from .core.models import (
        REPORT_FILENAME_TEMPLATE,
        BaseLogParser,
        LogEntry,
        LogLevel,
        ParsedLog,
        ParsedPipelineReport,
        ParseError,
        ParseFailure,
        PipelineMeta,
        ReportWriteResult,
        ToolResult,
        ToolResultReport,
        ToolResultStats,
        level_from_value,
        report_to_issues,
    )
    from .core.refs import RefChangeTracker
    from .core.registry import LogParserRegistry, LogParserSpec, load_entry_points
    from .core.report import load_report, write_report
    from .core.state import PROJECT_STATE_FILENAME, SCHEMA_VERSION, ProjectStateStore
    from .display import (
        CATEGORY_LABEL,
        CATEGORY_ORDER,
        IMPORTANCE_LABEL,
        ColorPolicy,
        ConsoleSink,
        LineKind,
        LoggerSink,
        PlainSink,
        RenderLine,
        RenderSummary,
        build_default_console,
        format_diagnostic_notice,
        format_footer,
        format_summary_ansi,
        format_summary_markup,
        format_summary_plain,
        print_summary,
        render_diagnostic_notice,
        render_summary,
        set_summary_language,
    )
    from .easy import filter_severity, parse_auxdir, parse_log_file, parse_log_text
    from .exporters import to_json
    from .parsers.asymptote import AsymptoteParser
    from .parsers.biber import BIBER_WARNING_HINTS, BiberParser
    from .parsers.bibtex import BIBTEX_ERROR_HINTS, BibtexParser
    from .parsers.glossaries import GlossariesParser
    from .parsers.latex import LATEX_LOG_HINTS, LatexLogParser
    from .parsers.makeindex import MakeindexParser
    from .parsers.minted import MintedParser
    from .parsers.nomencl import NomenclParser
    from .parsers.pythontex import PythontexParser
    from .parsers.xindy import XindyParser
