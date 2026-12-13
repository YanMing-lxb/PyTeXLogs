"""LogParserRegistry 扩展协议与 LogParserManager 调度边界回归。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from pytexlogs.core import registry as registry_mod
from pytexlogs.core.manager import LogParserManager
from pytexlogs.core.models import BaseLogParser, ParsedLog
from pytexlogs.core.registry import LogParserRegistry, LogParserSpec, load_entry_points
from pytexlogs.parsers.biber import BiberParser
from pytexlogs.parsers.bibtex import BibtexParser


class _DummyParser(BaseLogParser):
    category = "custom"
    importance = "low"

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        return ParsedLog(
            entries=[],
            raw_text=log_text,
            tool_name="dummy",
            category="custom",
            importance="low",
        )


class _BoomParser(_DummyParser):
    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        raise RuntimeError("boom")


class _NoneParser(_DummyParser):
    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        return None  # type: ignore[return-value]


class _NoneFileParser(_DummyParser):
    def parse_file(self, log_path: str | Path, root_file: str | None = None) -> ParsedLog:
        return None  # type: ignore[return-value]


class _OsErrorFileParser(_DummyParser):
    def parse_file(self, log_path: str | Path, root_file: str | None = None) -> ParsedLog:
        raise PermissionError(f"cannot read {log_path}")


class _GoodEntryPoint:
    name = "dummy"

    def load(self) -> type[BaseLogParser]:
        return _DummyParser


class _BadEntryPoint:
    name = "broken"

    def load(self) -> type[BaseLogParser]:
        raise RuntimeError("entry point load failed")


class _LegacyEntryPoints:
    def select(self, group: str) -> list[object]:
        return [_GoodEntryPoint()]


def _legacy_entry_points(**kwargs: object) -> _LegacyEntryPoints:
    if "group" in kwargs:
        raise TypeError("entry_points() does not accept group")
    return _LegacyEntryPoints()


def test_duplicate_step_registration_warns(caplog: pytest.LogCaptureFixture) -> None:
    """重复 step 必须告警并以后注册者覆盖，不能静默做两份映射。"""
    registry = LogParserRegistry()
    registry.register_spec(LogParserSpec(["dup"], [], "custom", "low", parser_cls=_DummyParser))

    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.registry"):
        registry.register_spec(LogParserSpec(["dup"], [], "custom", "low", parser_cls=_BoomParser))

    assert "已注册" in caplog.text
    assert registry.lookup("dup").resolve_parser_cls() is _BoomParser  # type: ignore[union-attr]


def test_unresolved_spec_raises_type_error() -> None:
    """既无 parser_cls 也无 loader 的 spec 必须在解析时明确报错。"""
    spec = LogParserSpec(["broken"], [], "custom", "low")

    with pytest.raises(TypeError, match="未提供 parser_cls 或 parser_loader"):
        spec.resolve_parser_cls()


def test_parser_cls_setter_and_find_spec_by_parser_cls() -> None:
    """兼容 setter 后应能按类反查；lazy loader 首次反查后才导入。"""
    registry = LogParserRegistry()
    eager = LogParserSpec(["eager"], [], "custom", "low", parser_cls=_DummyParser)
    registry.register_spec(eager)

    assert registry.find_spec_by_parser_cls(_DummyParser) is eager
    assert registry.find_spec_by_parser_cls(BaseLogParser) is None

    lazy = LogParserSpec(["lazy"], [], "custom", "low", parser_loader=lambda: _DummyParser)
    lazy_registry = LogParserRegistry()
    lazy_registry.register_spec(lazy)

    assert lazy_registry.find_spec_by_parser_cls(_DummyParser) is lazy
    assert lazy._parser_cls is _DummyParser


def test_discover_first_prefers_jobname_then_sorted_fallback(tmp_path: Path) -> None:
    """同名产物优先；非主 jobname 产物按文件名排序取首个。"""
    preferred = tmp_path / "main.asy"
    preferred.write_text("", encoding="utf-8")
    assert registry_mod._discover_first("main", tmp_path, suffix=".asy") == preferred

    (tmp_path / "b.asy").write_text("", encoding="utf-8")
    (tmp_path / "a.asy").write_text("", encoding="utf-8")
    (tmp_path / "c.asy").write_text("", encoding="utf-8")
    preferred.unlink()
    assert registry_mod._discover_first("main", tmp_path, suffix=".asy") == tmp_path / "a.asy"


def test_discover_first_empty_and_oserror(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """空目录返回 None；glob 失败也要降级为 None。"""
    assert registry_mod._discover_first("main", tmp_path, suffix=".asy") is None

    def _raise_glob(self: Path, pattern: str) -> list[Path]:
        raise OSError("glob failed")

    monkeypatch.setattr(Path, "glob", _raise_glob)
    assert registry_mod._discover_first("main", tmp_path, suffix=".asy") is None


def test_discover_biber_prefers_blg_then_bcf_then_none(tmp_path: Path) -> None:
    """.blg 优先；缺日志时退回 .bcf；都没有返回 None。"""
    assert registry_mod._discover_biber("main", tmp_path) is None

    bcf = tmp_path / "main.bcf"
    bcf.write_text("<bcf/>", encoding="utf-8")
    assert registry_mod._discover_biber("main", tmp_path) == bcf

    blg = tmp_path / "main.blg"
    blg.write_text("INFO - This is Biber\n", encoding="utf-8")
    assert registry_mod._discover_biber("main", tmp_path) == blg


def test_load_entry_points_records_bad_entry_point_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """单个 entry point 加载失败只跳过它，其余继续注册。"""
    monkeypatch.setattr(
        registry_mod.importlib.metadata,
        "entry_points",
        lambda **kwargs: [_BadEntryPoint(), _GoodEntryPoint()],
    )
    registry = LogParserRegistry()

    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.registry"):
        registry.load_entry_points(registry=registry)

    assert "加载失败" in caplog.text
    assert registry.lookup("dummy") is not None
    assert registry.lookup("broken") is None


def test_load_entry_points_supports_legacy_select_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旧 importlib.metadata 返回值只有 .select() 时仍要完成入口点发现。"""
    monkeypatch.setattr(registry_mod.importlib.metadata, "entry_points", _legacy_entry_points)
    registry = LogParserRegistry()

    registry.load_entry_points(registry=registry)

    assert registry.lookup("dummy") is not None


def test_module_level_load_entry_points_returns_same_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模块级薄转发必须把调用方 registry 原样返回。"""
    monkeypatch.setattr(registry_mod.importlib.metadata, "entry_points", lambda **kwargs: [])
    registry = LogParserRegistry()

    assert load_entry_points(registry) is registry


def test_manager_register_lookup_and_discover_log_path(tmp_path: Path) -> None:
    """register/lookup 走同一 registry；注册后缀后按后缀发现。"""
    registry = LogParserRegistry()
    manager = LogParserManager(registry)

    assert manager.discover_log_path(_DummyParser, "main", tmp_path) is None

    manager.register("dummy", _DummyParser)
    assert manager.lookup("dummy").resolve_parser_cls() is _DummyParser  # type: ignore[union-attr]

    suffix_registry = LogParserRegistry()
    suffix_registry.register("dummy", _DummyParser, log_suffixes=[".log"])
    suffix_manager = LogParserManager(suffix_registry)
    (tmp_path / "main.log").write_text("text", encoding="utf-8")

    assert suffix_manager.discover_log_path(_DummyParser, "main", tmp_path) == tmp_path / "main.log"


def test_manager_discover_log_path_uses_custom_hook(tmp_path: Path) -> None:
    """discover_hook 有结果时优先于默认后缀发现。"""
    registry = LogParserRegistry()
    custom = tmp_path / "custom.trace"
    custom.write_text("text", encoding="utf-8")
    registry.register_spec(
        LogParserSpec(
            ["dummy"],
            [".log"],
            "custom",
            "low",
            parser_cls=_DummyParser,
            discover_hook=lambda jobname, auxdir: auxdir / "custom.trace",
        )
    )
    manager = LogParserManager(registry)

    assert manager.discover_log_path(_DummyParser, "main", tmp_path) == custom


def test_manager_captured_duplicate_and_skip_reasons() -> None:
    """同一 parser 类的两个 captured step 只解析一次。"""
    registry = LogParserRegistry()
    registry.register_spec(LogParserSpec(["a", "b"], [], "custom", "low", parser_cls=_DummyParser))
    manager = LogParserManager(registry)

    outcomes = list(
        manager.iter_steps("main", ".", ["a", "a"], {"a": "text-a"}),
    )

    assert outcomes[0].parsed is not None
    assert outcomes[1].skipped_reason == "duplicate"


def test_manager_captured_error_and_no_result() -> None:
    """captured 解析异常/返回 None 都要保留明确 skipped_reason。"""
    registry = LogParserRegistry()
    registry.register_spec(LogParserSpec(["boom"], [], "custom", "low", parser_cls=_BoomParser))
    registry.register_spec(LogParserSpec(["none"], [], "custom", "low", parser_cls=_NoneParser))
    manager = LogParserManager(registry)

    outcomes = list(manager.iter_steps("main", ".", ["boom", "none"], {"boom": "x", "none": "y"}))

    assert outcomes[0].skipped_reason == "error"
    assert isinstance(outcomes[0].error, RuntimeError)
    assert outcomes[1].skipped_reason == "no_result"


def test_manager_consumed_path_is_not_parsed_twice(tmp_path: Path) -> None:
    """两个 step 发现同一 .blg 时，后一个必须标记 consumed。"""
    registry = LogParserRegistry()
    registry.register_spec(LogParserSpec(["bibtex"], [".blg"], "bibliography", "high", parser_cls=BibtexParser))
    registry.register_spec(
        LogParserSpec(
            ["biber"],
            [".blg"],
            "bibliography",
            "high",
            parser_cls=BiberParser,
            discover_hook=lambda jobname, auxdir: auxdir / f"{jobname}.blg",
        )
    )
    (tmp_path / "main.blg").write_text("This is BibTeX, Version 0.99d\n", encoding="utf-8")
    manager = LogParserManager(registry)

    outcomes = list(manager.iter_steps("main", tmp_path, ["bibtex", "biber"]))

    assert outcomes[0].parsed is not None
    assert outcomes[1].skipped_reason == "consumed"


def test_manager_read_error_is_reported_without_crashing(tmp_path: Path) -> None:
    """parse_file 抛 OSError 时应产出 read_error 而不是中断。"""
    registry = LogParserRegistry()
    registry.register_spec(
        LogParserSpec(
            ["dummy"],
            [".log"],
            "custom",
            "low",
            parser_cls=_OsErrorFileParser,
            discover_hook=lambda jobname, auxdir: auxdir / f"{jobname}.log",
        )
    )
    (tmp_path / "main.log").write_text("text", encoding="utf-8")
    manager = LogParserManager(registry)

    outcome = next(manager.iter_steps("main", tmp_path, ["dummy"]))

    assert outcome.skipped_reason == "read_error"
    assert isinstance(outcome.error, OSError)


def test_manager_parse_file_returning_none_is_no_result(tmp_path: Path) -> None:
    """parse_file 返回 None 时按 no_result 跳过，不能写进报告。"""
    registry = LogParserRegistry()
    registry.register_spec(
        LogParserSpec(["none"], [".log"], "custom", "low", parser_cls=_NoneFileParser),
    )
    (tmp_path / "main.log").write_text("text", encoding="utf-8")
    manager = LogParserManager(registry)

    outcome = next(manager.iter_steps("main", tmp_path, ["none"]))

    assert outcome.skipped_reason == "no_result"


def test_manager_unregistered_step_warns(caplog: pytest.LogCaptureFixture) -> None:
    """未注册 step 必须告警并产出 unregistered 原因。"""
    manager = LogParserManager(LogParserRegistry())

    with caplog.at_level(logging.WARNING, logger="pytexlogs.core.manager"):
        outcome = next(manager.iter_steps("main", ".", ["missing-step"]))

    assert outcome.skipped_reason == "unregistered"
    assert "未找到 step=missing-step" in caplog.text
