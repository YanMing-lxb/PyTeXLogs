"""``.fls``（``-recorder``）文件索引：确认本次构建真正读过/写过哪些文件。

用途仅限于“构建事实”记录：``pipeline.fls_file`` 指向可用的 ``.fls``，
``parse_fls`` 给出解析后的 INPUT / OUTPUT 列表。这里不据此改写任何条目的
归属文件——``.fls`` 里的顺序与 TeX 日志的文件栈并不等价，静默改归属会
把子文件的错误搬到主文件上。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paths import is_absolute_any

__all__ = ["FLSReport", "collect_fls_missing", "find_usable_fls", "inspect_fls", "parse_fls"]


@dataclass
class FLSReport:
    """``.fls`` 的结构化诊断：记录文件、读写清单与当前缺失项。"""

    path: str
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    missing_outputs: list[str] = field(default_factory=list)


def inspect_fls(path: str | Path) -> FLSReport:
    """解析 ``.fls`` 并检查 INPUT/OUTPUT 当前是否仍然存在。

    只做存在性检查，不解读 TeX 内容；临时文件在构建后被清理时会出现
    ``missing_*``，因此调用方应默认只报告、不直接判失败。
    """
    fls_path = Path(path)
    parsed = parse_fls(fls_path)
    missing_inputs = [item for item in parsed["inputs"] if not Path(item).exists()]
    missing_outputs = [item for item in parsed["outputs"] if not Path(item).exists()]
    return FLSReport(
        path=str(fls_path),
        inputs=parsed["inputs"],
        outputs=parsed["outputs"],
        missing_inputs=missing_inputs,
        missing_outputs=missing_outputs,
    )


def parse_fls(path: str | Path) -> dict[str, list[str]]:
    """解析 ``.fls``，返回 ``{"inputs": [...], "outputs": [...]}``（去重保序）。

    相对路径优先按 recorder 的 ``PWD`` 行解析（``-output-directory`` 构建时
    ``.fls`` 位于输出目录，但 ``PWD`` 指向真正的编译工作目录）；没有 ``PWD``
    时才回退到 ``.fls`` 所在目录。遇到无法识别的行直接跳过，recorder 文件在
    不同 TeX 发行版里会有额外指令，不能因此整体失败。
    """
    fls_path = Path(path)
    base = fls_path.parent
    workdir: Path | None = None
    inputs: list[str] = []
    outputs: list[str] = []
    seen_inputs: set[str] = set()
    seen_outputs: set[str] = set()

    try:
        lines = fls_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"inputs": [], "outputs": []}

    for line in lines:
        kind, _, raw = line.strip().partition(" ")
        if kind == "PWD":
            if raw:
                # ``.fls`` 可能由另一类系统生成（Windows 的 ``C:/...`` 在 Linux 上
                # 不是绝对路径），跨平台绝对路径按原样保留，不拼本地 auxdir。
                pwd = Path(raw)
                workdir = pwd if (pwd.is_absolute() or is_absolute_any(raw)) else (base / pwd)
            continue
        if kind not in ("INPUT", "OUTPUT") or not raw:
            continue
        candidate = Path(raw)
        resolved = str(
            candidate if (candidate.is_absolute() or is_absolute_any(raw)) else ((workdir or base) / candidate)
        )
        target, seen = (inputs, seen_inputs) if kind == "INPUT" else (outputs, seen_outputs)
        if resolved not in seen:
            seen.add(resolved)
            target.append(resolved)
    return {"inputs": inputs, "outputs": outputs}


def find_usable_fls(auxdir: str | Path, jobname: str) -> Path | None:
    """返回本次构建可用的 ``<jobname>.fls``；缺失、过期或歧义时返回 ``None``。

    过期判定：同目录存在 ``<jobname>.log`` 且 ``.fls`` 的 mtime 更早，说明它是
    上一次构建的残留，不能拿来描述这一次。多个候选（不同大小写/后缀）时同样
    放弃，避免猜错。
    """
    directory = Path(auxdir)
    candidates = sorted(path for path in directory.glob(f"{jobname}.fls") if path.is_file())
    if len(candidates) != 1:
        return None
    fls_path = candidates[0]
    log_path = directory / f"{jobname}.log"
    if log_path.exists():
        try:
            if fls_path.stat().st_mtime < log_path.stat().st_mtime:
                return None
        except OSError:
            return None
    return fls_path


def collect_fls_missing(results: Sequence[Any]) -> tuple[list[str], list[str]]:
    """汇总各结果 ``.fls`` 的缺失 INPUT/OUTPUT；无 ``.fls`` 时返回空列表。

    按 ``result.fls_file`` 去重，避免同一个 .fls 被多条工具结果重复计数。
    返回 ``(missing_inputs, missing_outputs)``，各自排序后返回。
    """
    inputs: set[str] = set()
    outputs: set[str] = set()
    seen: set[str] = set()
    for result in results:
        fls_file = getattr(result, "fls_file", "") or ""
        if not fls_file or fls_file in seen:
            continue
        seen.add(fls_file)
        report = inspect_fls(fls_file)
        inputs.update(report.missing_inputs)
        outputs.update(report.missing_outputs)
    return sorted(inputs), sorted(outputs)
