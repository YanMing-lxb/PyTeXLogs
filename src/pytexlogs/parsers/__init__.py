"""PyTeXLogs 日志解析器子包：按需导出解析器类与常量。

0.6.5 起改为 PEP 562 惰性导出：导入 ``pytexlogs.parsers`` 不会一次性加载
Biber（XML）等重型解析器；真正访问某个名字时才导入对应模块。
"""

from importlib import import_module
from typing import Any

__all__ = [
    "BIBER_WARNING_HINTS",
    "BIBTEX_ERROR_HINTS",
    "LATEX_LOG_HINTS",
    "AsymptoteParser",
    "BiberParser",
    "BibtexParser",
    "GlossariesParser",
    "LatexLogParser",
    "MakeindexParser",
    "MintedParser",
    "NomenclParser",
    "PythontexParser",
    "XindyParser",
]

_EXPORTS: dict[str, tuple[str, str]] = {
    "BIBER_WARNING_HINTS": (".biber", "BIBER_WARNING_HINTS"),
    "BIBTEX_ERROR_HINTS": (".bibtex", "BIBTEX_ERROR_HINTS"),
    "LATEX_LOG_HINTS": (".latex", "LATEX_LOG_HINTS"),
    "AsymptoteParser": (".asymptote", "AsymptoteParser"),
    "BiberParser": (".biber", "BiberParser"),
    "BibtexParser": (".bibtex", "BibtexParser"),
    "GlossariesParser": (".glossaries", "GlossariesParser"),
    "LatexLogParser": (".latex", "LatexLogParser"),
    "MakeindexParser": (".makeindex", "MakeindexParser"),
    "MintedParser": (".minted", "MintedParser"),
    "NomenclParser": (".nomencl", "NomenclParser"),
    "PythontexParser": (".pythontex", "PythontexParser"),
    "XindyParser": (".xindy", "XindyParser"),
}


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    value = getattr(import_module(module_name, __name__), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(__all__)
