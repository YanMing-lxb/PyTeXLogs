"""R4：主题 B 回归——色板对齐 PyTeXMK 基础 ANSI 命名色，符号版式不变。"""

from __future__ import annotations

from pytexlogs.core import level_meta
from pytexlogs.core.level_meta import LEVEL_DISPLAY

#: 色板映射：等级 → MK 基础命名色（方案 B）。
EXPECTED_COLORS = {
    "COLOR_ERROR": "red",
    "COLOR_WARNING": "yellow",
    "COLOR_INFO": "blue",
    "COLOR_CYAN": "cyan",
    "COLOR_GREEN": "green",
    "COLOR_MUTED": "dim",
    "COLOR_DIM": "dim",
}

#: 符号与标题口径冻结：色板只换颜色，符号 / 纯文本版式不得改动。
EXPECTED_SYMBOLS = {
    "error": ("[E]", "错误汇总"),
    "warning": ("[W]", "警告汇总"),
    "info": ("[I]", "提示汇总"),
    "typesetting": ("[T]", "排版提示汇总"),
    "font": ("[F]", "字体提示汇总"),
    "graphic": ("[G]", "图形提示汇总"),
    "page": ("[P]", "页面提示汇总"),
}


def test_palette_uses_mk_named_colors() -> None:
    for attr, expected in EXPECTED_COLORS.items():
        assert getattr(level_meta, attr) == expected, attr

    # 分隔线强调色保留 MK 同款，不参与 ANSI 命名色对齐。
    assert level_meta.COLOR_ACCENT == "#d79921"


def test_level_symbols_and_titles_unchanged() -> None:
    for level, (symbol, title) in EXPECTED_SYMBOLS.items():
        meta = LEVEL_DISPLAY[level]
        assert meta.symbol_plain == symbol, level
        assert meta.title == title, level


def test_symbol_markup_carries_no_hex_color() -> None:
    """markup 只允许命名色 / dim，不再出现旧十六进制主题色。"""
    for meta in LEVEL_DISPLAY.values():
        assert "#" not in meta.symbol_markup, meta.symbol_markup


def test_theme_key_maps_main_levels_only() -> None:
    """主题键只覆盖 error/warning/info；其余等级无 MK 主题键，回退内置色值。"""
    assert LEVEL_DISPLAY["error"].theme_key == "error"
    assert LEVEL_DISPLAY["warning"].theme_key == "warning"
    assert LEVEL_DISPLAY["info"].theme_key == "info"
    for level in ("typesetting", "font", "graphic", "page"):
        assert LEVEL_DISPLAY[level].theme_key is None


def test_builtin_color_fallback_preserved() -> None:
    """主题键之外，title_style / symbol_markup 仍保留可独立渲染的内置色值。"""
    assert "red" in LEVEL_DISPLAY["error"].title_style
    assert "yellow" in LEVEL_DISPLAY["warning"].title_style
    assert "blue" in LEVEL_DISPLAY["info"].title_style
