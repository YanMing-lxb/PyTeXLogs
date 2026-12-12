"""R2-C：``ParseError`` 类型化异常的层级、公共导出与基线形状拒绝口径。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pytexlogs import ParseError, __all__
from pytexlogs.core.models import ParseError as ModelParseError
from pytexlogs.core.report import dict_to_report, load_baseline_report


def test_parse_error_is_value_error_subclass() -> None:
    """``ParseError`` 继承 ``ValueError``：既有 ``except ValueError`` 调用方无需改动。"""
    assert issubclass(ParseError, ValueError)

    try:
        raise ParseError("bad baseline")
    except ValueError as exc:
        assert isinstance(exc, ParseError)
    else:
        pytest.fail("ParseError 未被 ValueError 捕获")


def test_parse_error_aliases_model_class() -> None:
    """公共导出名与 core.models 中的类是同一对象。"""
    assert ParseError is ModelParseError


def test_parse_error_registered_public_api() -> None:
    """新异常类型必须同时进 ``__all__``，否则惰性导出抛 AttributeError。"""
    assert "ParseError" in __all__
    import pytexlogs

    assert pytexlogs.ParseError is ParseError


def _write(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_empty_report_rejected_as_parse_error(tmp_path: Path) -> None:
    """既无 ``tool_results`` 也无 ``results`` 的基线拒绝为 ``ParseError``。"""
    with pytest.raises(ParseError):
        load_baseline_report(_write(tmp_path, {}))


def test_results_not_list_rejected(tmp_path: Path) -> None:
    with pytest.raises(ParseError):
        load_baseline_report(_write(tmp_path, {"results": "not-a-list"}))


def test_results_non_object_item_rejected(tmp_path: Path) -> None:
    with pytest.raises(ParseError):
        load_baseline_report(_write(tmp_path, {"results": [1]}))


def test_dict_to_report_non_dict_still_type_error() -> None:
    """编程错误（错误类型）仍是 ``TypeError``，不与输入问题混淆。"""
    with pytest.raises(TypeError):
        dict_to_report(["not", "object"])  # type: ignore[arg-type]
