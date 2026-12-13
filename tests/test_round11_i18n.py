"""第 11 轮 i18n 修复的定向测试（批次 3 / C1）。

覆盖：
- step_status 失败条目文本按 language 出中/英（rule_id 保持稳定）；
- ConfigError / 配置警告按 lang 出中/英，默认 zh 不变；
- CLI 配置错误在 --lang en 下输出英文；
- engine 操作性 logger 警告英文化。
"""

import logging

import pytest

from pytexlogs import IgnoreSpec, LogLevel, load_config, run_pipeline
from pytexlogs.cli.main import main
from pytexlogs.config import ConfigError


def _failed_report(tmp_path, language):
    return run_pipeline(
        jobname="main",
        auxdir=tmp_path,
        steps=["pdflatex"],
        step_status={"pdflatex": "failed"},
        language=language,
        include_references=False,
    )


def _tool_failed_entries(report):
    return [entry for tool in report.tool_results for entry in tool.entries if entry.rule_id == "tool_failed"]


# ---------------------------------------------------------------- 条目文本


def test_tool_failed_text_english(tmp_path) -> None:
    report = _failed_report(tmp_path, "en")
    entries = _tool_failed_entries(report)
    assert entries
    assert entries[0].text == "Tool pdflatex failed (non-zero exit code and no parseable log)"
    assert entries[0].level == LogLevel.ERROR


def test_tool_failed_text_chinese_default(tmp_path) -> None:
    report = _failed_report(tmp_path, None)
    entries = _tool_failed_entries(report)
    assert entries
    assert entries[0].text == "工具 pdflatex 执行失败（退出码非零，且没有可解析日志）"


# ---------------------------------------------------------------- 配置错误语言


def test_config_error_english(tmp_path) -> None:
    cfg_file = tmp_path / "pytexlogs.toml"
    cfg_file.write_text("width = -1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="width must be a positive integer"):
        load_config(cfg_file, lang="en")
    # 默认仍为中文，保持既有行为。
    with pytest.raises(ConfigError, match="width 必须是正整数"):
        load_config(cfg_file)


def test_config_error_unknown_ignore_field_english(tmp_path) -> None:
    cfg_file = tmp_path / "pytexlogs.toml"
    cfg_file.write_text('[[ignore]]\nreason = "x"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown fields"):
        load_config(cfg_file, lang="en")


def test_config_missing_file_english(tmp_path) -> None:
    with pytest.raises(ConfigError, match="config file not found"):
        load_config(tmp_path / "absent.toml", lang="en")


def test_config_unknown_key_warning_language(tmp_path) -> None:
    cfg_file = tmp_path / "pytexlogs.toml"
    cfg_file.write_text("bogus_key = 1\n", encoding="utf-8")
    en = load_config(cfg_file, lang="en")
    assert en.warnings and "unknown config keys ignored" in en.warnings[0]
    zh = load_config(cfg_file)
    assert zh.warnings and "忽略未知配置项" in zh.warnings[0]


def test_cli_config_error_english(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg_file = tmp_path / "pytexlogs.toml"
    cfg_file.write_text("width = -1\n", encoding="utf-8")
    log = tmp_path / "main.log"
    log.write_text("This is pdfTeX, Version 3.141592653 (TeX Live 2024)\n", encoding="utf-8")
    code = main(["check", str(log), "--config", str(cfg_file), "--lang", "en"])
    err = capsys.readouterr().err
    assert code == 2
    assert "width must be a positive integer" in err


# ---------------------------------------------------------------- engine 日志


def test_engine_ignore_warnings_are_english(tmp_path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.engine"):
        run_pipeline(
            jobname="main",
            auxdir=tmp_path,
            steps=["pdflatex"],
            ignore_specs=[IgnoreSpec(), IgnoreSpec(text="[invalid")],
            include_references=False,
        )
    assert "ignore spec has no conditions" in caplog.text
    assert "is not a valid regex" in caplog.text
    assert "忽略规则" not in caplog.text
