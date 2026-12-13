"""配置发现与加载：定位 ``pytexlogs.toml`` / ``pyproject.toml`` 并解析为 ``Config``。

纯派生不碰终端：读取磁盘、解析 TOML、按 schema 校验；文案/退出码归 CLI 边界。
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

from .model import ALLOWED_KEYS, Config, ConfigError
from .schema import parse_ignore, validate_scalars

#: pyproject 里声明了 PyTeXLogs 配置段（允许 ``[ tool . pytexlogs ]`` 这类空白）。
_PYPROJECT_SECTION_RE = re.compile(r"^\s*\[\s*tool\s*\.\s*pytexlogs\s*\]\s*(?:#.*)?$", re.MULTILINE)


def _config_msg(zh: str, en: str, lang: str) -> str:
    return en if lang == "en" else zh


def _extract_section(path: Path, data: dict[str, Any], lang: str = "zh") -> dict[str, Any]:
    if path.name == "pyproject.toml":
        tool = data.get("tool")
        section = tool.get("pytexlogs") if isinstance(tool, dict) else None
        if not isinstance(section, dict):
            raise ConfigError(
                _config_msg(
                    f"{path}: 缺少 [tool.pytexlogs] 段",
                    f"{path}: missing [tool.pytexlogs] section",
                    lang,
                )
            )
        return section
    tool = data.get("tool")
    if isinstance(tool, dict) and isinstance(tool.get("pytexlogs"), dict):
        return tool["pytexlogs"]
    return data


def _load_file(path: Path, lang: str = "zh") -> Config:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ConfigError(
            _config_msg(f"{path}: 无法读取配置：{exc}", f"{path}: cannot read config: {exc}", lang)
        ) from exc
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            _config_msg(f"{path}: TOML 语法错误：{exc}", f"{path}: TOML syntax error: {exc}", lang)
        ) from exc
    section = _extract_section(path, data, lang)
    unknown = set(section) - ALLOWED_KEYS
    warnings: list[str] = []
    if unknown:
        warnings.append(
            _config_msg(
                f"warning: {path}: 忽略未知配置项 {sorted(unknown)}",
                f"warning: {path}: unknown config keys ignored {sorted(unknown)}",
                lang,
            )
        )

    scalars = validate_scalars(section, path, lang)

    baseline_raw = section.get("baseline")
    baseline: Path | None = None
    if baseline_raw is not None:
        if not isinstance(baseline_raw, str) or not baseline_raw:
            raise ConfigError(
                _config_msg(
                    f"{path}: baseline 必须是非空路径字符串",
                    f"{path}: baseline must be a non-empty path string",
                    lang,
                )
            )
        baseline = (path.parent / baseline_raw).resolve()

    return Config(
        path=path,
        lang=scalars["lang"],
        width=scalars["width"],
        severity=scalars["severity"],
        fail_on=scalars["fail_on"],
        baseline=baseline,
        max_entries=scalars["max_entries"],
        max_warnings=scalars["max_warnings"],
        max_rule=scalars["max_rule"],
        max_non_error=scalars["max_non_error"],
        ignore=parse_ignore(path, section.get("ignore"), lang),
        warnings=tuple(warnings),
    )


def _pyproject_has_config(path: Path, lang: str = "zh") -> bool:
    """判断 pyproject 是否真的包含 ``[tool.pytexlogs]`` 表。

    不能用文本子串判断：注释、普通字符串或 ``[tool.pytexlogs-other]`` 都会造成
    误命中。这里只解析一次用于存在性判断，真正的配置校验仍交给 ``_load_file``。

    文件声明了 ``[tool.pytexlogs]`` 却存在 TOML 语法错误时必须报错，不能让 CLI
    静默退回默认配置；没有该段的损坏 pyproject 与本工具无关，继续忽略。
    """
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as _exc:
        return False
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as exc:
        if _PYPROJECT_SECTION_RE.search(raw_text):
            raise ConfigError(
                _config_msg(f"{path}: TOML 语法错误：{exc}", f"{path}: TOML syntax error: {exc}", lang)
            ) from exc
        return False
    tool = data.get("tool")
    return isinstance(tool, dict) and isinstance(tool.get("pytexlogs"), dict)


def _discover(cwd: Path, lang: str = "zh") -> Config:
    current = cwd.resolve()
    for parent in (current, *current.parents):
        dedicated = parent / "pytexlogs.toml"
        if dedicated.is_file():
            return _load_file(dedicated, lang)
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and _pyproject_has_config(pyproject, lang):
            return _load_file(pyproject, lang)
        if (parent / ".git").exists():
            break
    return Config()


def find_config_file(cwd: str | Path | None = None) -> Path | None:
    """按 :func:`load_config` 同一发现顺序定位首个配置文件；只定位、不解析校验。

    顺序：当前目录 → 父目录链；``pytexlogs.toml`` 优先于 ``pyproject.toml``；
    遇 ``.git`` 停止。``pyproject.toml`` 必须真的包含 ``[tool.pytexlogs]`` 表
    （TOML 解析判断；注释、普通字符串、``pytexlogs-other`` 不会误命中）。
    找不到返回 ``None``。
    """
    current = Path(cwd).resolve() if cwd is not None else Path.cwd()
    for parent in (current, *current.parents):
        dedicated = parent / "pytexlogs.toml"
        if dedicated.is_file():
            return dedicated
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and _pyproject_has_config(pyproject):
            return pyproject
        if (parent / ".git").exists():
            break
    return None


def config_fingerprint(path: str | Path | None) -> tuple[str, int, int]:
    """返回配置文件指纹 ``(路径字符串, st_mtime_ns, st_size)``。

    找不到文件、路径为 ``None`` 或 stat 失败时返回 ``("", 0, 0)``，不抛异常；
    本函数只做纯 stat，缓存表与失效生命周期由调用方持有。
    """
    if path is None:
        return ("", 0, 0)
    candidate = Path(path)
    try:
        stat = candidate.stat()
    except OSError:
        return ("", 0, 0)
    return (str(candidate), stat.st_mtime_ns, stat.st_size)


def load_config(
    explicit: str | Path | None = None,
    *,
    no_config: bool = False,
    cwd: str | Path | None = None,
    lang: str = "zh",
) -> Config:
    """加载配置；``no_config`` 优先于 ``explicit``，无配置时返回空 :class:`Config`。

    ``lang`` 只影响错误/警告文案的语言（zh/en），不影响配置内容；默认 zh
    保持既有行为。
    """
    if no_config:
        return Config()
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ConfigError(_config_msg(f"配置文件不存在：{path}", f"config file not found: {path}", lang))
        return _load_file(path, lang)
    return _discover(Path(cwd) if cwd is not None else Path.cwd(), lang)


__all__ = ["Config", "ConfigError", "config_fingerprint", "find_config_file", "load_config"]
