"""第 11 轮 UX 修复的定向测试（批次 1）。

覆盖：
- A1-① 配置加载入口进入顶层公共 API（Config/ConfigError/IgnoreSpec/load_config）；
- A3-① format_footer(language=...) 临时覆盖语言且不污染上下文；
- B1   编辑器跳行模板扩展 + 无文件信息条目跳过（不再打开 unknown.tex）；
- B2   cwd 回退明示 + 纯日志目录识别；
- B3   目录模式提示其它 job 的未解析日志；
- B5   --top-boxes 在默认 severity 下给出提示；
- B6   diff --fail-on-regression help 与实际行为一致。
"""

from types import SimpleNamespace

import pytest

from pytexlogs import (
    Config,
    ConfigError,
    IgnoreSpec,
    LogEntry,
    LogLevel,
    format_footer,
    load_config,
    set_summary_language,
)
from pytexlogs.cli.args import _apply_editor_template, build_parser
from pytexlogs.cli.main import _open_entries, _other_job_logs, _subparser_for, main

_CLEAN_LOG = (
    "This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024) "
    "(preloaded format=pdflatex)\n"
    "entering extended mode\n"
    "(./main.tex\nLaTeX2e <2024-06-01>\n)\n"
    "Output written on main.pdf (1 page, 1234 bytes).\n"
    "Transcript written on main.log.\n"
)


@pytest.fixture(autouse=True)
def _restore_summary_language():
    """CLI/页脚测试会动全局语言上下文；每个用例后恢复 zh，避免串扰。"""
    yield
    set_summary_language("zh")


# ---------------------------------------------------------------- A1-① 公共 API


def test_config_symbols_are_public_and_real() -> None:
    import pytexlogs
    from pytexlogs import config as config_mod

    for name in ("Config", "ConfigError", "IgnoreSpec", "load_config"):
        assert name in pytexlogs.__all__
        assert getattr(pytexlogs, name) is getattr(config_mod, name)


def test_load_config_smoke_no_config() -> None:
    cfg = load_config(no_config=True)
    assert isinstance(cfg, Config)
    assert cfg.ignore == ()
    assert issubclass(ConfigError, ValueError)
    assert IgnoreSpec(rule="overfull_hbox").rule == "overfull_hbox"


# ---------------------------------------------------------------- A3-① 页脚语言


def test_format_footer_language_override_does_not_leak() -> None:
    set_summary_language("zh")
    en = format_footer(has_errors=True, language="en")
    assert en.startswith("Next step: ")
    assert "Fix the ERROR above first" in en
    # 上下文未被污染：默认仍走 zh。
    assert format_footer(has_errors=True).startswith("下一步：")


def test_format_footer_language_zh_over_en_context() -> None:
    set_summary_language("en")
    zh = format_footer(has_errors=False, language="zh")
    assert zh.startswith("下一步：")
    assert format_footer().startswith("Next step: ")


def test_format_footer_restores_injected_translate_fn() -> None:
    set_summary_language("en", translate_fn=lambda s: "X" + s)
    try:
        # 显式 language 时临时清空注入的翻译函数，用内置对照表。
        assert format_footer(language="en").startswith("Next step: ")
        # 返回后注入的翻译函数必须恢复。
        assert format_footer().startswith("X")
    finally:
        set_summary_language("zh")


# ---------------------------------------------------------------- B1 编辑器跳转


@pytest.mark.parametrize(
    ("tokens", "expected_tail"),
    [
        (["code"], ["--goto", "a.tex:12"]),
        (["C:/Apps/vscode/code.CMD", "--wait"], ["--goto", "a.tex:12"]),
        (["cursor.exe"], ["--goto", "a.tex:12"]),
        (["subl"], ["a.tex:12"]),
        (["sublime_text.exe"], ["a.tex:12"]),
        (["nvim"], ["+12", "a.tex"]),
        (["gvim.exe"], ["+12", "a.tex"]),
        (["vim"], ["+12", "a.tex"]),
        (["emacsclient"], ["+12", "a.tex"]),
        (["notepad++.exe"], ["-n12", "a.tex"]),
        (["notepad"], ["a.tex"]),
    ],
)
def test_editor_line_jump_templates(tokens: list[str], expected_tail: list[str]) -> None:
    assert _apply_editor_template(tokens, "a.tex", 12)[-len(expected_tail) :] == expected_tail


def test_editor_custom_template_still_wins() -> None:
    args = _apply_editor_template(["myedit", "%f", "%l"], "a.tex", 12)
    assert args == ["myedit", "a.tex", "12"]


def test_open_entries_skips_missing_file_and_reports(capsys: pytest.CaptureFixture[str]) -> None:
    entries_info = [
        (LogEntry(LogLevel.ERROR, "", 0, "no file info"), "compile", "pdflatex", ""),
        (LogEntry(LogLevel.ERROR, "a.tex", 5, "real error"), "compile", "pdflatex", ""),
    ]
    args = SimpleNamespace(editor="custom:myedit %f %l", dry_run=True, open_all=False, lang="zh")
    _open_entries(entries_info, args)
    err = capsys.readouterr().err
    assert "unknown.tex" not in err
    assert "1 条 ERROR 缺少文件信息" in err
    assert "[dry-run open] $ myedit a.tex 5" in err


# ---------------------------------------------------------------- B2 cwd 回退


def test_cwd_fallback_notified_for_log_only_dir(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = main(["check", "--lang", "zh"])
    err = capsys.readouterr().err
    assert code == 0
    assert "回退扫描当前目录" in err


def test_cwd_fallback_notified_for_invalid_path(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(tmp_path / "missing.log"), "--lang", "zh"])
    err = capsys.readouterr().err
    assert code == 0
    assert "不是文件也不是目录" in err
    assert "回退扫描当前目录" in err


def test_cwd_fallback_message_english(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    main(["check", "--lang", "en"])
    err = capsys.readouterr().err
    assert "falling back to the current directory" in err


# ---------------------------------------------------------------- B3 多 job 提示


def test_other_job_logs_helper(tmp_path) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG, encoding="utf-8")
    (tmp_path / "appendix.log").write_text(_CLEAN_LOG, encoding="utf-8")
    (tmp_path / "empty.log").write_bytes(b"")
    assert _other_job_logs(tmp_path, "main") == ["appendix"]
    assert _other_job_logs(tmp_path, "appendix") == ["main"]


def test_directory_mode_notifies_other_jobs(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG * 3, encoding="utf-8")
    (tmp_path / "appendix.log").write_text(_CLEAN_LOG, encoding="utf-8")
    code = main(["check", str(tmp_path), "--lang", "zh"])
    err = capsys.readouterr().err
    assert code == 0
    assert "appendix" in err
    assert "--jobname" in err


def test_directory_mode_no_notice_for_single_job(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "main.log").write_text(_CLEAN_LOG, encoding="utf-8")
    main(["check", str(tmp_path), "--lang", "zh"])
    err = capsys.readouterr().err
    assert "未解析的日志" not in err


# ---------------------------------------------------------------- B5 top-boxes 提示


def test_top_boxes_hint_with_default_severity(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "main.log"
    log.write_text(_CLEAN_LOG, encoding="utf-8")
    main(["check", str(log), "--top-boxes", "3", "--lang", "zh"])
    err = capsys.readouterr().err
    assert "--severity info 或 all" in err


def test_top_boxes_no_hint_with_severity_all(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "main.log"
    log.write_text(_CLEAN_LOG, encoding="utf-8")
    main(["check", str(log), "--top-boxes", "3", "--severity", "all", "--lang", "zh"])
    err = capsys.readouterr().err
    assert "--top-boxes 需要" not in err


def test_top_boxes_no_hint_when_not_requested(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "main.log"
    log.write_text(_CLEAN_LOG, encoding="utf-8")
    main(["check", str(log), "--lang", "zh"])
    err = capsys.readouterr().err
    assert "--top-boxes" not in err


# ---------------------------------------------------------------- B6 diff help


def test_diff_fail_on_regression_help_matches_behavior() -> None:
    parser = build_parser()
    diff_parser = _subparser_for(parser, "diff")
    assert diff_parser is not None
    help_text = diff_parser.format_help()
    assert "构建结局退化" in help_text
    assert "新增失败步骤" in help_text
