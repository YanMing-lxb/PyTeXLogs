"""解析缓存成本基准：同一份日志在关缓存 / 冷写 / 命中三种路径下的耗时.

用法::

    uv run python tools/bench_parse_cache.py
    uv run python tools/bench_parse_cache.py --log path/to/main.log --runs 20
    uv run python tools/bench_parse_cache.py --json

口径：
- 每个模式先预热一次，再计时 N 次取中位数（ms）；
- ``关缓存`` 设 ``PYTEXLOGS_NO_CACHE=1``；
- ``冷写`` 每次都清空缓存目录，包含解析 + 原子写 JSON；
- ``命中`` 先解析一次写入缓存，再连续计时；
- 工具强制 ``PYTEXLOGS_CACHE_MIN_KB=0``，否则默认 128 KB 阈值会让小日志没有写入路径；
- 缓存目录指向临时目录，结束后删除，不污染用户缓存。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMALL_LOG = ROOT / "tests" / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"


def _median_ms(action: Callable[[], object], runs: int) -> float:
    samples: list[float] = []
    for _ in range(runs):
        start = time.perf_counter()
        action()
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 2)


def measure(log: Path, runs: int) -> dict[str, object]:
    """测量单个日志的三种路径，返回一行结果。"""
    from pytexlogs.core import cache as parse_cache
    from pytexlogs.easy import parse_log_file

    def parse_once() -> None:
        parse_log_file(log)

    os.environ["PYTEXLOGS_NO_CACHE"] = "1"
    parse_once()  # 预热解释器与解析器
    no_cache = _median_ms(parse_once, runs)
    del os.environ["PYTEXLOGS_NO_CACHE"]

    def cold_once() -> None:
        parse_cache.clear_cache()
        parse_once()

    cold_samples: list[float] = []
    for _ in range(runs):
        parse_cache.clear_cache()
        start = time.perf_counter()
        parse_once()
        cold_samples.append((time.perf_counter() - start) * 1000)
    cold = round(statistics.median(cold_samples), 2)

    parse_cache.clear_cache()
    parse_once()  # 写入缓存
    hit = _median_ms(parse_once, runs)
    files = list(parse_cache.cache_dir().glob("*.json"))
    cache_bytes = sum(path.stat().st_size for path in files) if files else 0
    return {
        "log": str(log),
        "log_kb": round(log.stat().st_size / 1024, 1),
        "no_cache_ms": no_cache,
        "cold_write_ms": cold,
        "hit_ms": hit,
        "cache_kb": round(cache_bytes / 1024, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="PyTeXLogs 解析缓存成本基准")
    parser.add_argument("--log", action="append", type=Path, help="待测日志，可重复；默认 56 KB 固件")
    parser.add_argument("--runs", type=int, default=15, help="每种模式的计时次数（默认 15）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON，便于归档")
    args = parser.parse_args()
    logs = args.log or [SMALL_LOG]
    missing = [str(log) for log in logs if not log.is_file()]
    if missing:
        parser.error("日志不存在: " + ", ".join(missing))

    cache_dir = Path(tempfile.mkdtemp(prefix="pytexlogs-bench-cache-"))
    saved = {
        key: os.environ.get(key) for key in ("PYTEXLOGS_CACHE_DIR", "PYTEXLOGS_CACHE_MIN_KB", "PYTEXLOGS_NO_CACHE")
    }
    os.environ["PYTEXLOGS_CACHE_DIR"] = str(cache_dir)
    os.environ["PYTEXLOGS_CACHE_MIN_KB"] = "0"
    try:
        rows = [measure(log.resolve(), args.runs) for log in logs]
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cache_dir, ignore_errors=True)

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    header = f"{'日志(KB)':>10} {'关缓存':>9} {'冷写':>9} {'命中':>9} {'缓存(KB)':>10}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row['log_kb']:>10.1f} {row['no_cache_ms']:>9.2f} "
            f"{row['cold_write_ms']:>9.2f} {row['hit_ms']:>9.2f} {row['cache_kb']:>10.1f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
