"""配置数据模型：``Config`` / ``IgnoreSpec`` 与 ``ConfigError``。

值对象不可变：``IgnoreSpec`` 用 ``frozen=True, slots=True``；``Config`` 是
解析后的项目配置（含可变阈值语义），保留原有可变结构。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..base.errors import PyTeXLogsError


class ConfigError(PyTeXLogsError, ValueError):
    """配置非法：调用方应打印信息并返回退出码 2。"""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(code, message)
        self.message = message


#: 配置中会被 ``run_pipeline`` 直接消费的源字段名；其余字段归 CLI / 门禁层
#: 解读（阈值、baseline 等），库通过 :meth:`Config.unsupported_fields` 告知消费方。
_PIPELINE_CONSUMED_KEYS = frozenset({"ignore", "lang", "width", "max_entries"})


@dataclass(frozen=True, slots=True)
class IgnoreSpec:
    """一条忽略规则；所有已填字段按 AND 匹配。"""

    rule: str | None = None
    file: str | None = None
    text: str | None = None
    tool: str | None = None

    def is_empty(self) -> bool:
        """是否所有条件都为空（空规则会吞掉全部条目，加载时应拒绝）。"""
        return not any((self.rule, self.file, self.text, self.tool))


@dataclass
class Config:
    """解析后的项目配置；``None`` 表示该项未配置。"""

    path: Path | None = None
    lang: str | None = None
    width: int | None = None
    severity: str | None = None
    fail_on: str | None = None
    baseline: Path | None = None
    max_entries: int | None = None  # 0 表示不限制，与 --max-entries 0 同义
    max_warnings: int | None = None
    max_rule: tuple[tuple[str, int], ...] = ()
    max_non_error: int | None = None
    ignore: tuple[IgnoreSpec, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ignore_specs(self) -> tuple[IgnoreSpec, ...]:
        """``ignore`` 的语义别名；与 ``run_pipeline`` 的 ``ignore_specs`` 同口径。"""
        return self.ignore

    def pipeline_kwargs(self) -> dict[str, Any]:
        """归一化成 ``run_pipeline`` 可直接接收的选项字典。

        只收录 pipeline 消费的字段；未配置的键不写入，避免覆盖调用方显式参数。
        字段名到 pipeline 参数名的映射由库维护，消费方不再自行换算。
        """
        kwargs: dict[str, Any] = {}
        if self.ignore:
            kwargs["ignore_specs"] = tuple(self.ignore)
        if self.lang is not None:
            kwargs["language"] = self.lang
        if self.width is not None:
            kwargs["summary_width"] = self.width
        if self.max_entries is not None:
            kwargs["summary_max_entries"] = self.max_entries
        return kwargs

    def unsupported_fields(self) -> tuple[str, ...]:
        """配置中存在、但 pipeline 不消费的字段（归 CLI / 门禁层解读）。"""
        present: list[str] = []
        for key in sorted(ALLOWED_KEYS - _PIPELINE_CONSUMED_KEYS):
            value = getattr(self, key)
            if value is not None and value != () and value != "":
                present.append(key)
        return tuple(present)


#: 顶层配置项白名单。
ALLOWED_KEYS = frozenset(
    {
        "lang",
        "width",
        "severity",
        "fail_on",
        "baseline",
        "ignore",
        "max_entries",
        "max_warnings",
        "max_rule",
        "max_non_error",
    }
)

#: 单条 ignore 规则的字段白名单。
ALLOWED_IGNORE_KEYS = frozenset({"rule", "file", "text", "tool"})
