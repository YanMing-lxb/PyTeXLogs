"""第 13 轮审查修复：``max_entries = 0``、负数校验与 argparse 缩写参数。"""

from __future__ import annotations

from pytexlogs.cli._adapters import explicit_config_flags, mentions_option
from pytexlogs.cli.main import main

_LOG_HEADER = "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"


def _write_log(tmp_path, count: int = 5):
    log = tmp_path / "main.log"
    warnings = "".join(f"LaTeX Warning: Reference `r{i}' undefined on input line {i}.\n" for i in range(1, count + 1))
    log.write_text(_LOG_HEADER + "(./main.tex\n" + warnings + ")\nNo pages of output.\n", encoding="utf-8")
    return log


def _write_config(tmp_path, text: str):
    path = tmp_path / "pytexlogs.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------- max_entries = 0


def test_zero_max_entries_shows_everything(tmp_path, monkeypatch, capsys):
    """配置写 0（与 ``--max-entries 0`` 同义）必须展示全部，而不是用法错误。"""
    log = _write_log(tmp_path)
    _write_config(tmp_path, "max_entries = 0\n")
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(log), "--severity", "all", "--lang", "zh"])
    out = capsys.readouterr().out
    assert code == 0
    assert out.count("main.tex:") == 5, out
    assert "还有" not in out, out


def test_negative_max_entries_still_rejected(tmp_path, monkeypatch, capsys):
    log = _write_log(tmp_path)
    _write_config(tmp_path, "max_entries = -1\n")
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(log), "--lang", "zh"])
    err = capsys.readouterr().err
    assert code == 2
    assert "max_entries" in err


# ---------------------------------------------------------------- 缩写参数


def test_explicit_config_flags_normalizes_abbreviations():
    assert explicit_config_flags(["--max-e", "4"]) == {"--max-entries"}
    assert explicit_config_flags(["--max-entries=4"]) == {"--max-entries"}
    assert explicit_config_flags(["--sev", "all"]) == {"--severity"}
    assert explicit_config_flags(["--max-r", "x=1"]) == {"--max-rule"}
    # 多义前缀不作为显式项（argparse 自身会拒绝这种写法）
    assert explicit_config_flags(["--max-"]) == set()
    assert explicit_config_flags(["-o", "out.txt"]) == set()


def test_abbreviated_max_entries_beats_config(tmp_path, monkeypatch, capsys):
    """``--max-e 4`` 与 ``--max-entries 4`` 等价，配置值不得再盖掉它。"""
    log = _write_log(tmp_path)
    _write_config(tmp_path, "max_entries = 1\n")
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(log), "--severity", "all", "--max-e", "4", "--lang", "zh"])
    out = capsys.readouterr().out
    assert code == 0
    assert out.count("main.tex:") == 4, out


def test_abbreviated_severity_beats_config(tmp_path, monkeypatch, capsys):
    log = _write_log(tmp_path)
    _write_config(tmp_path, 'severity = "error"\n')
    monkeypatch.chdir(tmp_path)
    main(["check", str(log), "--sev", "all", "--lang", "zh"])
    out = capsys.readouterr().out
    assert out.count("main.tex:") == 5, out


# ---------------------------------------------------------------- 命令行负值


def test_negative_max_entries_rejected_from_cli(tmp_path, monkeypatch, capsys):
    """命令行负数与配置侧同口径：用法错误，不静默变成「一条都不展示」。"""
    log = _write_log(tmp_path)
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(log), "--max-entries", "-5", "--lang", "zh"])
    err = capsys.readouterr().err
    assert code == 2
    assert "--max-entries" in err


def test_negative_max_entries_rejected_in_english(tmp_path, monkeypatch, capsys):
    log = _write_log(tmp_path)
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(log), "--max-entries", "-1", "--lang", "en"])
    err = capsys.readouterr().err
    assert code == 2
    assert "non-negative" in err
    assert "必须" not in err


# ---------------------------------------------------------------- top-boxes 缩写


def test_mentions_option_accepts_unambiguous_prefix():
    assert mentions_option(["--top-b", "5"], "--top-boxes")
    assert mentions_option(["--top-boxes=5"], "--top-boxes")
    assert not mentions_option(["--"], "--top-boxes")
    assert not mentions_option(["--max-e", "4"], "--top-boxes")


def test_top_boxes_hint_for_abbreviated_flag(tmp_path, monkeypatch, capsys):
    """``--top-b 5`` 与 ``--top-boxes 5`` 同样要提示排行会空转。"""
    log = _write_log(tmp_path)
    monkeypatch.chdir(tmp_path)
    main(["check", str(log), "--top-b", "5", "--lang", "zh"])
    err = capsys.readouterr().err
    assert "--top-boxes" in err


# ---------------------------------------------------------------- 库层 0 = 全量


def test_library_zero_max_entries_means_unlimited():
    """``print_summary(max_entries=0)`` 与 CLI / 配置同义：不折叠。"""
    from io import StringIO

    from pytexlogs import LogEntry, LogLevel, ParsedLog, print_summary

    entries = [LogEntry(level=LogLevel.WARNING, file="main.tex", line=i, text=f"warning {i}") for i in range(1, 4)]
    log = ParsedLog(entries=entries, tool_name="pdflatex", category="latex")
    buf = StringIO()
    print_summary([log], use_logger=False, language="zh", show_footer=False, max_entries=0, stream=buf)
    out = buf.getvalue()
    assert out.count("main.tex:") == 3, out
    assert "还有" not in out
