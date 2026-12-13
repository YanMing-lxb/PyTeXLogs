"""配置归一出口与发现收口：pipeline 选项映射、不消费字段清单、发现顺序回归。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs import Config, ConfigError, IgnoreSpec, config_fingerprint, find_config_file, load_config


def test_pipeline_kwargs_maps_consumed_fields() -> None:
    cfg = Config(
        lang="en",
        width=80,
        max_entries=0,
        ignore=(IgnoreSpec(rule="overfull_hbox"),),
        severity="warning",
        fail_on="error",
        max_warnings=5,
    )
    assert cfg.pipeline_kwargs() == {
        "ignore_specs": (IgnoreSpec(rule="overfull_hbox"),),
        "language": "en",
        "summary_width": 80,
        "summary_max_entries": 0,
    }


def test_pipeline_kwargs_empty_for_default_config() -> None:
    assert Config().pipeline_kwargs() == {}


def test_ignore_specs_is_alias_of_ignore() -> None:
    specs = (IgnoreSpec(file="main.tex"),)
    cfg = Config(ignore=specs)
    assert cfg.ignore_specs == specs


def test_unsupported_fields_list_non_pipeline_values() -> None:
    cfg = Config(severity="warning", fail_on="error", max_warnings=5, max_non_error=2)
    assert cfg.unsupported_fields() == ("fail_on", "max_non_error", "max_warnings", "severity")

    consumed = Config(lang="zh", width=74, max_entries=20, ignore=(IgnoreSpec(rule="x"),))
    assert consumed.unsupported_fields() == ()


def test_find_config_file_prefers_dedicated(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.pytexlogs]\nlang = "en"\n', encoding="utf-8")
    dedicated = tmp_path / "pytexlogs.toml"
    dedicated.write_text('lang = "zh"\n', encoding="utf-8")
    assert find_config_file(tmp_path) == dedicated


def test_find_config_file_falls_back_to_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.pytexlogs]\nlang = "en"\n', encoding="utf-8")
    assert find_config_file(tmp_path) == tmp_path / "pyproject.toml"


def test_find_config_file_walks_parent_chain(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    nested = root / "src" / "chapter"
    nested.mkdir(parents=True)
    (root / "pytexlogs.toml").write_text("width = 80\n", encoding="utf-8")
    assert find_config_file(nested) == root / "pytexlogs.toml"


def test_find_config_file_stops_at_git(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    inside = tmp_path / "inside"
    inside.mkdir()
    outside.mkdir()
    (outside / "pytexlogs.toml").write_text("width = 80\n", encoding="utf-8")
    (inside / ".git").mkdir()
    assert find_config_file(inside) is None


def test_find_config_file_ignores_pysection_false_positives(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.pytexlogs-other]\nx = 1\n",
        encoding="utf-8",
    )
    assert find_config_file(tmp_path) is None


def test_load_config_and_find_use_same_order(tmp_path: Path) -> None:
    nested = tmp_path / "src"
    nested.mkdir()
    (tmp_path / "pytexlogs.toml").write_text('lang = "en"\n', encoding="utf-8")
    found = find_config_file(nested)
    assert found is not None
    cfg = load_config(cwd=nested)
    assert cfg.path == found
    assert cfg.lang == "en"


def test_config_fingerprint_existing_file(tmp_path: Path) -> None:
    f = tmp_path / "pytexlogs.toml"
    f.write_text('lang = "en"\n', encoding="utf-8")
    path, mtime_ns, size = config_fingerprint(f)
    assert path == str(f)
    assert size == f.stat().st_size
    assert mtime_ns == f.stat().st_mtime_ns


def test_config_fingerprint_missing_and_none() -> None:
    assert config_fingerprint(None) == ("", 0, 0)
    assert config_fingerprint(Path("/no/such/file.toml")) == ("", 0, 0)


def test_config_fingerprint_size_changes(tmp_path: Path) -> None:
    f = tmp_path / "pytexlogs.toml"
    f.write_text("a", encoding="utf-8")
    _, _, size_before = config_fingerprint(f)
    f.write_text("bb", encoding="utf-8")
    _, _, size_after = config_fingerprint(f)
    assert size_after > size_before


def test_broken_pyproject_with_section_is_not_silently_ignored(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytexlogs]\nlang = "en\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="TOML"):
        load_config(cwd=tmp_path)
    with pytest.raises(ConfigError, match="TOML"):
        find_config_file(tmp_path)


def test_broken_pyproject_without_section_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.other\nx = 1\n", encoding="utf-8")

    assert find_config_file(tmp_path) is None
    assert load_config(cwd=tmp_path).path is None
