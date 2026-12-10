"""PyTeXLogs CLI 子包（``main`` 走 PEP 562 惰性导出）。"""

from __future__ import annotations

import sys
import types
from typing import Any

__all__ = ["main"]


def _load_main() -> Any:
    """按需导入子模块并取出 ``main`` 函数。"""
    from importlib import import_module

    value = import_module(".main", __name__).main
    globals()["main"] = value
    return value


def __getattr__(name: str) -> Any:
    if name == "main":
        return _load_main()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _CliModule(types.ModuleType):
    """让包属性 ``main`` 始终是函数，即使子模块 ``cli.main`` 已被导入。

    ``import pytexlogs.cli.main`` 会由导入系统把包属性 ``main`` 指向子模块；
    若不做这层归一，``from pytexlogs.cli import main`` 会拿到 module 而不是
    可调用对象（0.6.4 的 eager 导入没有这个问题，惰性化后必须补上）。
    """

    def __getattribute__(self, name: str) -> Any:
        if name == "main":
            try:
                value = super().__getattribute__(name)
            except AttributeError:
                value = _load_main()
            if isinstance(value, types.ModuleType):
                value = value.main
                super().__setattr__("main", value)
            return value
        return super().__getattribute__(name)


sys.modules[__name__].__class__ = _CliModule
