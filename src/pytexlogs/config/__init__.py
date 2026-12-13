"""配置子包：数据模型、纯校验、发现加载。

公共 API 沿用顶层 ``pytexlogs`` 转发的名字：``Config`` / ``ConfigError`` /
``IgnoreSpec`` / ``find_config_file`` / ``config_fingerprint`` / ``load_config``。
"""

from __future__ import annotations

from .loader import config_fingerprint, find_config_file, load_config
from .model import Config, ConfigError, IgnoreSpec

__all__ = [
    "Config",
    "ConfigError",
    "IgnoreSpec",
    "config_fingerprint",
    "find_config_file",
    "load_config",
]
