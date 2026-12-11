"""跨解析器与报告层共享的结构化诊断 ID。

这些 ID 只识别解析器自己生成的固定文案，不是原始日志文本；因此提示措辞变化
不会改变 ID。缓存、报告转换和预算统计都应从同一份规则得到稳定结果。
"""

from __future__ import annotations

__all__ = ["structural_rule_id"]


def structural_rule_id(text: str) -> str | None:
    """给解析器能结构性判定的条目一个稳定 ID；无法判定时返回 ``None``。"""
    if text.startswith("Overfull \\hbox"):
        return "overfull_hbox"
    if text.startswith("Overfull \\vbox"):
        return "overfull_vbox"
    if text.startswith("Underfull \\hbox"):
        return "underfull_hbox"
    if text.startswith("Underfull \\vbox"):
        return "underfull_vbox"
    if text.startswith("Missing character"):
        return "missing_glyph"
    if text.startswith("Undefined reference") or ("Reference `" in text and "undefined" in text):
        return "undefined_reference"
    if text.startswith("Undefined citation") or ("Citation `" in text and "undefined" in text):
        return "undefined_citation"
    if "Rerun to get cross-references right" in text:
        return "rerun_crossrefs"
    if "rerun Biber" in text or "Rerun to get citations correct" in text:
        return "rerun_bib"
    if text.startswith("LaTeX Font Warning"):
        return "font_warning"
    if "Marginpar on page" in text:
        return "marginpar_moved"
    return None
