"""PyTeXLogs 启动性能基准：CLI 命令矩阵的耗时与峰值内存.

用法::

    uv run python tools/bench_startup.py                # 默认 10 次，表格输出
    uv run python tools/bench_startup.py --runs 20      # 更稳的中位数
    uv run python tools/bench_startup.py --json .bench/phase0.json
    uv run python tools/bench_startup.py --memory       # 附带峰值工作集

测量口径：
- 每个用例先跑 1 次预热，再计时 N 次，取中位数（ms）；
- 入口优先用 ``.venv`` 里的 ``pytexlogs`` 控制台脚本，找不到时退回
  ``python -m pytexlogs.cli``，保证与用户实际调用一致；
- ``--memory`` 让子进程**自报**峰值工作集（Windows 下 ``GetProcessMemoryInfo``），
  只对库级用例（import / parse）有意义：控制台脚本是 launcher 再拉起解释器，
  从父进程采样会量到 stub 而不是真实进程。非 Windows 平台跳过。

为什么不用 ``timeit`` 在进程内测：CLI 的主要成本是解释器启动与导入图，
必须在**新进程**里量才有意义。
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMALL_LOG = ROOT / "tests" / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"
BIG_LOG = Path(tempfile.gettempdir()) / "pytexlogs_bench_big.log"
BIG_LOG_REPEAT = 60

#: 子进程自报峰值工作集的尾巴；拼在业务代码之后执行。
_PEAK_SNIPPET = r"""
import ctypes, ctypes.wintypes as _wt
_k = ctypes.WinDLL("kernel32")
_p = ctypes.WinDLL("psapi")
class _PMC(ctypes.Structure):
    _fields_ = [("cb", _wt.DWORD), ("PageFaultCount", _wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
_p.GetProcessMemoryInfo.argtypes = [_wt.HANDLE, ctypes.POINTER(_PMC), _wt.DWORD]
_p.GetProcessMemoryInfo.restype = _wt.BOOL
_k.GetCurrentProcess.restype = _wt.HANDLE
_m = _PMC()
_m.cb = ctypes.sizeof(_PMC)
_ok = _p.GetProcessMemoryInfo(_k.GetCurrentProcess(), ctypes.byref(_m), _m.cb)
print(round(_m.PeakWorkingSetSize / 1024 / 1024, 1) if _ok else -1.0)
"""

#: 这些变量由宿主工具（uv / 豆包运行时）注入，会让子进程多扫一条巨大的 PYTHONPATH
#: 或把 .pyc 重定向到冷缓存，实测可把 `python -c pass` 从 45 ms 抬到 95 ms。
#: 基准要量的是“普通用户 shell 里跑 pytexlogs”，因此对子进程清理掉。
_ENV_DROP = frozenset(
    {
        "PYTHONPATH",
        "PYTHONPYCACHEPREFIX",
        "PYTHONHOME",
        "PYTHONSTARTUP",
        "UV_RUN_RECURSION_DEPTH",
    }
)


def _child_env() -> dict[str, str]:
    """构造子进程环境：去掉宿主注入的 Python 相关变量。"""
    env = {key: value for key, value in os.environ.items() if key not in _ENV_DROP}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _cli_prefix() -> list[str]:
    """定位控制台入口：优先 venv 脚本，其次 ``python -m pytexlogs.cli``。"""
    bindir = "Scripts" if os.name == "nt" else "bin"
    for name in ("pytexlogs.exe", "pytexlogs"):
        candidate = ROOT / ".venv" / bindir / name
        if candidate.exists():
            return [str(candidate)]
    return [sys.executable, "-m", "pytexlogs.cli"]


def _ensure_big_log() -> Path:
    """生成 3.4 MB 合成日志（fixture 重复 60 次），用于观察解析吞吐。"""
    if not BIG_LOG.exists() or BIG_LOG.stat().st_size < 3_000_000:
        text = SMALL_LOG.read_text(encoding="utf-8", errors="replace")
        BIG_LOG.write_text(text * BIG_LOG_REPEAT, encoding="utf-8", errors="replace")
    return BIG_LOG


def _version() -> str:
    """从源码读版本号，避免为此导入整个包。"""
    version_file = ROOT / "src" / "pytexlogs" / "base" / "version.py"
    for line in version_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip("\"'")
    return "unknown"


def _run_once(cmd: list[str]) -> float:
    """跑一次命令并返回耗时（ms）。"""
    start = time.perf_counter()
    subprocess.run(cmd, cwd=ROOT, env=_child_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return (time.perf_counter() - start) * 1000


def _measure_peak(code: str) -> float | None:
    """让子进程执行 code 并自报峰值工作集（MB）；非 Windows 返回 None。"""
    if os.name != "nt":
        return None
    proc = subprocess.run(
        [sys.executable, "-c", code + _PEAK_SNIPPET],
        cwd=ROOT,
        env=_child_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode != 0 or not lines:
        return None
    try:
        value = float(lines[-1])
    except ValueError:
        return None
    return value if value > 0 else None


def _bench_case(cmd: list[str], runs: int) -> dict[str, float]:
    """预热 1 次后计时 runs 次，返回中位数/最小/最大。"""
    _run_once(cmd)
    times = [_run_once(cmd) for _ in range(runs)]
    times.sort()
    return {
        "median": round(statistics.median(times), 1),
        "min": round(times[0], 1),
        "max": round(times[-1], 1),
    }


def _build_cases() -> list[tuple[str, list[str], str | None]]:
    """返回 (用例名, 计时命令, 内存自报代码或 None)。"""
    cli = _cli_prefix()
    big = _ensure_big_log()
    return [
        ("bare python", [sys.executable, "-c", "pass"], "pass"),
        ("import pytexlogs", [sys.executable, "-c", "import pytexlogs"], "import pytexlogs"),
        (
            "parse 3.4MB",
            [sys.executable, "-c", f"import pytexlogs; pytexlogs.parse_log_file(r'{big}')"],
            f"import pytexlogs; pytexlogs.parse_log_file(r'{big}')",
        ),
        ("--version", [*cli, "--version"], None),
        ("--help", [*cli, "--help"], None),
        ("--completion", [*cli, "--completion", "powershell"], None),
        ("check small", [*cli, "check", str(SMALL_LOG)], None),
        ("summary small", [*cli, "summary", str(SMALL_LOG)], None),
        ("export json", [*cli, "export", str(SMALL_LOG), "--format", "json"], None),
        ("export sarif", [*cli, "export", str(SMALL_LOG), "--format", "sarif"], None),
        ("explain", [*cli, "explain", "Missing character"], None),
        ("check 3.4MB", [*cli, "check", str(big)], None),
    ]


def _print_table(rows: list[tuple[str, dict[str, float], float | None]], *, memory: bool) -> None:
    """输出对齐表格（用例列左对齐，数字右对齐）。"""
    head = ("用例", "median", "min", "max") + (("peak MB",) if memory else ())
    body: list[tuple[str, ...]] = []
    for name, data, peak in rows:
        cells = [name, f"{data['median']:.1f}", f"{data['min']:.1f}", f"{data['max']:.1f}"]
        if memory:
            cells.append(f"{peak:.1f}" if peak is not None else "-")
        body.append(tuple(cells))

    widths = [max(len(head[i]), *(len(row[i]) for row in body)) for i in range(len(head))]
    header = "  ".join(h.ljust(widths[i]) if i == 0 else h.rjust(widths[i]) for i, h in enumerate(head))
    print(header)
    print("-" * len(header))
    for row in body:
        print("  ".join(cell.ljust(widths[i]) if i == 0 else cell.rjust(widths[i]) for i, cell in enumerate(row)))


def main() -> int:
    parser = argparse.ArgumentParser(description="PyTeXLogs 启动性能基准")
    parser.add_argument("--runs", type=int, default=10, help="每个用例计时次数（默认 10）")
    parser.add_argument("--json", type=Path, default=None, help="把结果写入 JSON 文件")
    parser.add_argument("--memory", action="store_true", help="附带子进程自报峰值工作集（仅 Windows）")
    parser.add_argument("--only", default=None, help="只跑名字包含该子串的用例")
    args = parser.parse_args()

    if args.runs < 1:
        parser.error("--runs 必须 >= 1")

    cases = _build_cases()
    if args.only:
        cases = [(name, cmd, code) for name, cmd, code in cases if args.only in name]
        if not cases:
            parser.error(f"没有匹配 {args.only!r} 的用例")

    results: dict[str, dict[str, float | None]] = {}
    rows: list[tuple[str, dict[str, float], float | None]] = []
    for name, cmd, code in cases:
        data = _bench_case(cmd, args.runs)
        peak = _measure_peak(code) if (args.memory and code) else None
        results[name] = {**data, "peak_mb": peak}
        rows.append((name, data, peak))
        print(f"[done] {name}", file=sys.stderr)

    print()
    _print_table(rows, memory=args.memory)

    payload = {
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "cpu_count": os.cpu_count(),
            "pytexlogs": _version(),
            "entry": _cli_prefix(),
            "runs": args.runs,
        },
        "cases": results,
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[json] {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
