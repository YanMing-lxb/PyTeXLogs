"""项目配置发现与 ignore 规则的行为测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pytexlogs.cli.args import build_parser
from pytexlogs.cli.main import _apply_project_config, main
from pytexlogs.config import ConfigError, IgnoreSpec, load_config
from pytexlogs.core.ignore import apply_ignore
from pytexlogs.core.models import ReportEntry, ToolResultReport

FIXTURE = Path(__file__).parent / "fixtures" / "sample.log"
WARN_FIXTURE = Path(__file__).parent / "fixtures" / "real_miktex" / "lualatex_xecjk_missing_glyph.log"


def _write_config(directory: Path, text: str, name: str = "pytexlogs.toml") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


def test_discover_from_parent_and_relative_baseline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config = _write_config(
        tmp_path,
        'lang = "en"\nwidth = 90\nseverity = "all"\nfail_on = "warning"\nbaseline = "reports/base.json"\n',
    )
    child = tmp_path / "paper" / "build"
    child.mkdir(parents=True)
    monkeypatch.chdir(child)

    loaded = load_config()
    assert loaded.path == config.resolve()
    assert loaded.lang == "en"
    assert loaded.width == 90
    assert loaded.severity == "all"
    assert loaded.fail_on == "warning"
    assert loaded.baseline == (tmp_path / "reports" / "base.json").resolve()


def test_pyproject_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _write_config(
        tmp_path,
        '[project]\nname = "demo"\n\n[tool.pytexlogs]\nlang = "en"\nwidth = 100\n\n'
        '[[tool.pytexlogs.ignore]]\ntext = "Underfull"\n',
        name="pyproject.toml",
    )
    monkeypatch.chdir(tmp_path)
    loaded = load_config()
    assert loaded.lang == "en"
    assert loaded.width == 100
    assert len(loaded.ignore) == 1


def test_no_config_and_explicit_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _write_config(tmp_path, 'lang = "en"\n')
    monkeypatch.chdir(tmp_path)
    assert load_config(no_config=True).path is None
    explicit = _write_config(tmp_path / "elsewhere", 'lang = "zh"\n')
    assert load_config(explicit).lang == "zh"


def test_invalid_values_raise(tmp_path: Path) -> None:
    path = _write_config(tmp_path, 'width = "wide"\n')
    with pytest.raises(ConfigError, match="width"):
        load_config(path)


@pytest.mark.parametrize(
    "content",
    [
        'severity = ["error"]\n',
        'fail_on = ["warning"]\n',
    ],
)
def test_array_values_raise_config_error(tmp_path: Path, content: str) -> None:
    """TOML 数组不能进入字符串集合判断，否则会抛未捕获的 TypeError。"""
    path = _write_config(tmp_path, content)
    with pytest.raises(ConfigError):
        load_config(path)


def test_invalid_utf8_raises_config_error(tmp_path: Path) -> None:
    """配置不是 UTF-8 时应按配置错误处理，而不是让 UnicodeDecodeError 穿透。"""
    path = tmp_path / "pytexlogs.toml"
    path.write_bytes(b'lang = "\xff"\n')
    with pytest.raises(ConfigError, match="无法读取配置"):
        load_config(path)


def test_pyproject_comment_does_not_trigger_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """注释里的 [tool.pytexlogs] 不能被误判成真实配置表。"""
    (tmp_path / "pyproject.toml").write_text(
        '# [tool.pytexlogs] is documented here\n[project]\nname = "demo"\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    loaded = load_config()

    assert loaded.path is None


def test_unknown_key_warns(tmp_path: Path) -> None:
    path = _write_config(tmp_path, 'lang = "zh"\nfuture_key = 1\n')
    loaded = load_config(path)
    assert loaded.warnings and "future_key" in loaded.warnings[0]


def test_cli_explicit_overrides_config() -> None:
    parser = build_parser()
    args = parser.parse_args(["--width", "90", "check", "main.log"])
    from pytexlogs.config import Config

    _apply_project_config(args, Config(width=120, lang="en"), ["--width", "90", "check", "main.log"])
    assert args.width == 90
    assert args.lang == "en"


def test_apply_ignore_and_counts() -> None:
    report = ToolResultReport(
        tool_name="pdflatex",
        entries=[
            ReportEntry(level="error", file="src/main.tex", text="Undefined control sequence"),
            ReportEntry(level="error", file="src/other.tex", text="Emergency stop"),
            ReportEntry(level="warning", file="src/main.tex", text="Overfull \\hbox"),
        ],
        stats={},
    )
    rules = [IgnoreSpec(file="main.tex", text="Undefined"), IgnoreSpec(text="Overfull")]
    filtered, counts = apply_ignore([report], rules, language="en")
    assert counts == [1, 1]
    assert [entry.text for entry in filtered[0].entries] == ["Emergency stop"]
    assert filtered[0].stats.get("errors_count") == 1


def test_cli_fail_on_from_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, 'fail_on = "warning"\n')
    assert main(["check", str(WARN_FIXTURE), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["results"]


def test_cli_explicit_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    config = _write_config(
        tmp_path / "configs", '[[ignore]]\ntext = "Undefined control sequence"\n', name="custom.toml"
    )
    assert main(["--config", str(config), "check", str(FIXTURE), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["results"]


def test_apply_ignore_rule_id_with_precondition() -> None:
    report = ToolResultReport(
        tool_name="pdflatex",
        entries=[
            ReportEntry(level="error", file="main.tex", text="Undefined control sequence."),
            ReportEntry(level="warning", file="main.tex", text="Other warning."),
        ],
        stats={},
    )
    filtered, counts = apply_ignore(
        [report],
        [IgnoreSpec(text="Undefined control", rule="undefined_control")],
        language="en",
    )
    assert counts == [1]
    assert [entry.text for entry in filtered[0].entries] == ["Other warning."]


def test_apply_ignore_rule_id() -> None:
    report = ToolResultReport(
        tool_name="pdflatex",
        entries=[ReportEntry(level="error", file="main.tex", text="Undefined control sequence.")],
        stats={},
    )
    filtered, counts = apply_ignore([report], [IgnoreSpec(rule="undefined_control")], language="en")
    assert counts == [1]
    assert filtered[0].entries == []


def test_invalid_config_returns_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, 'width = "wide"\n')
    assert main(["check", str(FIXTURE)]) == 2
    assert "配置错误" in capsys.readouterr().err


def test_invalid_array_config_returns_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, 'severity = ["error"]\n')
    assert main(["check", str(FIXTURE)]) == 2
    assert "配置错误" in capsys.readouterr().err


def test_invalid_utf8_config_returns_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pytexlogs.toml").write_bytes(b'lang = "\xff"\n')
    assert main(["check", str(FIXTURE)]) == 2
    err = capsys.readouterr().err
    assert "配置错误" in err
    assert "Traceback" not in err


def test_cli_ignore_makes_check_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(
        tmp_path,
        '[[ignore]]\ntext = "Undefined control sequence|Emergency stop|Fatal error"\n',
    )
    assert main(["check", str(FIXTURE), "--format", "json", "--show-ignored"]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["results"] == []
    assert "ignore 过滤：3 条" in captured.err


def test_cli_no_config_keeps_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, '[[ignore]]\ntext = "."\n')
    assert main(["--no-config", "check", str(FIXTURE), "--format", "json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["entries"]
