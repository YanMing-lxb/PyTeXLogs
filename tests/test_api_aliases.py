"""公共 API 表：0.6.0 起只保留真实名字，兼容别名必须不存在。"""

import importlib

import pytest

PUBLIC_API = [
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
    "config_fingerprint",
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
    "set_summary_language",
    "sniff_bib_tool",
    "sniff_index_tool",
    "sniff_tex_engine",
    "to_json",
    "write_report",
]

#: 0.5 及更早的兼容别名，以及 P1 阶段砍掉的公共出口；必须保持不存在。
REMOVED_ALIASES = [
    "run_log_pipeline",
    "Manager",
    "Registry",
    "Report",
    "to_csv",
    "to_sarif",
    "aggregate_stats",
    "filter_by_level",
    "format_editor_jumps",
    "log_editor_jumps",
    "run_demo",
    "ReportEntry",
]


@pytest.mark.parametrize("name", PUBLIC_API)
def test_public_symbols_exist(name):
    pkg = importlib.import_module("pytexlogs")
    assert getattr(pkg, name, None) is not None, f"公共 API 缺少 {name}"


@pytest.mark.parametrize("name", REMOVED_ALIASES)
def test_compat_aliases_are_gone(name):
    pkg = importlib.import_module("pytexlogs")
    assert not hasattr(pkg, name), f"{name} 应已删除"
    assert name not in pkg.__all__, f"{name} 不应出现在 __all__ 中"


def test_run_pipeline_is_not_wrapped():
    """run_pipeline 必须是 engine 里的真实函数，而不是别名包装。"""
    import pytexlogs as pkg
    from pytexlogs.core.engine import run_pipeline as engine_run_pipeline

    assert pkg.run_pipeline is engine_run_pipeline


def test_star_import_exposes_every_all_name():
    """`from pytexlogs import *` 必须把 __all__ 里的每个名字都带出来。"""
    import pytexlogs

    ns: dict[str, object] = {}
    exec("from pytexlogs import *", ns)
    for name in pytexlogs.__all__:
        assert getattr(pytexlogs, name, None) is not None, f"__all__ 中的 {name} 无法访问"
        assert name in ns, f"from pytexlogs import * 未带出 {name}"


def test_config_subpackage_forwards_fingerprint():
    """config 子包转发器必须与 loader 的公共名字保持一致。"""
    from pytexlogs import config as config_pkg
    from pytexlogs.config.loader import config_fingerprint as loader_fingerprint

    assert "config_fingerprint" in config_pkg.__all__
    assert config_pkg.config_fingerprint is loader_fingerprint
