"""Nomencl 符号表 .nlg 日志解析器实现。"""

from typing import Any

from ..core.models import BaseLogParser, LogEntry, LogLevel, ParsedLog
from .index_patterns import (
    entries_re,
    error_re,
    miktex_entries_re,
    miktex_style_error_brief_re,
    miktex_style_error_re,
    style_error_level,
    warning_dash_re,
    warning_line_re,
)


class NomenclParser(BaseLogParser):
    """Nomencl 符号表解析器：解析 .nlg 日志。"""

    #: .nlg 解析只依赖日志文本与 root_file，不读 .nlo/.nls 等兄弟文件。
    cacheable = True

    def __init__(self, root_file: str | None = None) -> None:
        """初始化 NomenclParser：调用父类并设置 nomencl 默认工具元数据。"""
        super().__init__(root_file)
        self.build_log: list[LogEntry] = []
        self._nomenclature_entries = 0
        self._style_errors = 0
        #: 上一条待补正文的 MiKTeX style error 标题行。
        self._pending_style_error: LogEntry | None = None

    def parse(self, log_text: str, root_file: str | None = None) -> ParsedLog:
        """解析 Nomencl .nlg 文本并返回 ParsedLog。"""
        if root_file:
            self.root_file = root_file
        elif not self.root_file:
            self.root_file = "main.tex"

        self.build_log.clear()
        self._nomenclature_entries = 0
        self._style_errors = 0
        self._pending_style_error = None

        self._scan_makeindex(log_text)

        stats: dict[str, Any] = {
            "nomenclature_entries": self._nomenclature_entries,
            "style_errors_count": self._style_errors,
        }

        return ParsedLog(
            entries=self.build_log[:],
            raw_text=log_text,
            tool_name="nomencl",
            category="glossary",
            importance="low",
            stats=stats,
        )

    def _scan_makeindex(self, log_text: str) -> None:
        file_ref = self.root_file
        for raw_line in log_text.split("\n"):
            line = raw_line.strip()

            # 接住上一条 style error 的续行
            if self._pending_style_error is not None:
                if line.startswith("--"):
                    detail = line[2:].strip()
                    if detail:
                        self._pending_style_error.text = f"{self._pending_style_error.text}：{detail}"
                    # 具体的 ``Unknown specifier`` 只出现在续行；等到续行才知道
                    # 这是版本不匹配（见 index_patterns.style_error_level），就地降级。
                    if style_error_level(detail) is LogLevel.WARNING:
                        self._pending_style_error.level = LogLevel.WARNING
                    self._pending_style_error = None
                    continue
                self._pending_style_error = None

            m = entries_re.match(line) or miktex_entries_re.search(line)
            if m:
                self._nomenclature_entries = int(m.group(1))
                continue

            m = miktex_style_error_re.match(line)
            if m:
                self._style_errors += 1
                entry = LogEntry(
                    level=style_error_level(m.group(1)),
                    file=m.group(2).strip() or file_ref,
                    line=int(m.group(3)),
                    text=m.group(1).strip(),
                )
                self.build_log.append(entry)
                self._pending_style_error = entry
                continue

            m = miktex_style_error_brief_re.match(line)
            if m:
                self._style_errors += 1
                self.build_log.append(
                    LogEntry(
                        level=style_error_level(m.group(1)),
                        file=file_ref,
                        line=1,
                        text=m.group(1).strip(),
                    )
                )
                continue

            m = error_re.match(line)
            if m:
                self.build_log.append(
                    LogEntry(
                        level=LogLevel.ERROR,
                        file=file_ref,
                        line=1,
                        text=m.group(1).strip(),
                    )
                )
                continue
            m = warning_line_re.match(line)
            if m:
                self.build_log.append(
                    LogEntry(
                        level=LogLevel.WARNING,
                        file=file_ref,
                        line=int(m.group(1)),
                        text=m.group(2).strip(),
                    )
                )
                continue
            m = warning_dash_re.match(line)
            if m:
                self.build_log.append(
                    LogEntry(
                        level=LogLevel.WARNING,
                        file=file_ref,
                        line=1,
                        text=m.group(1).strip(),
                    )
                )
                continue
