"""``pytexlogs doctor``：Python / TeX / 缓存 / parser 环境体检。"""

from __future__ import annotations

import json
import logging
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from typing import Any

from ..core import parse_cache
from ..core.registry import LogParserRegistry
from ..version import __version__
from .cache_cli import _human, _snapshot

logger = logging.getLogger("pytexlogs.cli")

__all__ = ["run_doctor"]

_ENGINES = ("pdflatex", "xelatex", "lualatex")
_OTHER_TOOLS = ("biber", "bibtex", "latexmk")
_PROBE_TIMEOUT = 5

_TEXT: dict[str, dict[str, str]] = {
    "zh": {
        "title": "PyTeXLogs 环境体检",
        "python": "Python",
        "version": "pytexlogs",
        "platform": "平台",
        "cache": "缓存",
        "writable": "可写",
        "rich": "rich（可选美化）",
        "parsers": "已注册 parser",
        "tools": "TeX 工具",
        "missing": "未找到",
        "config": "项目配置",
        "config_none": "未发现（不影响体检结论）",
        "config_summary": "{path}（ignore {ignore} 条、lang {lang}、width {width}）",
        "ok": "关键项齐全",
        "not_ok": "关键项缺失",
    },
    "en": {
        "title": "PyTeXLogs doctor",
        "python": "Python",
        "version": "pytexlogs",
        "platform": "platform",
        "cache": "cache",
        "writable": "writable",
        "rich": "rich (optional)",
        "parsers": "registered parsers",
        "tools": "TeX tools",
        "missing": "not found",
        "config": "project config",
        "config_none": "none found (does not affect the verdict)",
        "config_summary": "{path} (ignore {ignore}, lang {lang}, width {width})",
        "ok": "essential checks passed",
        "not_ok": "essential checks failed",
    },
}


def _t(lang: str, key: str) -> str:
    return _TEXT.get(lang, _TEXT["zh"])[key]


def _cache_status() -> tuple[dict[str, Any], bool]:
    try:
        snapshot = _snapshot()
        directory = parse_cache.cache_dir()
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".doctor-", delete=True):
            pass
        return snapshot, True
    except OSError as exc:
        return {"dir": str(parse_cache.cache_dir()), "error": f"{type(exc).__name__}: {exc}"}, False


def _parsers() -> list[str]:
    try:
        return LogParserRegistry.get_instance().all_step_names()
    except Exception as exc:  # noqa: BLE001 - doctor 不应因扩展 parser 崩溃
        logger.debug("parser registry listing failed after %s: %s", type(exc).__name__, exc)
        return [f"<error: {type(exc).__name__}: {exc}>"]


def _config_status() -> dict[str, Any]:
    """当前项目实际生效的配置；只展示，不参与 ``ok`` 判定。"""
    try:
        from ..config import load_config

        config = load_config()
    except Exception as exc:  # noqa: BLE001 - 配置写坏也要能体检
        logger.debug("config load failed after %s: %s", type(exc).__name__, exc)
        return {"found": False, "error": f"{type(exc).__name__}: {exc}"}
    if config.path is None:
        return {"found": False}
    return {
        "found": True,
        "path": str(config.path),
        "ignore": len(config.ignore),
        "lang": config.lang,
        "width": config.width,
        "severity": config.severity,
        "warnings": list(config.warnings),
    }


def _probe(path: str) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_PROBE_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"path": path, "error": f"{type(exc).__name__}: {exc}"}
    first_line = next((line.strip() for line in proc.stdout.splitlines() if line.strip()), "")
    return {"path": path, "returncode": proc.returncode, "version": first_line}


def collect(*, probe: bool = False) -> dict[str, Any]:
    """收集环境信息；``probe=True`` 时额外运行工具 ``--version``。"""
    cache, writable = _cache_status()
    tools: dict[str, Any] = {}
    for name in (*_ENGINES, *_OTHER_TOOLS):
        path = shutil.which(name)
        if path is None:
            tools[name] = {"path": None}
        elif probe:
            tools[name] = _probe(path)
        else:
            tools[name] = {"path": path}
    has_engine = any(tools[name].get("path") for name in _ENGINES)
    return {
        "python": sys.version.split()[0],
        "pytexlogs": __version__,
        "platform": platform.platform(),
        "cache": cache,
        "cache_writable": writable,
        "rich": find_spec("rich") is not None,
        "parsers": _parsers(),
        "config": _config_status(),
        "tools": tools,
        "ok": bool(has_engine and writable),
    }


def run_doctor(args: Any, lang: str) -> int:
    """执行 doctor；默认返回 0，``--strict`` 且关键项缺失时返回 2。"""
    report = collect(probe=bool(getattr(args, "probe", False)))
    if getattr(args, "json", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_t(lang, "title"))
        print(f"  {_t(lang, 'python')}: {report['python']}")
        print(f"  {_t(lang, 'version')}: {report['pytexlogs']}")
        print(f"  {_t(lang, 'platform')}: {report['platform']}")
        cache = report["cache"]
        cache_text = cache.get("dir", "?")
        if "files" in cache:
            cache_text += f" ({cache['files']} files, {_human(cache['bytes'])})"
        print(f"  {_t(lang, 'cache')}: {cache_text} [{_t(lang, 'writable')}={report['cache_writable']}]")
        print(f"  {_t(lang, 'rich')}: {'yes' if report['rich'] else 'no'}")
        print(f"  {_t(lang, 'parsers')}: {', '.join(report['parsers'])}")
        config = report["config"]
        if config.get("found"):
            print(
                f"  {_t(lang, 'config')}: "
                + _t(lang, "config_summary").format(
                    path=config["path"],
                    ignore=config["ignore"],
                    lang=config.get("lang") or "-",
                    width=config.get("width") or "-",
                )
            )
        elif config.get("error"):
            print(f"  {_t(lang, 'config')}: {config['error']}")
        else:
            print(f"  {_t(lang, 'config')}: {_t(lang, 'config_none')}")
        print(f"  {_t(lang, 'tools')}:")
        for name, info in report["tools"].items():
            if info.get("path") is None:
                print(f"    {name}: {_t(lang, 'missing')}")
            elif "version" in info:
                print(f"    {name}: {info['path']} ({info['version']})")
            elif "error" in info:
                print(f"    {name}: {info['path']} ({info['error']})")
            else:
                print(f"    {name}: {info['path']}")
        print(_t(lang, "ok" if report["ok"] else "not_ok"))
    if getattr(args, "strict", False) and not report["ok"]:
        return 2
    return 0
