"""纯配置校验：只校验并抛出 ``ConfigError``，不打印、不碰终端。

校验失败的文案语言由 ``lang``（zh/en）决定；退出码/终端收口归 CLI 边界。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .model import ALLOWED_IGNORE_KEYS, ConfigError, IgnoreSpec

SEVERITIES = frozenset({"error", "warning", "info", "all", "error+warning"})
FAIL_ON = frozenset({"error", "warning"})


def _config_msg(zh: str, en: str, lang: str) -> str:
    """按语言选择配置错误文案；默认 zh 保持既有行为。"""
    return en if lang == "en" else zh


def parse_ignore(path: Path, raw: Any, lang: str = "zh") -> tuple[IgnoreSpec, ...]:
    """解析 ``ignore`` 表数组；非法结构抛 :class:`ConfigError`。"""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ConfigError(
            _config_msg(
                f"{path}: ignore 必须是表数组（[[tool.pytexlogs.ignore]]）",
                f"{path}: ignore must be an array of tables ([[tool.pytexlogs.ignore]])",
                lang,
            )
        )
    rules: list[IgnoreSpec] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConfigError(
                _config_msg(
                    f"{path}: ignore[{index}] 必须是表",
                    f"{path}: ignore[{index}] must be a table",
                    lang,
                )
            )
        unknown = set(item) - ALLOWED_IGNORE_KEYS
        if unknown:
            raise ConfigError(
                _config_msg(
                    f"{path}: ignore[{index}] 含未知字段 {sorted(unknown)}",
                    f"{path}: ignore[{index}] has unknown fields {sorted(unknown)}",
                    lang,
                )
            )
        values: dict[str, str | None] = {}
        for key in ALLOWED_IGNORE_KEYS:
            value = item.get(key)
            if value is None:
                values[key] = None
            elif isinstance(value, str) and value:
                values[key] = value
            else:
                raise ConfigError(
                    _config_msg(
                        f"{path}: ignore[{index}].{key} 必须是非空字符串",
                        f"{path}: ignore[{index}].{key} must be a non-empty string",
                        lang,
                    )
                )
        rule = IgnoreSpec(**values)
        if rule.is_empty():
            raise ConfigError(
                _config_msg(
                    f"{path}: ignore[{index}] 至少要填 rule/file/text/tool 之一",
                    f"{path}: ignore[{index}] needs at least one of rule/file/text/tool",
                    lang,
                )
            )
        if rule.text:
            try:
                re.compile(rule.text)
            except re.error as exc:
                raise ConfigError(
                    _config_msg(
                        f"{path}: ignore[{index}].text 正则非法：{exc}",
                        f"{path}: ignore[{index}].text is not a valid regex: {exc}",
                        lang,
                    )
                ) from exc
        rules.append(rule)
    return tuple(rules)


def _check_non_neg_int(value: Any, field: str, path: Path, lang: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ConfigError(
            _config_msg(
                f"{path}: {field} 必须是非负整数",
                f"{path}: {field} must be a non-negative integer",
                lang,
            )
        )
    return value


def validate_scalars(section: dict[str, Any], path: Path, lang: str = "zh") -> dict[str, Any]:
    """校验并归一化顶层标量字段；返回未解析路径的原始归一化值。

    返回键：``lang / width / severity / fail_on / max_entries / max_warnings /
    max_non_error / max_rule``。路径型字段 ``baseline`` 由加载器解析。
    """
    lang_value = section.get("lang")
    if lang_value is not None and (not isinstance(lang_value, str) or lang_value not in ("zh", "en")):
        raise ConfigError(_config_msg(f"{path}: lang 只能是 zh / en", f"{path}: lang must be zh / en", lang))

    width = section.get("width")
    if width is not None and (not isinstance(width, int) or isinstance(width, bool) or width < 1):
        raise ConfigError(_config_msg(f"{path}: width 必须是正整数", f"{path}: width must be a positive integer", lang))

    severity = section.get("severity")
    if severity is not None and (not isinstance(severity, str) or severity not in SEVERITIES):
        raise ConfigError(
            _config_msg(
                f"{path}: severity 只能是 {sorted(SEVERITIES)}",
                f"{path}: severity must be one of {sorted(SEVERITIES)}",
                lang,
            )
        )

    fail_on = section.get("fail_on")
    if fail_on is not None and (not isinstance(fail_on, str) or fail_on not in FAIL_ON):
        raise ConfigError(
            _config_msg(
                f"{path}: fail_on 只能是 error / warning",
                f"{path}: fail_on must be error / warning",
                lang,
            )
        )

    max_entries = _check_non_neg_int(section.get("max_entries"), "max_entries", path, lang)
    max_warnings = _check_non_neg_int(section.get("max_warnings"), "max_warnings", path, lang)
    max_non_error = _check_non_neg_int(section.get("max_non_error"), "max_non_error", path, lang)

    max_rule_raw = section.get("max_rule")
    max_rule: tuple[tuple[str, int], ...] = ()
    if max_rule_raw is not None:
        if not isinstance(max_rule_raw, dict):
            raise ConfigError(
                _config_msg(
                    f"{path}: max_rule 必须是 [max_rule] 表（规则名 = 上限）",
                    f"{path}: max_rule must be a [max_rule] table (rule name = limit)",
                    lang,
                )
            )
        parsed_rules: list[tuple[str, int]] = []
        for rule_name, limit in max_rule_raw.items():
            if not isinstance(rule_name, str) or not rule_name:
                raise ConfigError(
                    _config_msg(
                        f"{path}: max_rule 的规则名必须是非空字符串",
                        f"{path}: max_rule rule names must be non-empty strings",
                        lang,
                    )
                )
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
                raise ConfigError(
                    _config_msg(
                        f"{path}: max_rule.{rule_name} 必须是非负整数",
                        f"{path}: max_rule.{rule_name} must be a non-negative integer",
                        lang,
                    )
                )
            parsed_rules.append((rule_name, limit))
        max_rule = tuple(parsed_rules)

    return {
        "lang": lang_value,
        "width": width,
        "severity": severity,
        "fail_on": fail_on,
        "max_entries": max_entries,
        "max_warnings": max_warnings,
        "max_non_error": max_non_error,
        "max_rule": max_rule,
    }
