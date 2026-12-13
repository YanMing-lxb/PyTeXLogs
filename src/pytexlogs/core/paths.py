"""文件系统事实：项目目录发现、jobname / 主文件 / 辅助目录推导。

纯文件系统读取，不打印、不读 argv、不决定退出码；扫描得到的提示文案由 CLI 边界
再组装。多个调用方（报告装配、目录输入适配）共用同一套推导口径。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path, PurePosixPath, PureWindowsPath

__all__ = [
    "derive_locations",
    "find_jobname_from_logs",
    "find_tex_in_dir",
    "is_absolute_any",
    "iter_project_dirs",
    "other_job_logs",
]

#: 目录模式找不到任何线索时的兜底 jobname。
_DEFAULT_JOBNAME = "pytexlogs_default"


def is_absolute_any(path: str | Path) -> bool:
    """路径在 POSIX 或 Windows 任一约定下是否为绝对路径。

    Windows 构建产出的 ``.log`` / ``.fls`` 可能在 Linux/macOS 上被解析，反之
    亦然。只用 ``Path.is_absolute()`` 会把 ``C:/Users/...`` 当成相对路径再拼上
    本地目录，得到 ``/aux/C:/Users/...`` 这种既不存在也无意义的混合路径；识别
    出“另一种约定下的绝对路径”后原样保留，定位信息才不会失真。
    """
    raw = str(path)
    return PurePosixPath(raw).is_absolute() or PureWindowsPath(raw).is_absolute()


def find_tex_in_dir(d: Path) -> str | None:
    """在目录里找「带 ``\\documentclass`` 的 .tex」的 stem；找不到再退回首个 .tex。"""
    candidates = sorted(d.glob("*.tex"))
    for f in candidates:
        try:
            # 只读头部即可判断 \documentclass；不要先把整份大文件读进内存。
            with f.open("r", encoding="utf-8", errors="ignore") as fh:
                head = fh.read(65536)
        except OSError:
            continue
        if "\\documentclass" in head:
            return f.stem
    return candidates[0].stem if candidates else None


def find_jobname_from_logs(d: Path) -> str | None:
    """目录里没有 .tex 时，用体积最大的 .log 的 stem 作为 jobname。

    Build/Auxiliary 目录通常只有 ``main.log``，这是最常见的场景；取最大的
    那个可以避开 ``latexmk`` 留下的零字节占位日志。
    """
    logs = [p for p in d.glob("*.log") if p.is_file()]
    if not logs:
        return None

    def _size(path: Path) -> int:
        try:
            return path.stat().st_size
        except OSError:
            return -1

    return max(logs, key=_size).stem


def iter_project_dirs(root: Path) -> list[Path]:
    """递归找出真正含日志/源码的目录，避免对空目录也跑一遍 pipeline。

    3.15 的 ``Path.walk`` 允许在遍历时裁剪 hidden 子目录，比先 ``rglob`` 出
    全部节点再过滤更直接；排序保持确定，避免不同文件系统返回顺序影响批量输出。
    """
    candidates: list[Path] = []
    for directory, dirnames, _files in root.walk():
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        if any(directory.glob("*.log")) or any(directory.glob("*.tex")):
            candidates.append(directory)
    return sorted(candidates, key=lambda p: (p != root, p.as_posix()))


def other_job_logs(d: Path, jobname: str) -> list[str]:
    """目录里不属于当前 jobname 的非空 ``.log`` 的 stem（排序、去重）。

    目录模式只消费 ``{jobname}.*``；同目录还有其它 job 的日志时必须让用户
    知道它们没有被解析，而不是静默消失。零字节占位日志不提示。
    """
    others: set[str] = set()
    for log in d.glob("*.log"):
        if not log.is_file() or log.stem == jobname:
            continue
        try:
            if log.stat().st_size > 0:
                others.add(log.stem)
        except OSError:
            continue
    return sorted(others)


def derive_locations(
    paths: Sequence[str],
    *,
    explicit_jobname: str | None = None,
    explicit_root: str | None = None,
) -> tuple[str, str, str]:
    """从输入路径推导 ``(jobname, root_file, auxdir)`` 报告装配位置。

    - 目录输入：auxdir 为该目录，jobname 优先显式值，其次目录里的 .tex / 最大 .log；
    - 文件输入：auxdir 为其父目录，jobname 优先显式值，其次文件名 stem；
    - 空输入：auxdir 为当前工作目录，jobname 走兜底值。
    """
    resolved = [Path(p) for p in (paths or []) if p and p != "-"]
    first = resolved[0] if resolved else None

    if first is not None and first.is_dir():
        auxdir = str(first)
        jobname = explicit_jobname or find_tex_in_dir(first) or find_jobname_from_logs(first) or _DEFAULT_JOBNAME
        root_file = str(explicit_root) if explicit_root else ""
    elif first is not None:
        auxdir = str(first.parent)
        jobname = explicit_jobname or first.stem
        root_file = str(explicit_root) if explicit_root else str(first)
    else:
        auxdir = str(Path.cwd())
        jobname = explicit_jobname or _DEFAULT_JOBNAME
        root_file = str(explicit_root) if explicit_root else ""

    return jobname, root_file, auxdir
