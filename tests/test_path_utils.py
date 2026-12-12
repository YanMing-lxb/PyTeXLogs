"""``path_utils`` 纯路径解析分支的单元回归。

覆盖绝对路径、缺失候选回退、空文件名与 ``Path.resolve`` 抛错兜底；既有端到端
锚定回归见 ``test_round10_paths.py``。
"""

from pathlib import Path

from pytexlogs.parsers.path_utils import (
    resolve_relative_path,
    resolve_relative_path_from,
)


def test_absolute_path_returned_as_is(tmp_path: Path) -> None:
    absolute = tmp_path / "refs.bib"
    out = resolve_relative_path_from(str(absolute), "main.tex", None)
    assert out == str(absolute)


def test_missing_candidate_falls_back_to_hint_dir(tmp_path: Path) -> None:
    out = resolve_relative_path_from(
        "nope.bib",
        "main.tex",
        source_hint=str(tmp_path / "main.blg"),
    )
    assert Path(out) == tmp_path / "nope.bib"


def test_empty_filename_returns_root_file() -> None:
    assert resolve_relative_path_from("", "main.tex", None) == "main.tex"
    assert resolve_relative_path("", "main.tex") == "main.tex"


def test_resolve_oserror_falls_back_to_filename(monkeypatch) -> None:
    def boom(self: Path) -> None:
        raise OSError("boom")

    monkeypatch.setattr(Path, "resolve", boom)
    assert resolve_relative_path("refs.bib", "/proj/main.tex") == "refs.bib"


def test_resolve_runtimeerror_falls_back_to_candidate(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "refs.bib").write_text("x", encoding="utf-8")

    def boom(self: Path) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(Path, "resolve", boom)
    out = resolve_relative_path_from("refs.bib", "main.tex", source_hint=str(tmp_path / "main.blg"))
    assert Path(out) == tmp_path / "refs.bib"
