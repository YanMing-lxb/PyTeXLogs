"""第 12 轮批次 C：help 退出码、``max_entries`` 配置。"""

from __future__ import annotations

import pytest

from pytexlogs.cli.args import build_parser
from pytexlogs.cli.main import main
from pytexlogs.config import ConfigError, load_config


def _write_config(directory, text: str):
    path = directory / "pytexlogs.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------- help 退出码


def _help_text() -> str:
    return build_parser().format_help()


def test_help_mentions_explain_exit_code():
    text = _help_text()
    assert "explain 未匹配" in text


def test_help_mentions_diff_regression():
    assert "fail-on-regression" in _help_text()


# ---------------------------------------------------------------- max_entries 配置


def test_config_accepts_max_entries(tmp_path):
    path = _write_config(tmp_path, "max_entries = 12\n")
    assert load_config(explicit=path).max_entries == 12


def test_config_accepts_zero_max_entries_as_unlimited(tmp_path):
    path = _write_config(tmp_path, "max_entries = 0\n")
    assert load_config(explicit=path).max_entries == 0


def test_config_rejects_negative_max_entries(tmp_path):
    path = _write_config(tmp_path, "max_entries = -1\n")
    with pytest.raises(ConfigError, match="max_entries"):
        load_config(explicit=path)


def test_config_rejects_bool_max_entries(tmp_path):
    path = _write_config(tmp_path, "max_entries = true\n")
    with pytest.raises(ConfigError, match="max_entries"):
        load_config(explicit=path)


def test_max_entries_from_config_reaches_check(tmp_path, monkeypatch, capsys):
    """配置文件里的 max_entries 必须真的限制展示条数。"""
    log = tmp_path / "main.log"
    warnings = "".join(f"LaTeX Warning: Reference `r{i}' undefined on input line {i}.\n" for i in range(1, 6))
    log.write_text(
        "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"
        "(./main.tex\n" + warnings + ")\nNo pages of output.\nTranscript written on main.log.\n",
        encoding="utf-8",
    )
    _write_config(tmp_path, "max_entries = 2\n")
    monkeypatch.chdir(tmp_path)
    main(["check", str(log), "--severity", "all", "--lang", "zh"])
    out = capsys.readouterr().out
    assert out.count("main.tex:") <= 2, out


def test_explicit_max_entries_overrides_config(tmp_path, monkeypatch, capsys):
    log = tmp_path / "main.log"
    warnings = "".join(f"LaTeX Warning: Reference `r{i}' undefined on input line {i}.\n" for i in range(1, 6))
    log.write_text(
        "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024)\n"
        "(./main.tex\n" + warnings + ")\nNo pages of output.\nTranscript written on main.log.\n",
        encoding="utf-8",
    )
    _write_config(tmp_path, "max_entries = 1\n")
    monkeypatch.chdir(tmp_path)
    main(["check", str(log), "--severity", "all", "--max-entries", "4", "--lang", "zh"])
    out = capsys.readouterr().out
    assert out.count("main.tex:") > 1, out
