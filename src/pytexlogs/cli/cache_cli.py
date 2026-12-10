"""``pytexlogs cache`` 子命令：查看、清理与裁剪解析缓存。"""

from __future__ import annotations

import json
import os
from datetime import datetime
from stat import S_ISREG
from typing import Any

from ..core import parse_cache

__all__ = ["run_cache"]


_TEXT: dict[str, dict[str, str]] = {
    "zh": {
        "dir": "目录",
        "files": "文件数",
        "bytes": "总体积",
        "limits": "上限",
        "unlimited": "不限制",
        "schema": "缓存 schema",
        "oldest": "最旧",
        "newest": "最新",
        "cleared": "已删除 {n} 个缓存文件，释放 {size}",
        "would_clear": "将删除 {n} 个缓存文件（{size}）；确认请加 --yes",
        "nothing": "缓存目录为空",
        "pruned": "已淘汰 {n} 个缓存文件，释放 {size}",
        "prune_noop": "缓存未超过上限，无需淘汰",
        "unknown": "未知 cache 动作：{action}",
    },
    "en": {
        "dir": "directory",
        "files": "files",
        "bytes": "total size",
        "limits": "limits",
        "unlimited": "unlimited",
        "schema": "cache schema",
        "oldest": "oldest",
        "newest": "newest",
        "cleared": "removed {n} cache files, freed {size}",
        "would_clear": "would remove {n} cache files ({size}); pass --yes to confirm",
        "nothing": "cache directory is empty",
        "pruned": "evicted {n} cache files, freed {size}",
        "prune_noop": "cache is within limits, nothing to evict",
        "unknown": "unknown cache action: {action}",
    },
}


def _t(lang: str, key: str, **fields: object) -> str:
    table = _TEXT.get(lang, _TEXT["zh"])
    return table[key].format(**fields)


def _human(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{num} B"


def _snapshot() -> dict[str, Any]:
    directory = parse_cache.cache_dir()
    count = 0
    total = 0
    stamps: list[float] = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if not entry.name.endswith(".json"):
                    continue
                try:
                    stat_result = entry.stat()
                except OSError:
                    continue
                if not S_ISREG(stat_result.st_mode):
                    continue
                count += 1
                total += stat_result.st_size
                stamps.append(stat_result.st_mtime)
    except OSError:
        # 缓存目录尚未创建（或不可读）时按空缓存展示；doctor 会单独报告不可写。
        pass
    oldest = datetime.fromtimestamp(min(stamps)).isoformat(timespec="seconds") if stamps else None
    newest = datetime.fromtimestamp(max(stamps)).isoformat(timespec="seconds") if stamps else None
    return {
        "dir": str(directory),
        "files": count,
        "bytes": total,
        "min_kb": parse_cache.cache_min_bytes() // 1024,
        "max_mb": parse_cache.cache_max_bytes() // (1024 * 1024),
        "schema": parse_cache.CACHE_SCHEMA,
        "oldest": oldest,
        "newest": newest,
    }


def _print_snapshot(snapshot: dict[str, Any], lang: str) -> None:
    print(f"{_t(lang, 'dir')}: {snapshot['dir']}")
    print(f"{_t(lang, 'files')}: {snapshot['files']}")
    print(f"{_t(lang, 'bytes')}: {_human(snapshot['bytes'])}")
    max_mb = snapshot["max_mb"]
    max_text = _t(lang, "unlimited") if max_mb == 0 else f"{max_mb} MB"
    print(f"{_t(lang, 'limits')}: min {snapshot['min_kb']} KB / max {max_text}")
    print(f"{_t(lang, 'schema')}: {snapshot['schema']}")
    if snapshot["files"]:
        print(f"{_t(lang, 'oldest')}: {snapshot['oldest']}")
        print(f"{_t(lang, 'newest')}: {snapshot['newest']}")


def run_cache(args: Any, lang: str) -> int:
    """执行 cache 子命令；返回进程退出码。"""
    action = getattr(args, "cache_cmd", None)
    as_json = bool(getattr(args, "json", False))
    if action == "info":
        snapshot = _snapshot()
        if as_json:
            print(json.dumps(snapshot, ensure_ascii=False, indent=2))
        else:
            _print_snapshot(snapshot, lang)
        return 0

    if action == "clear":
        before = _snapshot()
        if not getattr(args, "yes", False):
            if as_json:
                print(
                    json.dumps(
                        {
                            "deleted": 0,
                            "would_delete": before["files"],
                            "bytes": before["bytes"],
                            "dir": before["dir"],
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(_t(lang, "would_clear", n=before["files"], size=_human(before["bytes"])))
            return 0
        removed = parse_cache.clear_cache()
        after = _snapshot()
        if as_json:
            print(
                json.dumps(
                    {
                        "deleted": removed,
                        "freed_bytes": before["bytes"] - after["bytes"],
                        "dir": before["dir"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif before["files"] == 0:
            print(_t(lang, "nothing"))
        else:
            print(
                _t(
                    lang,
                    "cleared",
                    n=removed,
                    size=_human(max(0, before["bytes"] - after["bytes"])),
                )
            )
        return 0

    if action == "prune":
        before = _snapshot()
        parse_cache._prune(parse_cache.cache_dir())  # noqa: SLF001 - 与库内同一套淘汰逻辑
        after = _snapshot()
        evicted = before["files"] - after["files"]
        freed = max(0, before["bytes"] - after["bytes"])
        if as_json:
            print(
                json.dumps(
                    {
                        "evicted": evicted,
                        "freed_bytes": freed,
                        "before": before,
                        "after": after,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif evicted:
            print(_t(lang, "pruned", n=evicted, size=_human(freed)))
        else:
            print(_t(lang, "prune_noop"))
        return 0

    print(_t(lang, "unknown", action=action), flush=True)
    return 2
