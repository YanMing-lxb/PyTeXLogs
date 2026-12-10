"""输入兼容：UTF-16 BOM、ANSI 清理与 stdin 管道。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from pytexlogs.easy import parse_log_file
from pytexlogs.utils.encoding import decode_log_bytes, strip_ansi

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"


def _env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_COLOR"] = "1"
    return env


def _run(args: list[str], data: bytes | None = None, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytexlogs.cli", *args],
        input=data,
        capture_output=True,
        env=_env(),
        cwd=cwd,
    )


def test_utf16_bom_decodes() -> None:
    """UTF-16LE / BE 带 BOM 都应还原成同一段中文文本。"""
    expected = "错误：未找到字体\n下一行"
    samples = (
        expected.encode("utf-16"),
        b"\xfe\xff" + expected.encode("utf-16-be"),
    )
    for data in samples:
        assert decode_log_bytes(data) == expected


def test_ansi_is_stripped() -> None:
    """ANSI 颜色码必须从解析文本中移除，正文保持不变。"""
    colored = "\x1b[31m! LaTeX Error: File `x.sty' not found.\x1b[0m"
    assert strip_ansi(colored) == "! LaTeX Error: File `x.sty' not found."


def test_ansi_log_parses_like_plain(tmp_path: Path) -> None:
    """带颜色的日志与纯文本日志产生相同条目。"""
    plain = tmp_path / "plain.log"
    colored = tmp_path / "colored.log"
    body = "! LaTeX Error: File `x.sty' not found.\n"
    plain.write_text(body, encoding="utf-8")
    colored.write_text("\x1b[31m" + body + "\x1b[0m", encoding="utf-8")
    plain_entries = [(e.level, e.text) for e in parse_log_file(plain).entries]
    colored_entries = [(e.level, e.text) for e in parse_log_file(colored).entries]
    assert colored_entries == plain_entries


def test_cli_stdin_matches_file() -> None:
    """`check -` 的摘要应与 `check file.log` 完全一致。"""
    data = FIXTURE.read_bytes()
    stdin_result = _run(["check", "-"], data=data)
    file_result = _run(["check", str(FIXTURE)])
    assert stdin_result.returncode == file_result.returncode == 0
    assert stdin_result.stdout == file_result.stdout


def test_cli_stdin_accepts_utf16() -> None:
    """stdin 传入 UTF-16（PowerShell 重定向常见）也能正常解析。"""
    text = FIXTURE.read_text(encoding="utf-8")
    result = _run(["check", "-"], data=text.encode("utf-16"))
    assert result.returncode == 0
    assert "PyTeXLogs" in result.stdout.decode("utf-8", "replace")


def test_repeated_stdin_is_rejected() -> None:
    """`-` 只能出现一次，避免第二次读到空输入。"""
    result = _run(["check", "-", "-"], data=b"! LaTeX Error: File `x.sty' not found.\n")
    assert result.returncode == 2
    assert "只能出现一次" in result.stderr.decode("utf-8", "replace")


def test_empty_stdin_warns_without_crash() -> None:
    """空 stdin 给出提示并正常退出，而不是抛异常。"""
    result = _run(["check", "-"], data=b"")
    assert result.returncode == 0
    assert "stdin 为空" in result.stderr.decode("utf-8", "replace")


def test_empty_stdin_does_not_fall_back_to_cwd(tmp_path: Path) -> None:
    """`check -` 的空 stdin 不能被当成“无参数”去扫描当前目录。"""
    (tmp_path / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (tmp_path / "main.log").write_text(
        "This is pdfTeX\n! Undefined control sequence.\nl.3 \\bad\n",
        encoding="utf-8",
    )

    result = _run(["check", "-"], data=b"", cwd=tmp_path)

    assert result.returncode == 0
    assert "Undefined control sequence" not in result.stdout.decode("utf-8", "replace")
    assert "stdin 为空" in result.stderr.decode("utf-8", "replace")
