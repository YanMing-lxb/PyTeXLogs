"""CLI 轻量启动器：先处理 ``--version``，再为其余命令开启 PEP 810 惰性导入。

`pytexlogs --version` 只需要版本号，因此这里在导入 ``cli.main`` 之前就直接输出，
把这条路径的导入面压缩到 ``pytexlogs`` + ``pytexlogs.base.version``。

其余命令在 ``sys.set_lazy_imports("all")`` 下运行：模块顶层的 ``import`` 会被
推迟到真正访问属性时执行，从而让 ``--help``、``check`` 这类命令不必为用不到的
导出器/显示层付启动成本。该接口由 Python 3.15 提供，缺失时静默退回急切导入。

设置 ``PYTEXLOGS_NO_LAZY_IMPORTS=1`` 可关闭惰性导入，用于排查循环导入或
延迟初始化相关的疑难问题（等价于改造前的行为）。
"""

from __future__ import annotations

import os
import sys

from .base.version import __version__

__all__ = ["main"]


def _enable_lazy_imports() -> bool:
    """开启全局惰性导入；解释器不支持或用户禁用时返回 False。"""
    if os.environ.get("PYTEXLOGS_NO_LAZY_IMPORTS"):
        return False
    setter = getattr(sys, "set_lazy_imports", None)
    if setter is None:  # pragma: no cover - Python < 3.15
        return False
    try:
        setter("all")
    except (ValueError, TypeError) as _exc:  # pragma: no cover - 解释器接口变动
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    """控制台入口：``--version`` 走快速路径，其余交给 ``cli.main``。

    只有当 ``argv`` 为 ``None``（真正的命令行调用）时才开启全局惰性导入，
    避免测试或库内以 ``main([...])`` 形式调用时污染整个解释器的导入语义。
    """
    programmatic = argv is not None
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv == ["--version"]:
        sys.stdout.write(f"pytexlogs {__version__}\n")
        return 0
    if not programmatic:
        _enable_lazy_imports()
    from .cli.main import main as _main

    return _main(raw_argv)
