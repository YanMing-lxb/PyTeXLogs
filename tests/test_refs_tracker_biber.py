"""RefChangeTracker 的 biber/.bcf、缓存与摘要契约回归。"""

from __future__ import annotations

from pathlib import Path

from pytexlogs import RefChangeTracker


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_extract_from_aux_collects_all_marker_patterns(tmp_path: Path) -> None:
    """传统 BibTeX 的三种 §citation 标记都要提取，缺失 aux 返回空列表。"""
    aux = _write(
        tmp_path / "main.aux",
        "\\citation{alpha,beta}\n\\abx@aux@cite{0}{gamma}\n\\bibcite{delta}\n",
    )
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.extract_from_aux(aux) == ["alpha", "beta", "gamma", "delta"]
    assert tracker.extract_from_aux(tmp_path / "missing.aux") == []


def test_extract_from_bcf_reads_citekeys(tmp_path: Path) -> None:
    """biber 路径直接复用 BiberParser.parse_bcf 的 XML 提取。"""
    bcf = _write(
        tmp_path / "main.bcf",
        "<bcf><citekey>alpha</citekey><citekey>beta</citekey></bcf>",
    )
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.extract_from_bcf(bcf) == ["alpha", "beta"]


def test_detect_mode_prefers_aux_markers_then_bcf(tmp_path: Path) -> None:
    """aux 标记优先于 .bcf；aux 不可读时仍能按 .bcf 降级为 biber。"""
    tracker = RefChangeTracker(tmp_path, "main")
    assert tracker.detect_mode() == "unknown"

    _write(tmp_path / "main.bcf", "<bcf/>")
    assert tracker.detect_mode() == "biber"

    _write(tmp_path / "main.aux", "\\citation{x}\n\\bibdata{refs}\n")
    assert tracker.detect_mode() == "bibtex"

    _write(tmp_path / "main.aux", "\\abx@aux@cite{0}{x}\n")
    assert tracker.detect_mode() == "biber"

    # aux 变成目录后 open() 抛 OSError，检测必须降级到同目录 .bcf。
    (tmp_path / "main.aux").unlink()
    (tmp_path / "main.aux").mkdir()
    assert tracker.detect_mode() == "biber"


def test_extract_current_supports_explicit_and_auto_mode(tmp_path: Path) -> None:
    """显式模式避免重复扫描；unknown 返回空；None 时自动检测 biber。"""
    _write(tmp_path / "main.aux", "\\citation{aux-a,aux-b}\n")
    _write(
        tmp_path / "main.bcf",
        "<bcf><citekey>bcf-a</citekey><citekey>bcf-b</citekey></bcf>",
    )
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.extract_current("bibtex") == ["aux-a", "aux-b"]
    assert tracker.extract_current("biber") == ["bcf-a", "bcf-b"]
    assert tracker.extract_current("unknown") == []

    # aux 仍有 \citation 时自动检测按 bibtex；移除 aux 后才回退 .bcf → biber。
    (tmp_path / "main.aux").unlink()
    assert tracker.extract_current() == ["bcf-a", "bcf-b"]


def test_extract_current_counts_keeps_duplicates(tmp_path: Path) -> None:
    """计数统计不能用集合去重，否则重复 cite 会被悄悄抹平。"""
    _write(
        tmp_path / "main.bcf",
        "<bcf><citekey>alpha</citekey><citekey>alpha</citekey><citekey>beta</citekey></bcf>",
    )
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.extract_current_counts() == {"alpha": 2, "beta": 1}


def test_save_and_load_cache_roundtrip(tmp_path: Path) -> None:
    """keys 去重排序、key_counts 原样保存，并能从共享状态文件读回。"""
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.save_cache(["b", "a", "a"], key_counts={"a": 2, "b": 1}) is True
    assert tracker.load_cache() == ["a", "b"]
    assert tracker.load_cache_counts() == {"a": 2, "b": 1}


def test_save_cache_skips_write_when_unchanged(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """相同 keys/counts 的重复构建不应再次 fsync 状态文件。"""
    tracker = RefChangeTracker(tmp_path, "main")
    assert tracker.save_cache(["a"], {"a": 1}) is True

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tracker._store, "update_refs", lambda **kwargs: calls.append(kwargs) or True)

    assert tracker.save_cache(["a"], {"a": 1}) is True
    assert calls == []


def test_format_report_and_summarize_diff(tmp_path: Path) -> None:
    """无变动/首次运行/双向变化三种摘要文案与 total_unique 口径。"""
    tracker = RefChangeTracker(tmp_path, "main")

    assert tracker.format_report({"added": set(), "removed": set(), "old_was_empty": False}, 3) == (
        "参考文献: 3 篇引用, 无变动"
    )
    assert tracker.format_report({"added": {"a"}, "removed": set(), "old_was_empty": True}, 1) == (
        "参考文献: 1 篇引用, 首次运行, 新增 1"
    )
    assert tracker.format_report({"added": {"a"}, "removed": {"b"}, "old_was_empty": False}, 2) == (
        "参考文献: 2 篇引用, 新增 1, 移除 1"
    )
    assert tracker.summarize_diff([], ["a", "b"]) == "参考文献: 2 篇引用, 首次运行, 新增 2"
    assert tracker.summarize_diff(["a"], ["a", "b"]) == "参考文献: 2 篇引用, 新增 1, 移除 0"


def test_format_report_uses_injected_translate_fn(tmp_path: Path) -> None:
    """上层可注入翻译函数；摘要不能绕过它直接写死中文。"""
    tracker = RefChangeTracker(tmp_path, "main", translate_fn=lambda text: f"EN:{text}")

    assert tracker.format_report({"added": set(), "removed": set(), "old_was_empty": False}, 1) == (
        "EN:参考文献: 1 篇引用, 无变动"
    )
