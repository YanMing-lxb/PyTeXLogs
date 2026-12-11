"""CLI 文本摘要着色契约：always/never/auto 与 --output 的纯文本边界。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs.cli.main import main

_SAMPLE_LOG = Path(__file__).parent / "fixtures" / "sample.log"


def _check_args(*extra: str) -> list[str]:
    return [
        "check",
        str(_SAMPLE_LOG),
        "--severity",
        "all",
        "--max-entries",
        "1",
        *extra,
    ]


def _export_args(*extra: str) -> list[str]:
    return [
        "export",
        str(_SAMPLE_LOG),
        *extra,
    ]


def test_color_always_emits_ansi(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(_check_args("--color", "always"))
    out = capsys.readouterr().out

    assert code == 1
    assert "\x1b[" in out
    assert "错误汇总" in out


def test_color_never_is_plain(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(_check_args("--color", "never"))
    out = capsys.readouterr().out

    assert code == 1
    assert "\x1b[" not in out
    assert "错误汇总" in out


def test_color_auto_non_tty_is_plain(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pytest 的捕获流不是 TTY；auto 必须回落 plain，不能给 CI 日志塞 ANSI。"""
    # 这两个环境变量会改变 auto 的分支；测试必须显式隔离宿主环境。
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    code = main(_check_args())
    out = capsys.readouterr().out

    assert code == 1
    assert "\x1b[" not in out


def test_color_auto_honors_force_color(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FORCE_COLOR 是 auto 的显式覆盖，不能因为非 TTY 就丢弃。"""
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    code = main(_check_args())
    out = capsys.readouterr().out

    assert code == 1
    assert "\x1b[" in out


def test_export_accepts_color_after_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(_export_args("--format", "text", "--color", "always"))
    out = capsys.readouterr().out

    assert code == 0
    assert "\x1b[" in out
    assert "错误汇总" in out


def test_export_preserves_global_color_before_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--color", "always", *_export_args("--format", "text")])
    out = capsys.readouterr().out

    assert code == 0
    assert "\x1b[" in out


def test_export_machine_format_ignores_color(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(_export_args("--format", "json", "--color", "always"))
    out = capsys.readouterr().out

    assert code == 0
    assert "\x1b[" not in out
    assert out.lstrip().startswith("{")


def test_output_file_ignores_color(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out_file = tmp_path / "summary.txt"
    code = main(_check_args("--color", "always", "--output", str(out_file)))
    captured = capsys.readouterr()

    assert code == 1
    assert captured.out == ""
    content = out_file.read_text(encoding="utf-8")
    assert "\x1b[" not in content
    assert "错误汇总" in content
