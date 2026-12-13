"""等级展示元数据的单一事实源。

一个等级对应的标题、符号、标题样式、日志通道以及终端色板只在这里定义一次；
展示层（renderer / formatter / sinks）只消费，不再各自持有映射表。新增等级时
只改本文件，避免漏改标题、符号或颜色某处。
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import LogLevel

#: 终端色板：对齐常见终端基础 ANSI 命名色（red/yellow/blue/cyan/green/dim），
#: 只在这里定义一次，rich 缺失时所有颜色都只存在于 markup 字符串里。
#: 辅助/弱化文字统一走 ``dim``；分隔线强调色保留 MK 同款的 #d79921。
COLOR_ERROR = "red"
COLOR_WARNING = "yellow"
COLOR_INFO = "blue"
COLOR_ACCENT = "#d79921"
COLOR_CYAN = "cyan"
COLOR_GREEN = "green"
COLOR_MUTED = "dim"
COLOR_DIM = "dim"


@dataclass(frozen=True, slots=True)
class LevelMeta:
    """一个等级的展示元数据：标题、短标签、符号、标题色与日志通道。

    ``theme_key`` 是外部 rich Theme 的样式键名（如 MK 主题的 ``error`` /
    ``warning`` / ``info``）；有主题的控制台可优先用键解析，缺失或无主题时
    回退到 ``title_style`` / ``symbol_markup`` 里保留的内置色值。无对应主题键
    的等级为 ``None``。
    """

    title: str
    short_label: str
    symbol_markup: str
    symbol_plain: str
    title_style: str
    logger_level: str
    theme_key: str | None = None


#: 等级展示的单一事实源；error/warning/info 保留红黄蓝，其余统一 dim 灰，
#: 避免同一段输出里出现四种弱对比色相。
LEVEL_DISPLAY: dict[str, LevelMeta] = {
    "error": LevelMeta(
        title="错误汇总",
        short_label="错误",
        symbol_markup=f"[bold {COLOR_ERROR}][E][/]",
        symbol_plain="[E]",
        title_style=f"bold {COLOR_ERROR}",
        logger_level="error",
        theme_key="error",
    ),
    "warning": LevelMeta(
        title="警告汇总",
        short_label="警告",
        symbol_markup=f"[bold {COLOR_WARNING}][W][/]",
        symbol_plain="[W]",
        title_style=f"bold {COLOR_WARNING}",
        logger_level="warning",
        theme_key="warning",
    ),
    "info": LevelMeta(
        title="提示汇总",
        short_label="提示",
        symbol_markup=f"[bold {COLOR_INFO}][I][/]",
        symbol_plain="[I]",
        title_style=f"bold {COLOR_INFO}",
        logger_level="info",
        theme_key="info",
    ),
    "typesetting": LevelMeta(
        title="排版提示汇总",
        short_label="排版提示",
        symbol_markup=f"[{COLOR_DIM}][T][/]",
        symbol_plain="[T]",
        title_style=COLOR_DIM,
        logger_level="info",
    ),
    "font": LevelMeta(
        title="字体提示汇总",
        short_label="字体提示",
        symbol_markup=f"[{COLOR_DIM}][F][/]",
        symbol_plain="[F]",
        title_style=COLOR_DIM,
        logger_level="info",
    ),
    "graphic": LevelMeta(
        title="图形提示汇总",
        short_label="图形提示",
        symbol_markup=f"[{COLOR_DIM}][G][/]",
        symbol_plain="[G]",
        title_style=COLOR_DIM,
        logger_level="info",
    ),
    "page": LevelMeta(
        title="页面提示汇总",
        short_label="页面提示",
        symbol_markup=f"[{COLOR_DIM}][P][/]",
        symbol_plain="[P]",
        title_style=COLOR_DIM,
        logger_level="info",
    ),
}

#: 展示分组顺序，与 ``LogLevel`` 枚举声明顺序（即 ``severity`` 严重度顺序）一致。
#: 条目排序一律走 ``LogLevel.severity``；本元组只用于分组/标题遍历，不要另抄一份顺序。
LEVEL_ORDER: tuple[str, ...] = tuple(LEVEL_DISPLAY)

#: 等级 → 短标签（报告 / 列表视图用；长标题见 ``LevelMeta.title``）。
#: 顺序与 ``LEVEL_ORDER`` 一致，避免消费方再抄一份等级名映射。
LEVEL_LABEL: dict[str, str] = {name: meta.short_label for name, meta in LEVEL_DISPLAY.items()}

#: 枚举 → 显示名，供分组做 O(1) 归组，避免每条 entry 扫全部等级。
LEVEL_NAME: dict[LogLevel, str] = {LogLevel(name): name for name in LEVEL_ORDER}
