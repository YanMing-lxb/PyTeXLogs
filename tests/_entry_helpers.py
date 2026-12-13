"""测试侧条目工厂：把旧 ``ReportEntry(level="warning", ...)`` 构造迁移到 ``LogEntry``。

P2 起条目模型统一为 :class:`~pytexlogs.core.models.LogEntry`，等级内部只存枚举；
测试用字符串等级时经 ``level_from_value`` 归一，避免每个文件再写一份映射。
"""

from pytexlogs.core.models import LogEntry, level_from_value


def make_entry(level: str, file: str = "", line: int = 0, text: str = "", **kwargs) -> LogEntry:
    """构造 :class:`LogEntry`；``level`` 可为枚举或字符串，其余字段按 kwargs 透传。"""
    return LogEntry(
        level=level_from_value(level),
        file=file,
        line=line,
        text=text,
        **kwargs,
    )
