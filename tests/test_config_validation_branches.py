"""``config.py`` 配置校验守卫分支的回归覆盖。

既有 ``test_project_config.py`` 覆盖了宽度/语言/数组/UTF-8 等主路径；这里锁定
``ignore`` 形态、空规则、非法正则以及各数值/枚举字段、``max_rule`` 表的
``ConfigError`` 抛出口径。均为纯测试，不改动解析与序列化契约。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pytexlogs.config import ConfigError, load_config


def _write(tmp_path: Path, content: str, name: str = "pytexlogs.toml") -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("content", "match"),
    [
        # ignore 不是表数组
        ('ignore = "Underfull"\n', "ignore 必须是表数组"),
        # ignore 元素不是表
        ("ignore = [1]\n", "必须是表"),
        # ignore 含未知字段
        ('[[ignore]]\ntext = "x"\nxyz = "y"\n', "含未知字段"),
        # ignore 条件全空
        ("[[ignore]]\n", "至少要填"),
        # ignore 字段值不是非空字符串
        ("[[ignore]]\ntext = 5\n", "必须是非空字符串"),
        # ignore 正则非法
        ('[[ignore]]\ntext = "[Unclosed"\n', "正则非法"),
        # 枚举/数值字段守卫
        ('lang = "fr"\n', "lang 只能是"),
        ("width = true\n", "width 必须是正整数"),
        ('severity = "debug"\n', "severity 只能是"),
        ('fail_on = "fatal"\n', "fail_on 只能是"),
        ("baseline = 5\n", "baseline 必须是非空"),
        ("max_entries = -1\n", "max_entries 必须是非负"),
        ("max_warnings = -1\n", "max_warnings 必须是非负"),
        ("max_non_error = -1\n", "max_non_error 必须是非负"),
        ("max_rule = 3\n", "max_rule 必须是"),
        ("[max_rule]\nfoo = -1\n", "max_rule.foo 必须是非负"),
    ],
)
def test_malformed_config_raises_config_error(tmp_path: Path, content: str, match: str) -> None:
    path = _write(tmp_path, content)
    with pytest.raises(ConfigError, match=match):
        load_config(path)


def test_pyproject_missing_section_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, '[project]\nname = "demo"\n', name="pyproject.toml")
    with pytest.raises(ConfigError, match="tool.pytexlogs"):
        load_config(path)


def test_nested_tool_section_in_plain_toml(tmp_path: Path) -> None:
    path = _write(tmp_path, "[tool.pytexlogs]\nwidth = 80\n")
    loaded = load_config(path)
    assert loaded.width == 80


def test_valid_max_rule_table_is_parsed(tmp_path: Path) -> None:
    path = _write(tmp_path, "[max_rule]\nundefined_control = 3\noverfull = 5\n")
    loaded = load_config(path)
    assert loaded.max_rule == (("undefined_control", 3), ("overfull", 5))
