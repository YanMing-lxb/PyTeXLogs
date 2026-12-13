"""hints 规则匹配缓存的回归测试。"""

from __future__ import annotations

from pytexlogs.core import hints


def test_raw_hint_is_cached_for_repeated_text() -> None:
    """同一文本重复查询只跑一次规则匹配，缓存命中后返回等价 Hint。"""
    text = "Undefined reference `sec:intro' on page 1"
    hints._hint_for_text_raw.cache_clear()

    first = hints._hint_for_text_raw(text, "latex")
    second = hints._hint_for_text_raw(text, "latex")

    assert first == second
    info = hints._hint_for_text_raw.cache_info()
    assert info.hits == 1
    assert info.misses == 1


def test_raw_hint_cache_key_includes_tool_name() -> None:
    """缓存键含 tool 维度：同一文本在不同工具下分别命中，不跨工具复用。"""
    text = "Package geometry Warning: Unknown option"
    hints._hint_for_text_raw.cache_clear()

    hints._hint_for_text_raw(text, "latex")
    hints._hint_for_text_raw(text, "biber")
    info = hints._hint_for_text_raw.cache_info()

    assert info.misses == 2
    assert info.hits == 0


def test_raw_hint_cache_returns_none_for_prose() -> None:
    """散文/空文本也走缓存，None 结果可复用。"""
    hints._hint_for_text_raw.cache_clear()
    assert hints._hint_for_text_raw("", "latex") is None
    assert hints._hint_for_text_raw("", "latex") is None
    assert hints._hint_for_text_raw.cache_info().hits == 1
