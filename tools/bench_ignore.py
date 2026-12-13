"""ignore 规则过滤性能基准：分离 file/text 预筛与 rule 型 hint 匹配成本.

用法::

    uv run python tools/bench_ignore.py
    uv run python tools/bench_ignore.py --runs 5 --json %TEMP%/ptl_ignore.json
    uv run python tools/bench_ignore.py --sizes 1000 10000

口径：
- 每个场景固定生成 N 条 ``LogEntry``，其中前 10% 文本含 ``warning``；
- ``rule`` 场景用 ``undefined_control``，文本均为唯一 noise，避免同一条目的
  hint 缓存掩盖真实匹配成本；
- 计时前预热一次，计时时按 ``--runs`` 取中位数；
- 默认在每次计时前清空 ``_rule_id_cached``，模拟唯一文本的真实日志；
  重复文本场景不执行该清理，用于观察缓存收益。
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pytexlogs.core.ignore import _rule_id_cached, apply_ignore
from pytexlogs.core.models import LogEntry, ToolResultReport, level_from_value

#: 场景名 → 规则定义。所有规则都显式带 rule/tool/file/text 四个属性，
#: 与 config 解析出的对象形状保持一致。
_SCENARIOS: dict[str, dict[str, Any]] = {
    "file_text": {"file": "*.tex", "text": "warning"},
    "text": {"text": "warning"},
    "rule_only": {"rule": "undefined_control"},
    "rule_text": {"rule": "undefined_control", "text": "warning"},
    "rule_repeat": {"rule": "undefined_control"},
}


def _make_rule(spec: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(
        rule=spec.get("rule"),
        tool=spec.get("tool"),
        file=spec.get("file"),
        text=spec.get("text"),
    )


def _make_reports(count: int) -> list[ToolResultReport]:
    entries = [
        LogEntry(
            level=level_from_value("warning"),
            file="chapter.tex",
            line=index,
            text=f"warning synthetic line {index}" if index < count // 10 else f"noise unique line {index}",
        )
        for index in range(count)
    ]
    return [
        ToolResultReport(
            tool_name="pdflatex",
            entries=entries,
            stats={"entries_count": count},
        )
    ]


def _median_ms(
    action: Callable[[], tuple[list[ToolResultReport], list[int]]],
    runs: int,
    *,
    clear_cache: bool,
) -> tuple[float, int]:
    action()  # 预热解释器、正则编译与报告结构
    samples: list[float] = []
    last_counts: list[int] = []
    for _ in range(runs):
        if clear_cache:
            _rule_id_cached.cache_clear()
        start = time.perf_counter()
        _filtered, last_counts = action()
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 2), last_counts[0] if last_counts else 0


def measure(sizes: Sequence[int], runs: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for count in sizes:
        reports = _make_reports(count)
        for scenario, spec in _SCENARIOS.items():
            rule = _make_rule(spec)
            # 重复文本场景：同一文本全部相同，走 lru_cache；其余场景清缓存。
            scenario_reports = reports
            clear_cache = scenario != "rule_repeat"
            if scenario == "rule_repeat":
                scenario_reports = [
                    ToolResultReport(
                        tool_name="pdflatex",
                        entries=[
                            LogEntry(level=level_from_value("warning"), file="chapter.tex", line=1, text="same warning")
                        ]
                        * count,
                        stats={"entries_count": count},
                    )
                ]
                rule = _make_rule({"rule": "undefined_control"})
            action = partial(apply_ignore, scenario_reports, [rule], language="zh")
            elapsed, matches = _median_ms(action, runs, clear_cache=clear_cache)
            rows.append(
                {
                    "entries": count,
                    "scenario": scenario,
                    "median_ms": elapsed,
                    "matches": matches,
                }
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PyTeXLogs ignore 规则过滤性能基准")
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000, 100000])
    parser.add_argument("--runs", type=int, default=3, help="每个场景计时次数（默认 3）")
    parser.add_argument("--json", type=Path, help="把结果写入 JSON 文件")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs 必须 >= 1")
    if any(size < 1 for size in args.sizes):
        parser.error("--sizes 必须 >= 1")

    rows = measure(args.sizes, args.runs)
    if args.json:
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    header = f"{'条目':>8} {'场景':>12} {'中位数(ms)':>12} {'命中':>8}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(f"{row['entries']:>8} {row['scenario']:>12} {row['median_ms']:>12.2f} {row['matches']:>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
