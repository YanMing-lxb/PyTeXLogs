"""惰性注册契约：导入注册中心不应提前加载重型 parser。"""

from __future__ import annotations

import subprocess
import sys

from pytexlogs.core.registry import LogParserRegistry, _parser_label


def test_registry_import_does_not_load_biber() -> None:
    code = "import sys; import pytexlogs.core.registry; print('pytexlogs.parsers.biber' in sys.modules)"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "False"


def test_default_registry_can_resolve_parser_lazily() -> None:
    registry = LogParserRegistry.get_default_registry()
    spec = registry.lookup("pdflatex")
    assert spec is not None
    parser_cls = spec.resolve_parser_cls()
    assert parser_cls.__name__ == "LatexLogParser"
    assert spec.resolve_parser_cls() is parser_cls


def test_lazy_spec_label_uses_parser_class_name() -> None:
    """未解析的惰性 spec 告警标签必须显示 parser 类名，而不是内部 loader 名。"""
    registry = LogParserRegistry.get_default_registry()
    spec = registry.lookup("biber")
    assert spec is not None
    assert _parser_label(spec) == "BiberParser"
