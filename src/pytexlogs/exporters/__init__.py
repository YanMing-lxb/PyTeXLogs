"""PyTeXLogs 导出子包：JSON/CSV/SARIF 导出功能（惰性导出）.

三种格式的导出器互不依赖，CLI 一次只会用一种。这里用 PEP 562 惰性外观，
避免 `import pytexlogs.exporters`（以及只需要 `filter_by_level` 的调用方）
把 csv / sarif 两个模块一起拉起来。
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

__all__ = ["report_to_dict", "to_csv", "to_json", "to_sarif"]

#: 公共名字 → 所在子模块（相对本包）。
_LAZY: dict[str, str] = {
    "to_csv": "csv_exporter",
    "report_to_dict": "json_exporter",
    "to_json": "json_exporter",
    "to_sarif": "sarif_exporter",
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
    from .csv_exporter import to_csv
    from .json_exporter import report_to_dict, to_json
    from .sarif_exporter import to_sarif
