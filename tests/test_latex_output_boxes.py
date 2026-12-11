"""``\\output`` 活跃期坏盒子的真实日志格式回归。

TeX 实际写出的是 ``... has occurred while \\output is active [2]``（页号方括号）
或 ``active []``（``\\showboxdepth=-1`` 时盒子描述省略），括号写法 ``(7)`` 只是历史
夹具。旧正则只接受 ``(7)``，导致方括号形式整条静默丢失（条目与计数一起消失）。
"""

import pytest

from pytexlogs.parsers.latex import LatexLogParser

#: (日志行, 关键词, 计数键)
_OUTPUT_CASES = [
    (
        "Underfull \\vbox (badness 10000) has occurred while \\output is active [2]",
        "Underfull",
        "underfull_boxes",
    ),
    (
        "Overfull \\vbox (1.48248pt too high) has occurred while \\output is active []",
        "Overfull",
        "overfull_boxes",
    ),
    (
        "Overfull \\hbox (12.0pt too wide) has occurred while \\output is active [iv]",
        "Overfull",
        "overfull_boxes",
    ),
    (
        "Overfull \\hbox (12.0pt too wide) has occurred while \\output is active (7)",
        "Overfull",
        "overfull_boxes",
    ),
    (
        "Underfull \\hbox (badness 1000) has occurred while \\output is active",
        "Underfull",
        "underfull_boxes",
    ),
]


@pytest.mark.parametrize(("log_line", "keyword", "counter"), _OUTPUT_CASES)
def test_output_active_box_is_kept(log_line: str, keyword: str, counter: str) -> None:
    """五种真实/历史写法都必须保留为一条 TYPESET 条目并计数。"""
    parsed = LatexLogParser(root_file="main.tex").parse(log_line + "\n")

    boxes = [e for e in parsed.entries if e.level.value == "typesetting"]
    assert len(boxes) == 1
    assert keyword in boxes[0].text
    assert boxes[0].text == log_line
    # 页号不是行号：行号固定 1，避免给出错误的源码定位。
    assert boxes[0].line == 1
    assert parsed.stats[counter] == 1


def test_output_active_box_does_not_break_file_stack() -> None:
    """坏盒子行里的 ``(badness ...)`` 括号不得吃掉真正的文件栈闭合。"""
    log = (
        "(./sub/ch1.tex\n"
        "Underfull \\vbox (badness 10000) has occurred while \\output is active [3]\n"
        ")\n"
        "LaTeX Warning: Reference `foo' undefined on input line 5.\n"
    )
    parsed = LatexLogParser(root_file="root.tex").parse(log)

    warnings = [e for e in parsed.entries if e.level.value == "warning"]
    assert len(warnings) == 1
    # 子文件已闭合，告警应归属根文件；若括号计数被吃乱则会错误留在 sub/ch1.tex。
    assert warnings[0].file == "root.tex"
    assert parsed.stats["underfull_boxes"] == 1
