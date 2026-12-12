"""``pytexlogs.parsers`` 子包惰性导出契约。

0.6.5 起该子包用 PEP 562 ``__getattr__`` 按需加载：访问某个名字才导入对应模块，
并把解析器类/常量缓存到模块全局；未知名必须抛 ``AttributeError``，``__dir__``
与 ``__all__`` 保持一致。
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest

parsers = importlib.import_module("pytexlogs.parsers")


@pytest.mark.parametrize("name", parsers.__all__)
def test_lazy_export_resolves_each_all_name(name: str) -> None:
    value = getattr(parsers, name)
    assert value is not None
    # 第二次访问命中模块全局缓存，必须返回同一对象。
    assert getattr(parsers, name) is value


def test_unknown_name_raises_attribute_error() -> None:
    missing = "NotAParser"
    with pytest.raises(AttributeError):
        _ = getattr(parsers, missing)


def test_dir_matches_all() -> None:
    assert dir(parsers) == sorted(parsers.__all__)


def test_lazy_export_does_not_pollute_all_namespace() -> None:
    # 解析器类只在被访问后进入模块全局；``__all__`` 之外不应多出可访问名字。
    assert "NotAParser" not in dir(parsers)
    value: Any = parsers.BiberParser
    assert value.__name__ == "BiberParser"
