"""``cache`` 与 ``doctor`` 子命令的契约测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pytexlogs.cli import doctor
from pytexlogs.cli.main import main
from pytexlogs.core import parse_cache


def _write_cache(count: int = 2, size: int = 100) -> list[Path]:
    directory = parse_cache.cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    files = []
    for index in range(count):
        target = directory / f"{index}.json"
        target.write_bytes(b"x" * size)
        files.append(target)
    return files


def test_cache_info_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("PYTEXLOGS_CACHE_MIN_KB", raising=False)
    _write_cache(3, 120)
    assert main(["cache", "info", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["files"] == 3
    assert payload["bytes"] == 360
    assert payload["min_kb"] == 128
    assert payload["schema"] == parse_cache.CACHE_SCHEMA
    assert payload["oldest"] and payload["newest"]


def test_cache_clear_requires_yes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    files = _write_cache(2, 50)
    assert main(["cache", "clear", "--json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["deleted"] == 0
    assert preview["would_delete"] == 2
    assert all(path.exists() for path in files)

    assert main(["cache", "clear", "--yes", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["deleted"] == 2
    assert not any(path.exists() for path in files)


def test_cache_prune_evicts_oldest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(parse_cache, "_MAX_FILES", 128)
    monkeypatch.setattr(parse_cache, "_DEFAULT_MAX_BYTES", 1000)
    monkeypatch.delenv("PYTEXLOGS_CACHE_MAX_MB", raising=False)
    files = _write_cache(3, 600)
    for index, path in enumerate(files):
        stamp = 1_700_000_000 + index
        os.utime(path, (stamp, stamp))

    assert main(["cache", "prune", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["evicted"] == 2
    assert [path.name for path in sorted(parse_cache.cache_dir().glob("*.json"))] == ["2.json"]


def test_doctor_json_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "pdflatex" else None)

    assert main(["doctor", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["cache_writable"] is True
    assert payload["tools"]["pdflatex"]["path"] == "/usr/bin/pdflatex"
    assert payload["tools"]["biber"]["path"] is None
    assert payload["parsers"]
    assert set(payload) >= {"python", "pytexlogs", "platform", "cache", "rich", "tools", "ok"}


def test_doctor_strict_fails_without_engine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PYTEXLOGS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)

    assert main(["doctor", "--strict", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
