"""PyTeXLogs 核心数据模型：日志等级、条目、解析结果、报告结构与工具结果。"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal

#: 严重程度排序：数字越小越严重（ERROR 最靠前）。
#: 定义在模块级而非每次比较时重建，避免排序时的字典构造开销。
_SEVERITY_RANK: dict[LogLevel, int]


class LogLevel(Enum):
    """日志等级枚举：错误/警告/信息/提示（排版、字体、图形、页面）。

    0.6.1 起 ``TYPESET`` 明确为"提示"（口径由用户确认），排序落在 ``INFO`` 之后：
    它既不该比 info 更严重，也不该被当成 warning 计入 CI 失败阈值。
    旧顺序 ``ERROR < WARNING < TYPESET < INFO`` 会让 ``min_level=INFO`` 的过滤
    把"提示"排在 info 前面，属于错得很巧的实现。
    """

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    TYPESET = "typesetting"
    FONT = "font"
    GRAPHIC = "graphic"
    PAGE = "page"

    @property
    def severity(self) -> int:
        """该等级的严重程度序号（0=最严重），用于排序与阈值过滤。"""
        return _SEVERITY_RANK[self]

    def __lt__(self, other: object) -> bool:
        """按严重程度比较两个 LogLevel 等级大小。"""
        if not isinstance(other, LogLevel):
            return NotImplemented
        return _SEVERITY_RANK[self] < _SEVERITY_RANK[other]


#: 用 declared order 生成排名：声明顺序即严重程度顺序，避免手写映射表写错。
_SEVERITY_RANK = {level: rank for rank, level in enumerate(LogLevel)}


@dataclass(slots=True)
class LogEntry:
    """单条日志条目数据结构：等级、文件、行号、文本、错误上下文。"""

    level: LogLevel
    file: str
    line: int
    text: str
    error_pos_text: str = ""
    #: 稳定诊断 ID（如 ``overfull_hbox``）；解析器能结构化判定时直接给，
    #: 否则留给报告层用 hints 规则回退填充。
    rule_id: str | None = None
    #: 段落型条目的行范围终点（``lines 10--14`` 的 14）；无范围时为 None。
    line_end: int | None = None
    #: ``\output`` 活跃期消息附带的页号；只有数字页号才记录。
    page: int | None = None
    #: 结构化数值（坏盒子：``kind`` / ``magnitude_pt`` / ``badness``）。
    metrics: dict[str, Any] | None = None
    #: 错误帧上下文（``Runaway argument?`` / ``<argument>`` / ``See the ...``）。
    context: str | None = None


class _EntryHolder:
    """``ParsedLog`` 与 ``ToolResult`` 共同的按等级筛选逻辑。

    两者字段不完全相同（``ParsedLog`` 无 ``stats`` 对象、``ToolResult`` 无
    ``category``），但 ``errors`` / ``warnings`` / ``info`` 三个属性的实现完全
    一致；抽到这里避免三份重复代码，也保证筛选口径永远同步。
    """

    #: 子类 dataclass 提供；这里只声明类型供检查器与读者参考。
    #: 注意：基类必须把 entries 放进 __slots__，否则子类的 slots=True 会失效
    #: （实例重新获得 __dict__，内存与访问开销都退化）。
    entries: list[LogEntry]

    __slots__ = ("entries",)

    def by_level(self, level: LogLevel) -> list[LogEntry]:
        """按等级筛选条目。"""
        return [e for e in self.entries if e.level == level]

    @property
    def errors(self) -> list[LogEntry]:
        """返回所有等级为 ERROR 的条目列表。"""
        return self.by_level(LogLevel.ERROR)

    @property
    def warnings(self) -> list[LogEntry]:
        """返回所有等级为 WARNING 的条目列表。"""
        return self.by_level(LogLevel.WARNING)

    @property
    def info(self) -> list[LogEntry]:
        """返回所有等级为 INFO 的条目列表。"""
        return self.by_level(LogLevel.INFO)


@dataclass(slots=True)
class ParsedLog(_EntryHolder):
    """解析后的日志结果：条目列表、原始文本、来源、工具名、统计。"""

    entries: list[LogEntry] = field(default_factory=list)
    raw_text: str = ""
    source_path: str = ""
    tool_name: str = ""
    category: str = ""
    importance: Literal["high", "medium", "low"] = "low"
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        """判断解析结果是否为空（无条目且无原始文本）。"""
        return not self.entries and not self.raw_text


class BaseLogParser(ABC):
    """日志解析器抽象基类：定义 parse/parse_file 接口与编码兜底读取。"""

    #: 解析结果是否只取决于日志文本本身。为 ``True`` 时 ``parse_file`` 会读写
    #: :mod:`pytexlogs.core.parse_cache` 的磁盘缓存；会额外读取同目录其它文件的
    #: 解析器（Biber 读 ``.bcf``、Glossaries 读兄弟日志）必须保持 ``False``。
    cacheable: bool = False

    def __init__(self, root_file: str | None = None) -> None:
        """初始化 BaseLogParser：缓存 root_file。"""
        self.root_file: str = root_file or ""
        self._resolved_paths: dict[str, str] = {}

    @abstractmethod
    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        """解析日志字符串，返回 ParsedLog（由子类实现）。"""
        ...

    def _normalize_raw_text(self, text: str) -> str:
        """解析前与缓存命中后共用的文本预处理钩子；默认不改写。"""
        return text

    @staticmethod
    def _same_stat(first: Any | None, second: Any | None) -> bool:
        """判断两次 stat 是否仍指向同一版本的日志内容。"""
        return (
            first is not None
            and second is not None
            and first.st_size == second.st_size
            and first.st_mtime_ns == second.st_mtime_ns
        )

    def parse_file(self, log_path: str | Path, root_file: str | None = None) -> ParsedLog:
        """读取日志文件并委托 parse 方法解析，多编码兜底。"""
        path = Path(log_path)
        if not path.is_file():
            return ParsedLog(source_path=str(path))
        root = root_file or self.root_file
        cache_id = f"{type(self).__module__}.{type(self).__qualname__}"
        cache_stat: Any | None = None
        text: str | None = None
        fingerprint: str | None = None
        if self.cacheable:
            try:
                cache_stat = path.stat()
            except OSError:
                cache_stat = None
        if self.cacheable and cache_stat is not None:
            from .parse_cache import content_fingerprint, load

            text = self._read_log_text(path)
            fingerprint = content_fingerprint(text)
            cached = load(
                path,
                root_file=root,
                parser_id=cache_id,
                stat_result=cache_stat,
                fingerprint=fingerprint,
            )
            if cached is not None:
                # 缓存不保存 raw_text：命中后仍按原逻辑读一次文件，并复用
                # 解析器的文本归一化，保证 CRLF/BOM 语义与冷解析一致。
                try:
                    after_read = path.stat()
                except OSError:
                    after_read = None
                if self._same_stat(cache_stat, after_read):
                    cached.raw_text = self._normalize_raw_text(text)
                    return cached
                # 文件在 stat 与读取之间发生变化：丢弃这次命中，按当前文本重解析；
                # 本轮不再写缓存，避免把“旧文本 + 新 stat”拼成一条错误缓存。
                cache_stat = None
                text = self._read_log_text(path)
                fingerprint = content_fingerprint(text)
        if text is None:
            text = self._read_log_text(path)
            if self.cacheable:
                from .parse_cache import content_fingerprint

                fingerprint = content_fingerprint(text)
        # 让解析器在 parse 期间能看到真实日志路径：Biber 用它找同目录 .bcf，
        # Glossaries 用它区分 .glg/.ilg，其它 parser 用它推导 source_path。
        self._source_path_hint = str(path)
        try:
            result = self.parse(text, root)
        finally:
            with suppress(AttributeError):
                delattr(self, "_source_path_hint")
        if result is None:
            raise TypeError(f"{type(self).__name__}.parse() 返回 None；必须返回 ParsedLog")
        result.source_path = str(path)
        if self.cacheable and cache_stat is not None:
            try:
                after_parse = path.stat()
            except OSError:
                after_parse = None
            if self._same_stat(cache_stat, after_parse):
                from .parse_cache import store

                store(
                    path,
                    root_file=root,
                    parser_id=cache_id,
                    result=result,
                    stat_result=cache_stat,
                    fingerprint=fingerprint,
                )
        return result

    def _read_log_text(self, log_path: str | Path) -> str:
        """读取日志文本；编码候选与兜底策略统一由 :func:`utils.encoding.read_log_text` 维护。

        ``utils.encoding`` 顶层会拉 ``logging``（约 14 ms），而它只在真正读文件时才
        需要；放到函数内，纯内存解析与 CLI 快速路径就不必付这笔导入成本。
        """
        from ..utils.encoding import read_log_text

        return read_log_text(log_path)


# --- 报告数据模型 ---

#: 报告 JSON 的 schema 版本（与状态文件 ``SCHEMA_VERSION`` 相互独立，各管一条版本轴）。
#: 单点定义，写盘与回读都从这里取，避免"写 1、读 1"两处字面量漂移。
#: 2：新增 ``pipeline.outcome``（旧报告回读为 ``unknown``，不破坏兼容）。
#: 3：新增构建诊断（``outcome_detail`` / ``log_available`` / ``log_file`` 等）与
#: 公开的 ``report_write`` 写盘结果；旧报告回读仍走默认值，不破坏兼容。
REPORT_SCHEMA_VERSION = 3

#: 报告层条目等级的可比较类型（兼容枚举与纯字符串两种来源）。
ReportLevelLike = LogLevel | str

#: 等级字符串 → LogLevel 的查找表（构建一次，避免每次筛选都重建字典）。
_LEVEL_LOOKUP: dict[str, LogLevel] = {lv.value: lv for lv in LogLevel}


def level_from_value(level_value: ReportLevelLike) -> LogLevel:
    """把等级值（枚举或字符串）归一化成 LogLevel；未知等级按 INFO 兜底。

    ``ReportEntry.level`` 存的是字符串（为了 JSON 兼容），而 ``ParsedLog`` 用的是
    ``LogLevel`` 枚举。两种模型对外暴露同一套 ``errors/warnings/info/by_level``
    口径，这里负责把两种输入都折成枚举。0.6.1 起公开导出，替代各处自建的
    ``{字符串: 枚举}`` 映射表（那些表正是把 font/graphic/page 压平成 info 的根源）。
    """
    if isinstance(level_value, LogLevel):
        return level_value
    return _LEVEL_LOOKUP.get(str(level_value), LogLevel.INFO)


#: 向后兼容的内部别名（同模块内旧调用点仍可用）。
_resolve_level = level_from_value


@dataclass(slots=True)
class ReportEntry:
    """单条日志条目，仅使用 JSON 兼容类型。"""

    level: str = "info"
    file: str | None = None
    line: int | None = None
    text: str = ""
    error_pos_text: str | None = None
    #: 稳定诊断 ID：SARIF ruleId、baseline 匹配、``--max-rule`` 都按它聚合。
    rule_id: str | None = None
    line_end: int | None = None
    page: int | None = None
    metrics: dict[str, Any] | None = None
    context: str | None = None

    @classmethod
    def from_log_entry(cls, entry: LogEntry) -> ReportEntry:
        """把运行时 ``LogEntry`` 折成报告条目（等级统一成字符串）。"""
        level = getattr(entry, "level", "info")
        level = getattr(level, "value", level)
        level_str = level_from_value(level).value
        line = getattr(entry, "line", None)
        if line is not None:
            try:
                line = int(line)
            except TypeError, ValueError:
                line = 0
        return cls(
            level=level_str,
            file=getattr(entry, "file", None) or None,
            line=line,
            text=getattr(entry, "text", "") or "",
            error_pos_text=getattr(entry, "error_pos_text", None) or None,
            rule_id=getattr(entry, "rule_id", None) or None,
            line_end=getattr(entry, "line_end", None),
            page=getattr(entry, "page", None),
            metrics=dict(getattr(entry, "metrics", None) or {}) or None,
            context=getattr(entry, "context", None) or None,
        )

    def to_log_entry(self) -> LogEntry:
        """还原为运行时 ``LogEntry``，并保留全部结构化字段。

        这是 PyTeXMK 等消费方替代手写 ``LogEntry(...)`` 的入口；不要在这里
        重新推断 ``rule_id`` 或丢弃 ``metrics/context``。
        """
        return LogEntry(
            level=level_from_value(self.level),
            file=self.file or "",
            line=self.line if self.line is not None else 0,
            text=self.text,
            error_pos_text=self.error_pos_text or "",
            rule_id=self.rule_id,
            line_end=self.line_end,
            page=self.page,
            metrics=dict(self.metrics) if self.metrics else None,
            context=self.context,
        )


def fill_report_rule_ids(entries: list[ReportEntry], tool_name: str) -> None:
    """补齐报告条目的稳定规则 ID；结构化识别优先于 hints 文本回退。"""
    if not entries:
        return
    from ..hints import rule_id_for_entry_text

    for entry in entries:
        if not entry.rule_id:
            entry.rule_id = rule_id_for_entry_text(
                entry.text,
                entry.error_pos_text or "",
                tool_name,
            )


@dataclass(slots=True)
class ToolResultReport:
    """单个工具的解析结果汇总。

    ``errors`` / ``warnings`` / ``info`` / ``by_level`` 与 :class:`ParsedLog`
    保持同一套口径，下游不必再自己按等级过滤 ``entries``。
    """

    tool_name: str = ""
    category: str = ""
    importance: str = "medium"
    source_path: str | None = None
    entries: list[ReportEntry] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    parse_exception: dict[str, str] | None = None
    #: 递归/批量输入下该结果所属的 jobname 与目录；单文件输入也填，
    #: 顶层报告的 jobname/auxdir 保持旧语义（第一个输入）。
    jobname: str = ""
    auxdir: str = ""
    #: 该 job 的构建结局与可用 ``.fls``；单文件输入保持 unknown / 空。
    outcome: str = "unknown"
    fls_file: str = ""

    def to_parsed_log(self, entries: Sequence[ReportEntry] | None = None) -> ParsedLog:
        """还原为 ``ParsedLog``；可选只转换调用方筛选后的条目子集。"""
        source_entries = self.entries if entries is None else list(entries)
        return ParsedLog(
            entries=[entry.to_log_entry() for entry in source_entries],
            source_path=self.source_path or "",
            tool_name=self.tool_name,
            category=self.category,
            importance=self.importance,  # type: ignore[arg-type]  # 报告层按同一 Literal 约束
            stats=dict(self.stats),
        )

    def by_level(self, level: ReportLevelLike) -> list[ReportEntry]:
        """按等级筛选条目（枚举或字符串均可）。"""
        wanted = _resolve_level(level).value
        return [e for e in self.entries if e.level == wanted]

    @property
    def errors(self) -> list[ReportEntry]:
        """所有 ERROR 级条目。"""
        return self.by_level(LogLevel.ERROR)

    @property
    def warnings(self) -> list[ReportEntry]:
        """所有 WARNING 级条目。"""
        return self.by_level(LogLevel.WARNING)

    @property
    def info(self) -> list[ReportEntry]:
        """所有 INFO 级条目。"""
        return self.by_level(LogLevel.INFO)

    @classmethod
    def from_parsed_log(cls, parsed: ParsedLog) -> ToolResultReport:
        """把运行时模型（枚举等级）折成报告模型（JSON 兼容等级）。

        两个模型的分工：``run_pipeline`` 产出报告模型（写盘/导出/CLI 聚合都
        用它），``easy.parse_log_file`` 产出运行时模型（单文件解析、展示层）。
        需要把单个 ``ParsedLog`` 并进报告列表时走这里——这是两套模型之间
        **唯一**的转换点，0.5 的 CLI 里原本还另抄了一份。
        """
        entries = [ReportEntry.from_log_entry(e) for e in parsed.entries]
        fill_report_rule_ids(entries, parsed.tool_name)
        error_count = sum(1 for e in entries if e.level == LogLevel.ERROR.value)
        warning_count = sum(1 for e in entries if e.level == LogLevel.WARNING.value)
        importance: str = "high" if error_count else "medium" if warning_count else parsed.importance
        # 保留 parser 产出的整日志统计（页数、未定义引用、盒子等），再按条目集合
        # 重算可推导字段（等级键 / errors_count / warnings_count / entries_count）。
        # 这样单文件入口与目录 pipeline 的 stats 键集合一致；局部 import 规避
        # core.stats 已在模块级导入 core.models 造成的循环导入。
        stats: dict[str, Any] = dict(parsed.stats)
        from .stats import recompute_stats

        recompute_stats(entries, stats)
        return cls(
            tool_name=parsed.tool_name,
            category=parsed.category,
            importance=importance,
            source_path=parsed.source_path or None,
            entries=entries,
            stats=stats,
        )

    @classmethod
    def from_tool_result(cls, result: Any) -> ToolResultReport:
        """把运行时 ``ToolResult`` 折成报告模型；旧调用方可继续用 ``from_parsed_log``。"""
        return result.to_report()


class ParseError(ValueError):
    """解析/反序列化阶段的预期内失败。

    用于「输入本身可读，但结构不符合解析契约」的场景：报告顶层/条目/baseline
    形状非法、上下文解析中断等。它继承 :class:`ValueError`，因此既有
    ``except ValueError`` 的调用方（CLI 退出码口径）无需改动即可继续捕获。

    区别于 :class:`TypeError`：后者表示调用方传了错误类型的编程错误；本异常只
    覆盖「预期内、可向用户解释」的输入问题。
    """


@dataclass(slots=True)
class ParseFailure:
    """一个解析/读取失败的步骤；用于 ``diagnostics_complete`` 的汇总。"""

    step: str
    error_type: str
    message: str
    log_file: str = ""


@dataclass(slots=True)
class PipelineMeta:
    """流水线执行元数据。"""

    total_steps: int = 0
    attempted_steps: int = 0
    skipped_steps: list[str] = field(default_factory=list)
    #: 解析阶段耗时（语义等同旧字段 ``duration_ms``，保留后者兼容旧消费方）
    duration_ms: int = 0
    #: 解析阶段；与 ``duration_ms`` 同值，名字更明确，便于分阶段相加
    parse_ms: int = 0
    #: 引用跟踪（aux/bcf + 缓存 diff）
    refs_ms: int = 0
    #: 本次是否执行引用跟踪；``include_references=False`` 时为 False。
    references_tracked: bool = True
    #: 终端汇总渲染（``print_summary``）
    render_ms: int = 0
    #: 未产生结果的 step → 原因（unregistered/no_log/consumed/duplicate/read_error/no_result）
    skipped_reasons: dict[str, str] = field(default_factory=dict)
    #: 解析器抛异常的 step（与 ``parse_exception`` 报告条目对应）
    errored_steps: list[str] = field(default_factory=list)
    #: 构建结局（compile 类日志汇总）：ok/fatal/no_output/truncated/unknown
    outcome: Literal["ok", "fatal", "no_output", "truncated", "unknown"] = "unknown"
    #: 各 step 的执行状态（ok / failed / skipped），由调用方（PyTeXMK）注入。
    step_status: dict[str, str] = field(default_factory=dict)
    #: 退出码非零的 step 名；即使没有日志也会生成 ``tool_failed`` 条目。
    failed_steps: list[str] = field(default_factory=list)
    #: 本次构建可用的 ``.fls`` 记录文件（``-recorder``）；无/过期时为空。
    fls_file: str = ""
    #: ``.fls`` 中当前已不存在的 INPUT/OUTPUT（只报告，不自动判失败）。
    fls_missing_inputs: list[str] = field(default_factory=list)
    fls_missing_outputs: list[str] = field(default_factory=list)
    #: 主日志是否存在且非空；旧报告加载后为 None（未知）。
    log_available: bool | None = None
    #: 主日志路径（存在时）。
    log_file: str = ""
    #: 是否所有诊断步骤都完成；无日志或解析/读取失败时为 False。
    diagnostics_complete: bool | None = None
    #: 解析/读取失败的步骤明细。
    parse_failures: list[ParseFailure] = field(default_factory=list)
    #: 构建结局的原始证据行（如 Output written / Fatal error），不做本地化。
    outcome_detail: str = ""


@dataclass(slots=True)
class ReferencesReport:
    """引用跟踪变化报告。"""

    current_keys: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    key_counts: dict[str, int] = field(default_factory=dict)
    top_cited: list[dict[str, Any]] = field(default_factory=list)
    #: 参考文献模式（bibtex/biber/unknown）
    mode: str = "unknown"
    #: 实际参与提取的 aux / bcf 文件（不存在时为空字符串）
    aux_file: str = ""
    bcf_file: str = ""
    #: ``ref_tracker_translate_fn`` 生成的人类可读差异摘要（空表示未跟踪/无摘要）
    summary: str = ""


@dataclass(slots=True)
class ConfigIgnoredReport:
    """配置忽略条目与抑制统计。"""

    ignore_patterns: list[str] = field(default_factory=list)
    suppressed_entries: list[ReportEntry] = field(default_factory=list)
    original_severity_counts: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(slots=True)
class ReportWriteResult:
    """报告写盘结果；替代旧的 ``custom_fields`` 私有键。"""

    attempted: bool = False
    path: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """是否确实写盘成功。"""
        return self.attempted and self.path is not None and self.error is None


@dataclass(slots=True)
class ParsedPipelineReport:
    """顶层流水线解析报告。"""

    schema_version: int = REPORT_SCHEMA_VERSION
    generated_at: str = field(default_factory=lambda: datetime.now(tz=UTC).isoformat())
    pytexmk_version: str = "unknown"
    jobname: str = ""
    root_file: str = ""
    auxdir: str = ""
    pipeline: PipelineMeta = field(default_factory=PipelineMeta)
    severity_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    tool_results: list[ToolResultReport] = field(default_factory=list)
    references: ReferencesReport = field(default_factory=ReferencesReport)
    config_ignored: ConfigIgnoredReport = field(default_factory=ConfigIgnoredReport)
    custom_fields: dict[str, Any] = field(default_factory=dict)
    report_write: ReportWriteResult = field(default_factory=ReportWriteResult)

    def to_parsed_logs(self) -> list[ParsedLog]:
        """把 ``tool_results`` 无损还原成 ``print_summary`` 可消费的列表。"""
        return [tool.to_parsed_log() for tool in self.tool_results]


# --- 工具结果模型 ---


@dataclass(slots=True)
class ToolResultStats:
    """单个解析结果的统计计数器结构。"""

    entries_count: int = 0
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ToolResult(_EntryHolder):
    """单个工具解析结果与条目聚合。"""

    tool_name: str = ""
    category: str = ""
    importance: Literal["high", "medium", "low"] = "low"
    source_path: str = ""
    raw_text: str = ""
    entries: list[LogEntry] = field(default_factory=list)
    stats: ToolResultStats = field(default_factory=ToolResultStats)

    @property
    def is_empty(self) -> bool:
        """判断 ToolResult 是否无任何条目。"""
        return not self.entries and not self.raw_text

    def to_report(self) -> ToolResultReport:
        """把运行时结果折成报告模型（统一转换点，替代各处手写的字典转换）。"""
        entries = [ReportEntry.from_log_entry(entry) for entry in self.entries]
        fill_report_rule_ids(entries, self.tool_name)
        stats = {"entries_count": self.stats.entries_count, **self.stats.stats}
        from .stats import recompute_stats

        recompute_stats(entries, stats)
        return ToolResultReport(
            tool_name=self.tool_name,
            category=self.category,
            importance=self.importance,
            source_path=self.source_path or None,
            entries=entries,
            stats=stats,
        )
