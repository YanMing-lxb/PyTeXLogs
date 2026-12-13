"""PyTeXLogs 导出子包：JSON 导出功能（惰性导出）.

JSON 导出器走 PEP 562 惰性外观，避免 `import pytexlogs.exporters` 把
未使用的子模块一起拉起来。
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

__all__ = ["report_to_dict", "to_json"]

#: 公共名字 → 所在子模块（相对本包）。
_LAZY: dict[str, str] = {
    "report_to_dict": "json",
    "to_json": "json",
}


def __getattr__(name: str) -> Any:
    """按需导入并缓存导出函数（PEP 562）。"""
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f".{module_name}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """让 ``dir()``/IDE 补全看到完整导出 API。"""
    return sorted(__all__)


if TYPE_CHECKING:  # pragma: no cover - 仅供类型检查器与 IDE 使用
    from .json import report_to_dict, to_json
