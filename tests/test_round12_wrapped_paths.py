"""第 12 轮：文件栈路径被 ``max_print_line`` 折断后的续行粘合。

覆盖：
- 正例：Windows 绝对路径在字符中间断开后仍还原为完整路径（编辑器跳转 / SARIF / diff 依赖它）；
- 反例：行尾空白、缩进续行、``!`` 开头的错误帧、条目起始行、超长脏数据都不粘合；
- 回归：正常闭合的栈项与包名提示行不受影响。
"""

from pytexlogs.parsers.latex import LatexLogParser

#: 断行点取真实 MiKTeX 日志的 78 列位置，前段末尾落在 ``works`` 中间。
_DEEP_HEAD = r"C:\Users\someone\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode\works"
_DEEP_TAIL = r"pace\main.tex"
_DEEP_FULL = _DEEP_HEAD + _DEEP_TAIL


def _parse(*lines: str, root_file: str = "main.tex"):
    return LatexLogParser(root_file=root_file).parse("\n".join(lines))


def test_wrapped_stack_path_is_rejoined():
    result = _parse(
        "This is XeTeX, Version 3.141592653-2.6-0.999996 (MiKTeX 24.1)",
        "(./main.tex",
        "(" + _DEEP_HEAD,
        _DEEP_TAIL,
        "LaTeX Warning: Reference `x' undefined on input line 5.",
        ")",
        "Output written on main.pdf (1 page).",
    )
    files = {entry.file for entry in result.entries}
    assert _DEEP_FULL in files, files
    assert _DEEP_HEAD not in files, "折行前段不应再作为独立文件出现"


def test_rejoined_path_keeps_line_number():
    result = _parse(
        "(./main.tex",
        "(" + _DEEP_HEAD,
        _DEEP_TAIL,
        "LaTeX Warning: Reference `x' undefined on input line 42.",
        ")",
    )
    entry = next(e for e in result.entries if e.file == _DEEP_FULL)
    assert entry.line == 42


def test_trailing_space_blocks_join():
    """行尾带空白说明 TeX 不会在此折行，属于正常文本，不应粘合。"""
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(" + _DEEP_HEAD + " ", _DEEP_TAIL])
    assert parser._join_wrapped_stack_paths(text) == text


def test_indented_continuation_blocks_join():
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(" + _DEEP_HEAD, "    " + _DEEP_TAIL])
    assert parser._join_wrapped_stack_paths(text) == text


def test_bang_continuation_blocks_join():
    """``(! LaTeX Error`` 这类错误帧续行以 ``!`` 开头，必须保持独立。"""
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(" + _DEEP_HEAD, "! Undefined control sequence."])
    assert parser._join_wrapped_stack_paths(text) == text


def test_entry_start_continuation_blocks_join():
    parser = LatexLogParser(root_file="main.tex")
    continuation = "LaTeX Warning: Reference `x' undefined on input line 3."
    text = "\n".join(["(" + _DEEP_HEAD, continuation])
    assert parser._join_wrapped_stack_paths(text) == text


def test_over_long_join_stops_after_first_segment():
    """达到拼接上限后不再追加后续行，避免把无关内容一路吞进路径。"""
    parser = LatexLogParser(root_file="main.tex")
    long_tail = "x" * 600
    text = "\n".join(["(" + _DEEP_HEAD, long_tail, "second-tail"])
    joined = parser._join_wrapped_stack_paths(text)
    lines = joined.split("\n")
    assert lines[0].endswith(long_tail)
    assert lines[1] == "second-tail"


def test_join_stops_once_suffix_complete():
    """断点落在扩展名中间时，拼回完整后缀后必须停止，不能吞掉后续正常输出。"""
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(
        [
            "(C:/tex/latex/ctex/ctexar",
            "t.cls",
            "File: ctexart.cls 2024/06/01 v2.5.10",
        ]
    )
    lines = parser._join_wrapped_stack_paths(text).split("\n")
    assert lines[0] == "(C:/tex/latex/ctex/ctexart.cls"
    assert lines[1] == "File: ctexart.cls 2024/06/01 v2.5.10"


def test_multiple_parenthesis_line_is_untouched():
    """同一行出现多个 ``(`` 时不做推断，避免误吞后续栈项。"""
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(./a.tex (./b.sty", "tail"])
    assert parser._join_wrapped_stack_paths(text) == text


def test_closed_stack_item_is_untouched():
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(./main.tex", "(ctex) mode.", ")"])
    assert parser._join_wrapped_stack_paths(text) == text


def test_non_path_parenthesis_is_untouched():
    parser = LatexLogParser(root_file="main.tex")
    text = "\n".join(["(see the transcript file for additional information)", "next"])
    assert parser._join_wrapped_stack_paths(text) == text


# ---------------------------------------------------------------- 真实日志形态


_LONG_PATH = (
    r"C:\Users\someone\AppData\Local\Doubao\User Data\Default\.doubao\agent_mode"
    r"\workspace\sessions\38459905366055170\agents\m_0cwr3gbNE2B\smoke_project"
    r"\Auxiliary\main.aux"
)


def _hard_wrap(text: str, width: int = 79) -> list[str]:
    """按 TeX 的 max_print_line 硬折行。"""
    return [text[i : i + width] for i in range(0, len(text), width)]


def test_stack_item_after_closing_paren_is_rejoined():
    """真实日志里长路径常写作 ``) (C:\\...``，括号不在行首也必须能粘回。"""
    item = ") (" + _LONG_PATH
    lines = _hard_wrap(item)
    assert len(lines) > 2, "用例需要至少三段，才能覆盖多段拼接"
    parser = LatexLogParser(root_file="main.tex")
    assert parser._join_wrapped_stack_paths("\n".join(lines)) == item


def test_wrapped_after_closing_paren_reaches_entries():
    log = "\n".join(
        [
            "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)",
            "(./main.tex",
            *(_hard_wrap(") (" + _LONG_PATH)),
            "LaTeX Warning: Reference `x' undefined on input line 7.",
            ")",
            "Transcript written on main.log.",
        ]
    )
    result = LatexLogParser(root_file="main.tex").parse(log)
    files = [e.file for e in result.entries]
    assert any(f and f.endswith(r"Auxiliary\main.aux") for f in files), files
    assert all(not f.endswith(r"\Auxiliary") for f in files), files
