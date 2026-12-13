"""可选 rich 控制台构造：rich 为可选依赖，缺失/构造失败由调用方降级纯文本。

构造函数本身不在模块导入时 import rich，只在真正需要时按需导入，避免
纯解析/导出路径为终端渲染付出启动开销。
"""

from __future__ import annotations

from typing import Any


def build_rich_console(*, width: int | None, force_terminal: bool) -> Any:
    """按给定宽度与强制终端标志创建一个 rich Console；rich 导入失败时向上抛出。

    调用方负责捕获导入/构造异常并回退纯文本 sink。
    """
    from rich.console import Console

    return Console(
        highlight=False,
        markup=True,
        soft_wrap=False,
        # Windows 11 / Windows Terminal 支持 ANSI；rich 默认按 legacy Windows
        # 控制台处理会直接剥掉颜色，必须显式关闭。
        legacy_windows=False,
        width=width,
        force_terminal=force_terminal,
    )
