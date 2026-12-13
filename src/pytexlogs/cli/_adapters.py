"""CLI 适配层：argv / 配置优先级、子 parser 定位、ignore 统计与退出码判定。

这些逻辑绑住命令行参数、终端文案或退出码，因此留在 CLI 边界；不进入 core。
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import Any

from .views import _msg

__all__ = [
    "CONFIG_FLAGS",
    "apply_project_config",
    "explicit_config_flags",
    "explicit_flags",
    "has_errors",
    "has_warnings",
    "mentions_option",
    "print_ignored",
    "subparser_for",
]


#: 配置项 → 对应命令行长选项，用于判定「CLI 显式 > 配置」。
CONFIG_FLAGS: dict[str, str] = {
    "lang": "--lang",
    "width": "--width",
    "severity": "--severity",
    "fail_on": "--fail-on",
    "baseline": "--baseline",
    "max_entries": "--max-entries",
    "max_warnings": "--max-warnings",
    "max_non_error": "--max-non-error",
    "max_rule": "--max-rule",
}


def explicit_flags(raw_argv: Sequence[str]) -> set[str]:
    """提取命令行显式出现的 ``--flag``（含 ``--flag=value``）。"""
    return {token.split("=", 1)[0] for token in raw_argv if token.startswith("--")}


def explicit_config_flags(raw_argv: Sequence[str]) -> set[str]:
    """显式出现的配置项选项；argparse 的无歧义前缀归一到长选项名。

    ``--max-e 20`` 与 ``--max-entries 20`` 对 argparse 完全等价，只按完整串
    比对会让配置值静默盖掉用户显式写的缩写。多义前缀会被 argparse 直接判为
    用法错误，走不到这里，所以「唯一前缀」这一步不会认错选项。
    """
    flags = set(CONFIG_FLAGS.values())
    explicit: set[str] = set()
    for token in explicit_flags(raw_argv):
        if token in flags:
            explicit.add(token)
            continue
        matches = [flag for flag in flags if flag.startswith(token)]
        if len(matches) == 1:
            explicit.add(matches[0])
    return explicit


def mentions_option(raw_argv: Sequence[str], flag: str) -> bool:
    """命令行是否显式提到 ``flag``；argparse 的无歧义前缀（如 ``--top-b``）也算。

    多义前缀会被 argparse 判为用法错误，走不到这里，所以前缀判定不会认错选项。
    ``--``（选项分隔符）长度不足，不会误判成任何长选项的前缀。
    """
    for token in explicit_flags(raw_argv):
        if token == flag:
            return True
        if len(token) > 2 and flag.startswith(token):
            return True
    return False


def apply_project_config(args: Any, config: Any, raw_argv: Sequence[str]) -> None:
    """按「CLI 显式 > 配置 > argparse 默认」回填配置项。"""
    explicit = explicit_config_flags(raw_argv)
    for attribute, flag in CONFIG_FLAGS.items():
        if attribute == "max_rule":
            continue
        value = getattr(config, attribute)
        if value is None or flag in explicit:
            continue
        setattr(args, attribute, value)
    if config.max_rule and "--max-rule" not in explicit:
        args.max_rule = [f"{rule}={limit}" for rule, limit in config.max_rule]
    args.ignore_rules = getattr(config, "ignore", ())


def subparser_for(parser: Any, name: str | None) -> Any:
    """按子命令名取回子 parser，用于把“多余参数”错误定位到出错层级。"""
    if not name:
        return None
    for action in getattr(parser, "_actions", ()):
        if getattr(action, "dest", None) == "subcmd":
            return getattr(action, "choices", {}).get(name)
    return None


def print_ignored(counts: Sequence[int], lang: str) -> None:
    """把 ignore 规则命中统计写到 stderr，保持 stdout 的 JSON 纯净。"""
    total = sum(counts)
    detail = ", ".join(
        _msg("ignored_detail", lang, index=str(index), count=str(count)) for index, count in enumerate(counts, 1)
    )
    suffix = _msg("ignored_wrap", lang, detail=detail) if detail else ""
    print(_msg("ignored_summary", lang, n=str(total)) + suffix, file=sys.stderr)


def has_errors(results: Sequence[Any]) -> bool:
    return any(r.errors for r in results)


def has_warnings(results: Sequence[Any]) -> bool:
    return any(r.warnings for r in results)
