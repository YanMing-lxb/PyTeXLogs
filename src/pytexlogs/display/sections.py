"""多 job 分组视图：把结果按 ``(jobname, auxdir)`` 切成可独立渲染的段落。

只做分组与标题文案/转义，不做门禁决策，也不读 argv；标题双语表内聚在本模块。
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..core.models import ToolResultReport
from .formatter import _markup_escape

__all__ = ["job_sections"]

_JOB_HEADER = {
    "zh": "任务 {job} · {auxdir} · 构建结局 {outcome}{fls}",
    "en": "Job {job} · {auxdir} · outcome {outcome}{fls}",
}


def job_sections(reports: Sequence[ToolResultReport], lang: str) -> list[tuple[str, str, list[ToolResultReport]]]:
    """按 ``(jobname, auxdir)`` 分组；单 job 返回空列表走旧的整体渲染。

    返回 ``(markup 标题, plain 标题, 该组结果)``；标题转义沿用 formatter 的
    ``_markup_escape``，避免日志正文里的 ``[...]`` 被 rich 当成样式标签。
    """
    groups: dict[tuple[str, str], list[ToolResultReport]] = {}
    for report in reports:
        key = (getattr(report, "jobname", "") or "", getattr(report, "auxdir", "") or "")
        groups.setdefault(key, []).append(report)
    if len(groups) < 2:
        return []

    template = _JOB_HEADER.get(lang, _JOB_HEADER["zh"])
    sections: list[tuple[str, str, list[ToolResultReport]]] = []
    for (jobname, auxdir), items in sorted(groups.items(), key=lambda item: item[0]):
        outcome = next(
            (item.outcome for item in items if getattr(item, "outcome", "") not in ("", "unknown")),
            "unknown",
        )
        fls_file = next((item.fls_file for item in items if getattr(item, "fls_file", "")), "")
        fls_field = f" · fls={Path(fls_file).name}" if fls_file else ""
        plain = template.format(job=jobname or "?", auxdir=auxdir or ".", outcome=outcome, fls=fls_field)
        sections.append((f"[bold]{_markup_escape(plain)}[/]", plain, items))
    return sections
