"""解析结果磁盘缓存：同一日志文件未改动时复用上次的解析结果。

设计约束：

- **只缓存纯函数型解析器**（默认关闭，由解析器类显式声明 ``cacheable = True``）。
  例如 LaTeX 解析结果只取决于日志文本本身；会读取同目录其它文件的解析器
  （Biber 读 ``.bcf``、Glossaries 读兄弟日志）不参与缓存，避免读到过期结果。
- **键包含文件指纹**：绝对路径 + ``mtime_ns`` + 大小 + 日志内容短哈希 +
  解析器类名 + ``root_file`` + 缓存 schema + pytexlogs 版本；任一变化都会重新解析。
  内容哈希不依赖文件系统时间戳，避免同尺寸原地改写、时间戳精度不足时
  ``mtime_ns`` 未推进而误命中旧结果。
- **只缓存条目与元数据，不缓存 ``raw_text``**：命中后仍按原逻辑读文件，
  保证 ``ParsedLog.raw_text`` 语义不变，缓存文件也不会随日志体积膨胀。
- **失败即降级**：任何 IO / 反序列化异常都当作未命中，不影响正常解析。

开关：``PYTEXLOGS_NO_CACHE=1`` 关闭；``PYTEXLOGS_CACHE_DIR`` 覆盖缓存目录；
``PYTEXLOGS_CACHE_MIN_KB`` 设置写缓存的最小日志体积（默认 128 KB，读取不受限）；
``PYTEXLOGS_CACHE_MAX_MB`` 设置缓存总体积上限（默认 64 MB，0 表示不限制）。

## 解析器缓存标记审计（单一事实源在各 parser 类的 ``cacheable`` 属性）

| 解析器 | cacheable | 依据 |
| --- | --- | --- |
| ``LatexLogParser`` | True | 结果只取决于主日志文本 |
| ``MakeindexParser`` | True | 结果只取决于 ``.ilg`` 日志文本 |
| ``NomenclParser`` | True | 结果只取决于 ``.nlg`` 日志文本 |
| ``BibtexParser`` | False（显式） | 按 root_file / 日志同目录探测 ``.aux`` / ``.blg`` 兄弟文件 |
| ``BiberParser`` | False（默认） | 读取同目录 ``.bcf`` XML 提取 citekey |
| ``GlossariesParser`` | False（默认） | 按日志后缀区分 ``.glg`` / ``.ilg`` 兄弟日志 |
| ``AsymptoteParser`` | False（默认） | 保守关闭；确认纯文本型后可翻转 |
| ``MintedParser`` | False（默认） | 保守关闭；确认纯文本型后可翻转 |
| ``PythontexParser`` | False（默认） | 保守关闭；确认纯文本型后可翻转 |
| ``XindyParser`` | False（默认） | 保守关闭；确认纯文本型后可翻转 |

进程内 memo 只对 ``cacheable=True`` 的解析器生效：键含解析器、路径、root_file、
size、mtime_ns 与内容指纹，仅本进程生命周期，不写盘；开关与磁盘缓存一致。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from stat import S_ISREG
from typing import Any

from ..base.version import __version__
from .models import LogEntry, ParsedLog, level_from_value

logger = logging.getLogger(__name__)

__all__ = [
    "CACHE_SCHEMA",
    "cache_dir",
    "cache_enabled",
    "clear_cache",
    "content_fingerprint",
    "load",
    "store",
]

#: 缓存格式版本；条目结构变化时递增，旧缓存自然失效。
CACHE_SCHEMA = 6

#: 缓存文件数量上限；超出后按修改时间删除最旧的部分。
_MAX_FILES = 128

#: 缓存总体积上限（字节）；超出后同样按修改时间淘汰。
_DEFAULT_MAX_BYTES = 64 * 1024 * 1024

#: 小于该体积的日志不写缓存：写入开销接近甚至超过一次重解析。
_DEFAULT_MIN_BYTES = 128 * 1024

#: 进程内轻量记账：目录解析键 → (文件数, 总字节数)。
#: 只作“是否触发淘汰”的提示；删除决策仍由 ``_prune`` 扫描目录真实 stat 决定，
#: 多进程并发带来的漂移不影响正确性（最多多淘汰或少淘汰一次）。
_ledger: dict[str, tuple[int, int]] = {}


def _ledger_key(directory: Path) -> str:
    return str(directory.resolve())


def _ledger_load(directory: Path) -> tuple[int, int]:
    """首次在本进程访问该目录时读一次真实目录，之后走内存记账。"""
    key = _ledger_key(directory)
    if key not in _ledger:
        count = 0
        total = 0
        for entry in directory.glob("*.json"):
            try:
                stat_result = entry.stat()
            except OSError:
                continue
            if S_ISREG(stat_result.st_mode):
                count += 1
                total += stat_result.st_size
        _ledger[key] = (count, total)
    return _ledger[key]


def _ledger_sync(directory: Path) -> None:
    """淘汰后按目录真实状态重建记账，避免漂移累积。"""
    count = 0
    total = 0
    for entry in directory.glob("*.json"):
        try:
            stat_result = entry.stat()
        except OSError:
            continue
        if S_ISREG(stat_result.st_mode):
            count += 1
            total += stat_result.st_size
    _ledger[_ledger_key(directory)] = (count, total)


#: 进程内 memo：同一构建重复解析同一未改动日志时，免去二次读盘 + 解析。
#: 只在内存，不写盘；键与磁盘签名同样包含 size/mtime_ns/内容指纹。
_MEMO: dict[tuple[str, str, str, int, int, str], ParsedLog] = {}
_MEMO_MAX = 256


def _memo_key(
    path: Path,
    root_file: str,
    parser_id: str,
    stat_result: os.stat_result,
    fingerprint: str,
) -> tuple[str, str, str, int, int, str]:
    return (
        parser_id,
        str(path.resolve()),
        root_file,
        stat_result.st_size,
        stat_result.st_mtime_ns,
        fingerprint or "",
    )


def memo_load(
    path: str | Path,
    *,
    root_file: str,
    parser_id: str,
    stat_result: os.stat_result | None,
    fingerprint: str | None = None,
) -> ParsedLog | None:
    """进程内 memo 读取；未命中、缓存关闭或 stat 缺失都返回 ``None``。"""
    if not cache_enabled() or stat_result is None:
        return None
    try:
        key = _memo_key(Path(path), root_file, parser_id, stat_result, fingerprint or "")
    except OSError:
        return None
    return _MEMO.get(key)


def memo_store(
    path: str | Path,
    *,
    root_file: str,
    parser_id: str,
    result: ParsedLog,
    stat_result: os.stat_result | None,
    fingerprint: str | None = None,
) -> None:
    """写入进程内 memo；超限时按插入顺序淘汰最旧的一条。失败静默忽略。"""
    if not cache_enabled() or stat_result is None:
        return
    try:
        key = _memo_key(Path(path), root_file, parser_id, stat_result, fingerprint or "")
    except OSError:
        return
    if len(_MEMO) >= _MEMO_MAX:
        try:
            _MEMO.pop(next(iter(_MEMO)))
        except StopIteration:
            return
    _MEMO[key] = result


def _cached_line(raw: Any) -> int:
    """缓存里的 ``line`` 原样转整数；只有缺失/非法值才回落到 1。

    ``0`` 是合法行号（Makeindex/Nomencl 的 ``Warning line 0``），不能被
    ``or 1`` 当成缺省值。
    """
    if raw is None:
        return 1
    try:
        return int(raw)
    except (TypeError, ValueError) as _exc:
        return 1


def _cached_optional_int(raw: Any) -> int | None:
    """缓存里的可选整数原样转换；缺失或非法值返回 ``None``。"""
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError) as _exc:
        return None


def _cached_metrics(raw: Any) -> dict[str, Any] | None:
    """缓存里的结构化数值必须是 dict；旧缓存/损坏值按缺失处理。"""
    return dict(raw) if isinstance(raw, dict) else None


def _cached_text(raw: Any) -> str | None:
    """缓存里的可选文本必须是 str；旧缓存/损坏值按缺失处理。"""
    return raw if isinstance(raw, str) else None


def _env_int(name: str) -> int | None:
    """读取整数环境变量；未设置、空串或格式非法都返回 ``None``。"""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def cache_min_bytes() -> int:
    """返回写缓存的最小日志体积（字节）；负数或非法值回到默认值。"""
    value = _env_int("PYTEXLOGS_CACHE_MIN_KB")
    if value is None or value < 0:
        return _DEFAULT_MIN_BYTES
    return value * 1024


def cache_max_bytes() -> int:
    """返回缓存总体积上限（字节）；``0`` 表示不限制，负数或非法值回到默认值。"""
    value = _env_int("PYTEXLOGS_CACHE_MAX_MB")
    if value is None or value < 0:
        return _DEFAULT_MAX_BYTES
    return value * 1024 * 1024


def cache_enabled() -> bool:
    """是否启用解析缓存（环境变量可整体关闭）。"""
    return not os.environ.get("PYTEXLOGS_NO_CACHE")


def cache_dir() -> Path:
    """返回缓存目录（可用 ``PYTEXLOGS_CACHE_DIR`` 覆盖）。"""
    override = os.environ.get("PYTEXLOGS_CACHE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "pytexlogs" / "parse"


def content_fingerprint(text: str) -> str:
    """对读到的日志文本计算短哈希，作为缓存键的内容级依据。

    ``mtime_ns``/``size`` 在同尺寸原地改写、时间戳精度不足时可能保持不变；
    内容哈希直接取自文件文本，不依赖文件系统时间戳，确保旧结果不会挂到
    新内容的缓存键下。
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _signature(
    path: Path,
    root_file: str,
    parser_id: str,
    stat_result: os.stat_result,
    fingerprint: str,
) -> dict[str, Any]:
    return {
        "schema": CACHE_SCHEMA,
        "version": __version__,
        "parser": parser_id,
        "root": root_file,
        "path": str(path.resolve()),
        "mtime_ns": stat_result.st_mtime_ns,
        "size": stat_result.st_size,
        "content": fingerprint,
    }


def _cache_file(signature: dict[str, Any]) -> Path:
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode("utf-8")).hexdigest()
    return cache_dir() / f"{digest[:32]}.json"


def _same_stat(first: os.stat_result, second: os.stat_result) -> bool:
    """只比较能标识日志内容版本的字段；路径由调用方固定。"""
    return first.st_size == second.st_size and first.st_mtime_ns == second.st_mtime_ns


def load(
    path: str | Path,
    *,
    root_file: str,
    parser_id: str,
    stat_result: os.stat_result | None = None,
    fingerprint: str | None = None,
) -> ParsedLog | None:
    """尝试读取缓存；未命中或任何异常都返回 ``None``。

    ``stat_result`` 由调用方在读取日志前捕获；缓存命中前会再次校验，
    避免文件在读取期间被改写后仍返回旧条目。``fingerprint`` 是当前读到
    的日志内容短哈希，作为不依赖时间戳的内容级校验。
    """
    if not cache_enabled():
        return None
    try:
        p = Path(path)
        current_stat = p.stat()
        if stat_result is not None and not _same_stat(stat_result, current_stat):
            return None
        signature = _signature(p, root_file, parser_id, current_stat, fingerprint or "")
        cache_file = _cache_file(signature)
        if not cache_file.is_file():
            return None
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        if data.get("signature") != signature:
            return None
        entries = [
            LogEntry(
                level=level_from_value(item["level"]),
                file=item.get("file", ""),
                line=_cached_line(item.get("line")),
                text=item.get("text", ""),
                error_pos_text=item.get("error_pos_text", ""),
                rule_id=_cached_text(item.get("rule_id")) or None,
                line_end=_cached_optional_int(item.get("line_end")),
                page=_cached_optional_int(item.get("page")),
                metrics=_cached_metrics(item.get("metrics")),
                context=_cached_text(item.get("context")),
            )
            for item in data.get("entries", [])
        ]
        return ParsedLog(
            entries=entries,
            raw_text="",
            source_path=str(p),
            tool_name=data.get("tool_name", ""),
            category=data.get("category", ""),
            importance=data.get("importance", "low"),
            stats=dict(data.get("stats") or {}),
        )
    except Exception as exc:  # noqa: BLE001 - 缓存是纯优化，任何异常都必须降级为未命中
        logger.debug("cache load miss after %s: %s", type(exc).__name__, exc)
        return None


def store(
    path: str | Path,
    *,
    root_file: str,
    parser_id: str,
    result: ParsedLog,
    stat_result: os.stat_result | None = None,
    fingerprint: str | None = None,
) -> None:
    """把解析结果写入缓存；失败静默忽略。

    ``stat_result`` 应来自解析开始前；若文件在解析完成后已经变化，直接放弃
    写入，避免把旧解析结果挂到新 mtime/size 的签名下。``fingerprint`` 是本次
    解析所用文本的短哈希，写入缓存键；内容变化时键随之改变。
    """
    if not cache_enabled():
        return
    try:
        p = Path(path)
        current_stat = p.stat()
        if stat_result is None:
            stat_result = current_stat
        elif not _same_stat(stat_result, current_stat):
            return
        if current_stat.st_size < cache_min_bytes():
            return
        signature = _signature(p, root_file, parser_id, current_stat, fingerprint or "")
        payload = {
            "signature": signature,
            "tool_name": result.tool_name,
            "category": result.category,
            "importance": result.importance,
            "stats": result.stats,
            "entries": [
                {
                    "level": entry.level.value,
                    "file": entry.file,
                    "line": entry.line,
                    "text": entry.text,
                    "error_pos_text": entry.error_pos_text,
                    "rule_id": entry.rule_id,
                    "line_end": entry.line_end,
                    "page": entry.page,
                    "metrics": entry.metrics,
                    "context": entry.context,
                }
                for entry in result.entries
            ],
        }
        # payload 序列化可能耗时；写入前再确认文件没有变化。
        if not _same_stat(stat_result, p.stat()):
            return
        target = _cache_file(signature)
        target.parent.mkdir(parents=True, exist_ok=True)
        # 写入前取记账快照：避免写入后扫描把新文件重复计入。
        count, total = _ledger_load(target.parent)
        existed = target.is_file()
        old_size = target.stat().st_size if existed else 0
        # 原子写：先写同目录临时文件再 replace，避免并发进程读到半截 JSON。
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
            os.replace(tmp_name, target)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
        new_size = target.stat().st_size
        key = _ledger_key(target.parent)
        if existed:
            _ledger[key] = (count, total - old_size + new_size)
        else:
            _ledger[key] = (count + 1, total + new_size)
        ledger_count, ledger_total = _ledger[key]
        budget = cache_max_bytes()
        if ledger_count > _MAX_FILES or (budget > 0 and ledger_total > budget):
            _prune(target.parent)
    except Exception as exc:  # noqa: BLE001 - 缓存写入失败不应影响解析结果
        logger.debug("cache store skipped after %s: %s", type(exc).__name__, exc)
        return


def _prune(directory: Path) -> None:
    """缓存文件过多或总体积超限时，按 mtime 从旧到新删除，直到两条上限都满足。"""
    try:
        budget = cache_max_bytes()
        entries: list[tuple[int, int, Path]] = []
        for entry in directory.glob("*.json"):
            try:
                stat_result = entry.stat()
            except OSError:
                continue
            if not S_ISREG(stat_result.st_mode):
                continue
            entries.append((stat_result.st_mtime_ns, stat_result.st_size, entry))
        total = sum(size for _, size, _ in entries)
        if len(entries) <= _MAX_FILES and (budget <= 0 or total <= budget):
            return
        entries.sort(key=lambda item: item[0])
        index = 0
        while index < len(entries) and (len(entries) - index > _MAX_FILES or (budget > 0 and total > budget)):
            _, size, stale = entries[index]
            stale.unlink(missing_ok=True)
            total -= size
            index += 1
        _ledger_sync(directory)
    except OSError:
        return


def clear_cache() -> int:
    """删除全部缓存文件，返回删除数量（供测试与人工排障使用）。"""
    removed = 0
    try:
        for entry in cache_dir().glob("*.json"):
            entry.unlink(missing_ok=True)
            removed += 1
        _ledger.clear()
        _MEMO.clear()
    except OSError:
        return removed
    return removed
