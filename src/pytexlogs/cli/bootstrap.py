"""CLI 引导层：日志配置、TTY/颜色策略、控制台构造、默认语言探测。

只依赖标准库与可选 ``rich``；不触碰领域模型/解析器，``import`` 本模块不拉起
重依赖。命令调度与业务收集逻辑留在 :mod:`pytexlogs.cli.main`。
"""

from __future__ import annotations

import locale
import logging
import os
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("pytexlogs.cli")


def configure_logging() -> None:
    """CLI 入口配置一次 stderr 日志，保证异常至少有可见输出。

    handler 必须挂在 ``pytexlogs`` 根 logger 上：引擎/解析器用
    ``pytexlogs.core.*`` / ``pytexlogs.parsers.*``，挂在 ``pytexlogs.cli`` 上再
    ``propagate=False`` 会让它们的 debug/info 永远继承到 root 的 WARNING。
    """
    root = logging.getLogger("pytexlogs")
    level = logging.DEBUG if os.environ.get("PYTEXLOGS_DEBUG") else logging.WARNING
    if root.handlers:
        root.setLevel(level)
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


def stdout_is_tty() -> bool:
    """安全判断 stdout 是否为终端；异常流对象按非 TTY 处理。"""
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, ValueError) as _exc:  # pragma: no cover - 异常流对象
        return False


def rich_available() -> bool:
    """rich 仍是可选依赖；不可用时 CLI 必须无条件回落纯文本。"""
    try:
        import rich.console  # noqa: F401
    except Exception as exc:  # rich 可选依赖：探测失败按不可用处理
        logger.debug("rich availability probe failed after %s: %s", type(exc).__name__, exc)
        return False
    return True


def should_use_color(mode: str | None, fmt: str, output: Path | None) -> bool:
    """按 --color / NO_COLOR / FORCE_COLOR / TTY 决定文本摘要是否着色。

    - 非 text 格式与 --output 永远 plain（机器格式/落盘不能混 ANSI）。
    - always 优先于 NO_COLOR；auto 才看 NO_COLOR 与 TTY。
    - rich 缺失时即使 always 也回落 plain。
    """
    if fmt != "text" or output is not None:
        return False
    mode = (mode or "auto").lower()
    if mode == "never" or mode not in ("auto", "always"):
        return False
    if not rich_available():
        return False
    if mode == "always":
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR") not in (None, "", "0"):
        return True
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    return stdout_is_tty()


def build_console(width: int, *, force: bool) -> Any:
    """按彩色路径参数建一个 rich Console；调用方负责释放，模块内不缓存全局。"""
    from rich.console import Console

    return Console(
        highlight=False,
        markup=True,
        soft_wrap=False,
        width=width,
        force_terminal=True if force else None,
        color_system="truecolor" if force else None,
        no_color=False if force else None,
        # Windows Terminal 支持 ANSI；legacy_windows=True 会让 rich 剥掉
        # 所有样式，--color always 必须关闭它。
        legacy_windows=False,
    )


def default_lang() -> str:
    """按显式语言环境、系统 locale 选摘要语言，默认中文。

    ``PYTEXLOGS_LANG``/``LANG`` 的 ``en``/``zh`` 前缀是用户显式选择，优先于
    系统 locale；两者都没有明确选择时，只有英文 locale 才切到英文。
    """
    env = (os.environ.get("PYTEXLOGS_LANG") or os.environ.get("LANG") or "").lower()
    if env.startswith(("en", "zh")):
        return env[:2]
    try:
        sys_lang = locale.getlocale()[0] or ""
    except Exception as exc:  # locale 不可用时退回默认中文
        logger.debug("locale detection failed after %s: %s", type(exc).__name__, exc)
        sys_lang = ""
    if sys_lang.lower().startswith("en"):
        return "en"
    return "zh"
