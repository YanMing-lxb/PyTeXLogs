"""解析器注册中心：定义 LogParserSpec 与 LogParserRegistry。

用于按 step 名称或日志文件后缀匹配对应的 BaseLogParser 实现。
"""

import importlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Literal

from .models import BaseLogParser

logger = logging.getLogger(__name__)


def _load_latex() -> type[BaseLogParser]:
    from ..parsers.latex import LatexLogParser as Parser

    return Parser


def _load_bibtex() -> type[BaseLogParser]:
    from ..parsers.bibtex import BibtexParser as Parser

    return Parser


def _load_biber() -> type[BaseLogParser]:
    from ..parsers.biber import BiberParser as Parser

    return Parser


def _load_makeindex() -> type[BaseLogParser]:
    from ..parsers.makeindex import MakeindexParser as Parser

    return Parser


def _load_xindy() -> type[BaseLogParser]:
    from ..parsers.xindy import XindyParser as Parser

    return Parser


def _load_glossaries() -> type[BaseLogParser]:
    from ..parsers.glossaries import GlossariesParser as Parser

    return Parser


def _load_nomencl() -> type[BaseLogParser]:
    from ..parsers.nomencl import NomenclParser as Parser

    return Parser


def _load_pythontex() -> type[BaseLogParser]:
    from ..parsers.pythontex import PythontexParser as Parser

    return Parser


def _load_asymptote() -> type[BaseLogParser]:
    from ..parsers.asymptote import AsymptoteParser as Parser

    return Parser


def _load_minted() -> type[BaseLogParser]:
    from ..parsers.minted import MintedParser as Parser

    return Parser


#: 惰性 loader 在不提前导入 parser 的前提下，携带目标类名供告警/日志展示。
_LOADER_PARSER_NAMES: dict[Callable[[], type[BaseLogParser]], str] = {
    _load_latex: "LatexLogParser",
    _load_bibtex: "BibtexParser",
    _load_biber: "BiberParser",
    _load_makeindex: "MakeindexParser",
    _load_xindy: "XindyParser",
    _load_glossaries: "GlossariesParser",
    _load_nomencl: "NomenclParser",
    _load_pythontex: "PythontexParser",
    _load_asymptote: "AsymptoteParser",
    _load_minted: "MintedParser",
}


def _parser_label(spec: LogParserSpec) -> str:
    """日志/警告用的 parser 名称；不为了取名提前导入 lazy parser。"""
    if spec._parser_cls is not None:
        return spec._parser_cls.__name__
    if spec._parser_loader is not None:
        return _LOADER_PARSER_NAMES.get(spec._parser_loader, getattr(spec._parser_loader, "__name__", "<lazy>"))
    return "<unset>"


def _discover_first(
    jobname: str,
    auxdir: str | Path,
    *,
    suffix: str,
) -> Path | None:
    """优先找 ``jobname+suffix``，其次按文件名排序取首个同后缀文件。

    Asymptote / Minted 的产物不一定与主 jobname 同名（如 ``plot.asy``），
    规划阶段用 glob 判断存在，发现阶段必须用同一规则，否则会静默跳过。
    """
    aux = Path(auxdir)
    preferred = aux / f"{jobname}{suffix}"
    if preferred.is_file():
        return preferred
    try:
        candidates = sorted(p for p in aux.glob(f"*{suffix}") if p.is_file())
    except OSError:
        return None
    return candidates[0] if candidates else None


def _discover_biber(jobname: str, auxdir: str | Path) -> Path | None:
    """Biber 步骤优先找 ``.blg``；没有日志时退回 ``.bcf`` 统计输入。

    ``.bcf`` 是 biber 的 XML 控制文件，不是日志；只作为显式 discover
    的兜底路径，不再注册成通用 ``log_suffixes``。
    """
    aux = Path(auxdir)
    for suffix in (".blg", ".bcf"):
        candidate = aux / f"{jobname}{suffix}"
        if candidate.is_file():
            return candidate
    return None


@dataclass(slots=True, init=False)
class LogParserSpec:
    step_names: list[str]
    log_suffixes: list[str]
    category: str
    importance: Literal["high", "medium", "low"]
    _parser_cls: type[BaseLogParser] | None
    discover_hook: Callable[[str, Path], Path | None] | None
    _parser_loader: Callable[[], type[BaseLogParser]] | None

    def __init__(
        self,
        step_names: list[str],
        log_suffixes: list[str],
        category: str,
        importance: Literal["high", "medium", "low"],
        parser_cls: type[BaseLogParser] | None = None,
        discover_hook: Callable[[str, Path], Path | None] | None = None,
        parser_loader: Callable[[], type[BaseLogParser]] | None = None,
    ) -> None:
        self.step_names = step_names
        self.log_suffixes = log_suffixes
        self.category = category
        self.importance = importance
        self._parser_cls = parser_cls
        self.discover_hook = discover_hook
        self._parser_loader = parser_loader

    @property
    def parser_cls(self) -> type[BaseLogParser]:
        """兼容旧代码的 ``spec.parser_cls``；首次访问时才导入 parser。"""
        return self.resolve_parser_cls()

    @parser_cls.setter
    def parser_cls(self, value: type[BaseLogParser]) -> None:
        self._parser_cls = value

    def resolve_parser_cls(self) -> type[BaseLogParser]:
        """按需导入并缓存 parser 类；自定义 parser 仍可直接传 ``parser_cls``。"""
        if self._parser_cls is not None:
            return self._parser_cls
        if self._parser_loader is None:
            raise TypeError(f"step {self.step_names!r} 未提供 parser_cls 或 parser_loader")
        self._parser_cls = self._parser_loader()
        return self._parser_cls

    def default_discover(self, jobname: str, auxdir: str | Path) -> Path | None:
        aux = Path(auxdir)
        for suffix in self.log_suffixes:
            p = aux / f"{jobname}{suffix}"
            if p.is_file():
                return p
        return None


class LogParserRegistry:
    _default_instance: LogParserRegistry | None = None

    def __init__(self) -> None:
        self._step_to_spec: dict[str, LogParserSpec] = {}
        self._suffix_to_specs: dict[str, list[LogParserSpec]] = {}

    @classmethod
    def get_instance(cls) -> LogParserRegistry:
        """返回全局默认注册表（含内置解析器与第三方 entry point）。

        0.6.1 起本方法与 :meth:`get_default_registry` 等价：0.5 的 ``get_instance``
        返回过一个"什么都没注册"的空表，调用方 ``lookup()`` 全部落空却不会报错，
        属于静默失效的陷阱 API，故合并为单一入口。
        """
        return cls.get_default_registry()

    @classmethod
    def get_default_registry(cls) -> LogParserRegistry:
        if cls._default_instance is None:
            cls._default_instance = cls()
            cls._default_instance._register_defaults()
            cls._default_instance.load_entry_points()
        return cls._default_instance

    @classmethod
    def load_entry_points(cls, registry: LogParserRegistry | None = None) -> LogParserRegistry:
        # ``importlib.metadata`` 单次导入约 20 ms（还要拉 email/zipfile 等）。
        # 入口点发现只在真正建注册表时发生，放到函数内可让只做单文件解析的
        # 调用方（以及 CLI 的帮助/版本路径）不必为它付启动成本。
        # 注意：``importlib`` 本身仍留在模块顶层（它早已被解释器加载，成本为 0），
        # 这样测试里 patch ``registry.importlib.metadata`` 的写法保持可用。
        import importlib.metadata

        if registry is None:
            registry = cls()
        eps: list[importlib.metadata.EntryPoint] = []
        try:
            eps = list(importlib.metadata.entry_points(group="pytexlogs.parsers"))
        except TypeError:
            try:
                selected = importlib.metadata.entry_points().select(group="pytexlogs.parsers")
                eps = list(selected)
            except Exception as exc:
                logger.warning("无法获取 pytexlogs.parsers entry_points: %s", exc)
                return registry
        except Exception as exc:
            logger.warning("无法获取 pytexlogs.parsers entry_points: %s", exc)
            return registry
        for ep in eps:
            step_name = ep.name
            try:
                parser_cls = ep.load()
            except Exception as exc:
                logger.warning(
                    "pytexlogs.parsers entry_point %r 加载失败: %s",
                    step_name,
                    exc,
                )
                continue
            registry.register(step_name, parser_cls)
        return registry

    def _register_defaults(self) -> None:
        specs: list[LogParserSpec] = [
            LogParserSpec(
                step_names=["pdflatex", "xelatex", "lualatex", "latex"],
                log_suffixes=[".log"],
                category="compile",
                importance="high",
                parser_loader=_load_latex,
            ),
            LogParserSpec(
                step_names=["bibtex"],
                # 0.6.1：移除 .bcf —— 那是 biber 的构建控制文件（XML），bibtex 从不产出，
                # 挂在 bibtex 上会让 .bcf 成为"两个解析器争用的后缀"。
                log_suffixes=[".blg"],
                category="bibliography",
                importance="high",
                parser_loader=_load_bibtex,
            ),
            LogParserSpec(
                step_names=["biber"],
                # ``.bcf`` 不作为通用日志后缀注册；Biber 解析 .blg，只有缺 .blg
                # 时才通过 discover_hook 读取 .bcf 做 citekey 统计。
                log_suffixes=[".blg"],
                category="bibliography",
                importance="high",
                parser_loader=_load_biber,
                discover_hook=_discover_biber,
            ),
            LogParserSpec(
                step_names=["makeindex", "upmendex", "mendex"],
                log_suffixes=[".ilg"],
                category="index",
                importance="medium",
                parser_loader=_load_makeindex,
            ),
            LogParserSpec(
                step_names=["xindy", "texindy"],
                log_suffixes=[".glg", ".alg", ".slg", ".ilg", ".xlg"],
                category="index",
                importance="medium",
                parser_loader=_load_xindy,
            ),
            LogParserSpec(
                step_names=["makeglossaries", "glossaries"],
                log_suffixes=[".glg", ".alg", ".slg"],
                category="glossary",
                importance="medium",
                parser_loader=_load_glossaries,
            ),
            LogParserSpec(
                step_names=["nomencl"],
                log_suffixes=[".nlg"],
                category="glossary",
                importance="low",
                parser_loader=_load_nomencl,
            ),
            LogParserSpec(
                step_names=["pythontex"],
                log_suffixes=[".pytxcode"],
                category="code",
                importance="high",
                parser_loader=_load_pythontex,
            ),
            LogParserSpec(
                step_names=["asy", "asymptote"],
                log_suffixes=[".asy"],
                category="graphics",
                importance="medium",
                parser_loader=_load_asymptote,
                discover_hook=partial(_discover_first, suffix=".asy"),
            ),
            LogParserSpec(
                step_names=["minted"],
                log_suffixes=[".pygmented"],
                category="code",
                importance="medium",
                parser_loader=_load_minted,
                discover_hook=partial(_discover_first, suffix=".pygmented"),
            ),
        ]
        for spec in specs:
            self.register_spec(spec)

    def register_spec(self, spec: LogParserSpec) -> None:
        for step_name in spec.step_names:
            if step_name in self._step_to_spec:
                existing = self._step_to_spec[step_name]
                logger.warning(
                    "步骤 %r 已注册到 %s，将被 %s 覆盖",
                    step_name,
                    _parser_label(existing),
                    _parser_label(spec),
                )
            self._step_to_spec[step_name] = spec
        for suffix in spec.log_suffixes:
            if suffix not in self._suffix_to_specs:
                self._suffix_to_specs[suffix] = []
            self._suffix_to_specs[suffix].append(spec)

    def register(
        self,
        step_name: str,
        parser_cls: type[BaseLogParser],
        log_suffixes: list[str] | None = None,
        category: str | None = None,
        importance: Literal["high", "medium", "low"] | None = None,
    ) -> None:
        """注册一个外部解析器；未显式给元数据时沿用 parser 类属性。"""
        spec = LogParserSpec(
            step_names=[step_name],
            log_suffixes=log_suffixes or [],
            category=category or getattr(parser_cls, "category", "custom"),
            importance=importance or getattr(parser_cls, "importance", "low"),
            parser_cls=parser_cls,
        )
        self.register_spec(spec)

    def lookup(self, step_name: str) -> LogParserSpec | None:
        return self._step_to_spec.get(step_name)

    def lookup_by_suffix(self, suffix: str) -> list[LogParserSpec]:
        return list(self._suffix_to_specs.get(suffix, []))

    def all_suffixes(self) -> tuple[str, ...]:
        """返回全部已注册日志后缀，按长度倒序（便于最长后缀优先匹配）。"""
        return tuple(sorted(self._suffix_to_specs, key=len, reverse=True))

    def all_step_names(self) -> tuple[str, ...]:
        """返回全部已注册 step 名称（用于报错时列出可选值）。"""
        return tuple(self._step_to_spec)

    def find_spec_by_parser_cls(self, parser_cls: type[BaseLogParser]) -> LogParserSpec | None:
        """根据解析器类查找对应的 spec（必要时按需导入 lazy parser）。"""
        for spec in self._step_to_spec.values():
            if spec._parser_cls is parser_cls:
                return spec
            if spec._parser_cls is None and spec.resolve_parser_cls() is parser_cls:
                return spec
        return None


def load_entry_points(registry: LogParserRegistry | None = None) -> LogParserRegistry:
    return LogParserRegistry.load_entry_points(registry)
