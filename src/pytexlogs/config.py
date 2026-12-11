"""项目配置：发现、解析与校验 ``pytexlogs.toml`` / ``[tool.pytexlogs]``。"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["Config", "ConfigError", "IgnoreSpec", "load_config"]

_ALLOWED_KEYS = frozenset(
    {"lang", "width", "severity", "fail_on", "baseline", "ignore", "max_warnings", "max_rule", "max_non_error"}
)
_ALLOWED_IGNORE_KEYS = frozenset({"rule", "file", "text", "tool"})
_SEVERITIES = frozenset({"error", "warning", "info", "all", "error+warning"})
_FAIL_ON = frozenset({"error", "warning"})


class ConfigError(ValueError):
    """配置非法：调用方应打印信息并返回退出码 2。"""


@dataclass(frozen=True)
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
    max_warnings: int | None = None
    max_rule: tuple[tuple[str, int], ...] = ()
    max_non_error: int | None = None
    ignore: tuple[IgnoreSpec, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)


def _extract_section(path: Path, data: dict[str, Any]) -> dict[str, Any]:
    if path.name == "pyproject.toml":
        tool = data.get("tool")
        section = tool.get("pytexlogs") if isinstance(tool, dict) else None
        if not isinstance(section, dict):
            raise ConfigError(f"{path}: 缺少 [tool.pytexlogs] 段")
        return section
    tool = data.get("tool")
    if isinstance(tool, dict) and isinstance(tool.get("pytexlogs"), dict):
        return tool["pytexlogs"]
    return data


def _parse_ignore(path: Path, raw: Any) -> tuple[IgnoreSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ConfigError(f"{path}: ignore 必须是表数组（[[tool.pytexlogs.ignore]]）")
    rules: list[IgnoreSpec] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: ignore[{index}] 必须是表")
        unknown = set(item) - _ALLOWED_IGNORE_KEYS
        if unknown:
            raise ConfigError(f"{path}: ignore[{index}] 含未知字段 {sorted(unknown)}")
        values: dict[str, str | None] = {}
        for key in _ALLOWED_IGNORE_KEYS:
            value = item.get(key)
            if value is None:
                values[key] = None
            elif isinstance(value, str) and value:
                values[key] = value
            else:
                raise ConfigError(f"{path}: ignore[{index}].{key} 必须是非空字符串")
        rule = IgnoreSpec(**values)
        if rule.is_empty():
            raise ConfigError(f"{path}: ignore[{index}] 至少要填 rule/file/text/tool 之一")
        if rule.text:
            try:
                re.compile(rule.text)
            except re.error as exc:
                raise ConfigError(f"{path}: ignore[{index}].text 正则非法：{exc}") from exc
        rules.append(rule)
    return tuple(rules)


def _load_file(path: Path) -> Config:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"{path}: 无法读取配置：{exc}") from exc
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: TOML 语法错误：{exc}") from exc
    section = _extract_section(path, data)
    unknown = set(section) - _ALLOWED_KEYS
    warnings: list[str] = []
    if unknown:
        warnings.append(f"warning: {path}: 忽略未知配置项 {sorted(unknown)}")

    lang = section.get("lang")
    if lang is not None and (not isinstance(lang, str) or lang not in ("zh", "en")):
        raise ConfigError(f"{path}: lang 只能是 zh / en")
    width = section.get("width")
    if width is not None and (not isinstance(width, int) or isinstance(width, bool) or width < 1):
        raise ConfigError(f"{path}: width 必须是正整数")
    severity = section.get("severity")
    if severity is not None and (not isinstance(severity, str) or severity not in _SEVERITIES):
        raise ConfigError(f"{path}: severity 只能是 {sorted(_SEVERITIES)}")
    fail_on = section.get("fail_on")
    if fail_on is not None and (not isinstance(fail_on, str) or fail_on not in _FAIL_ON):
        raise ConfigError(f"{path}: fail_on 只能是 error / warning")

    baseline_raw = section.get("baseline")
    baseline: Path | None = None
    if baseline_raw is not None:
        if not isinstance(baseline_raw, str) or not baseline_raw:
            raise ConfigError(f"{path}: baseline 必须是非空路径字符串")
        baseline = (path.parent / baseline_raw).resolve()

    max_warnings = section.get("max_warnings")
    if max_warnings is not None and (
        not isinstance(max_warnings, int) or isinstance(max_warnings, bool) or max_warnings < 0
    ):
        raise ConfigError(f"{path}: max_warnings 必须是非负整数")

    max_non_error = section.get("max_non_error")
    if max_non_error is not None and (
        not isinstance(max_non_error, int) or isinstance(max_non_error, bool) or max_non_error < 0
    ):
        raise ConfigError(f"{path}: max_non_error 必须是非负整数")

    max_rule_raw = section.get("max_rule")
    max_rule: tuple[tuple[str, int], ...] = ()
    if max_rule_raw is not None:
        if not isinstance(max_rule_raw, dict):
            raise ConfigError(f"{path}: max_rule 必须是 [max_rule] 表（规则名 = 上限）")
        parsed_rules: list[tuple[str, int]] = []
        for rule_name, limit in max_rule_raw.items():
            if not isinstance(rule_name, str) or not rule_name:
                raise ConfigError(f"{path}: max_rule 的规则名必须是非空字符串")
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
                raise ConfigError(f"{path}: max_rule.{rule_name} 必须是非负整数")
            parsed_rules.append((rule_name, limit))
        max_rule = tuple(parsed_rules)

    return Config(
        path=path,
        lang=lang,
        width=width,
        severity=severity,
        fail_on=fail_on,
        baseline=baseline,
        max_warnings=max_warnings,
        max_rule=max_rule,
        max_non_error=max_non_error,
        ignore=_parse_ignore(path, section.get("ignore")),
        warnings=tuple(warnings),
    )


def _pyproject_has_config(path: Path) -> bool:
    """判断 pyproject 是否真的包含 ``[tool.pytexlogs]`` 表。

    不能用文本子串判断：注释、普通字符串或 ``[tool.pytexlogs-other]`` 都会造成
    误命中。这里只解析一次用于存在性判断，真正的配置校验仍交给 ``_load_file``。
    """
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError, UnicodeError:
        return False
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError:
        return False
    tool = data.get("tool")
    return isinstance(tool, dict) and isinstance(tool.get("pytexlogs"), dict)


def _discover(cwd: Path) -> Config:
    current = cwd.resolve()
    for parent in (current, *current.parents):
        dedicated = parent / "pytexlogs.toml"
        if dedicated.is_file():
            return _load_file(dedicated)
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and _pyproject_has_config(pyproject):
            return _load_file(pyproject)
        if (parent / ".git").exists():
            break
    return Config()


def load_config(
    explicit: str | Path | None = None,
    *,
    no_config: bool = False,
    cwd: str | Path | None = None,
) -> Config:
    """加载配置；``no_config`` 优先于 ``explicit``，无配置时返回空 :class:`Config`。"""
    if no_config:
        return Config()
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ConfigError(f"配置文件不存在：{path}")
        return _load_file(path)
    return _discover(Path(cwd) if cwd is not None else Path.cwd())
