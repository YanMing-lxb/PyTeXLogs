"""轻量诊断：include_references=False 不读取 aux/bcf，也不写引用缓存。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from pytexlogs import run_pipeline


def test_include_references_false_skips_tracking(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (1.0pt too wide)\n", encoding="utf-8")
    with patch("pytexlogs.core.engine._track_references", side_effect=AssertionError("should not run")):
        report = run_pipeline(
            auxdir=tmp_path,
            print_terminal=False,
            include_references=False,
        )
    assert report.pipeline.references_tracked is False
    assert report.pipeline.refs_ms == 0
    assert report.references.current_keys == []
    assert not (tmp_path / ".pytexmk_refcache.json").exists()


def test_include_references_default_keeps_old_behavior(tmp_path: Path) -> None:
    (tmp_path / "main.log").write_text("Overfull \\hbox (1.0pt too wide)\n", encoding="utf-8")
    report = run_pipeline(auxdir=tmp_path, print_terminal=False)
    assert report.pipeline.references_tracked is True
