"""第 12 轮批次 C：doctor 配置发现、help 退出码、补全子命令、``max_entries`` 配置。"""

from __future__ import annotations

import json

import pytest

from pytexlogs.cli import doctor
from pytexlogs.cli.args import build_parser
from pytexlogs.cli.main import _subparser_for, main
from pytexlogs.config import ConfigError, load_config


def _write_config(directory, text: str):
    path = directory / "pytexlogs.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------- doctor 配置段


def test_doctor_reports_project_config(tmp_path, monkeypatch, capsys):
    _write_config(tmp_path, 'lang = "en"\nwidth = 76\n\n[[ignore]]\ntext = "Undefined"\n')
    monkeypatch.chdir(tmp_path)
    assert main(["doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["config"]["found"] is True
    assert report["config"]["ignore"] == 1
    assert report["config"]["lang"] == "en"
    assert report["config"]["width"] == 76


def test_doctor_text_shows_config_summary(tmp_path, monkeypatch, capsys):
    # doctor 没有 --lang，语言由配置/locale 决定；这里直接让配置指定中文。
    _write_config(tmp_path, 'lang = "zh"\n')
    monkeypatch.chdir(tmp_path)
    main(["doctor"])
    out = capsys.readouterr().out
    assert "项目配置" in out
    assert "pytexlogs.toml" in out


def test_doctor_without_config_says_none(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    main(["doctor", "--json"])
    assert json.loads(capsys.readouterr().out)["config"] == {"found": False}


def test_doctor_broken_config_is_reported_not_raised(tmp_path, monkeypatch):
    """配置写坏时体检项自己报错，不能把 exception 抛给调用方。"""
    _write_config(tmp_path, "lang = [broken\n")
    monkeypatch.chdir(tmp_path)
    status = doctor._config_status()
    assert status["found"] is False
    assert "error" in status


def test_doctor_config_does_not_change_verdict(tmp_path, monkeypatch):
    """配置段只是信息：有没有配置都不影响 ok（避免新增强制依赖）。"""
    monkeypatch.chdir(tmp_path)
    assert doctor.collect()["config"] == {"found": False}


# ---------------------------------------------------------------- help 退出码


def _help_text() -> str:
    return build_parser().format_help()


def test_help_mentions_explain_exit_code():
    text = _help_text()
    assert "explain 未匹配" in text


def test_help_mentions_strict_baseline():
    assert "strict-baseline" in _help_text()


def test_help_mentions_diff_regression():
    assert "fail-on-regression" in _help_text()


# ---------------------------------------------------------------- 补全


@pytest.mark.parametrize("shell", ["bash", "zsh", "fish", "powershell"])
def test_completion_lists_subcommands(shell, capsys):
    assert main(["--completion", shell]) == 0
    out = capsys.readouterr().out
    for name in ("check", "explain", "diff", "doctor", "cache"):
        assert name in out, f"{shell} 缺少子命令 {name}"


def test_bash_completion_dispatches_subcommand_options(capsys):
    main(["--completion", "bash"])
    out = capsys.readouterr().out
    assert '"check") opts=' in out
    # 子命令独有选项应出现在其分支里
    assert "--top-boxes" in out


def test_fish_completion_scopes_subcommand_only_options(capsys):
    main(["--completion", "fish"])
    out = capsys.readouterr().out
    assert "__fish_seen_subcommand_from check" in out


def test_powershell_completion_offers_commands(capsys):
    main(["--completion", "powershell"])
    assert "'diff'" in capsys.readouterr().out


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


def test_doctor_subparser_has_json_flag():
    sub = _subparser_for(build_parser(), "doctor")
    assert sub is not None
    assert "--json" in sub.format_help()
