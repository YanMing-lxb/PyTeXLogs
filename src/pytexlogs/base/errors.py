"""业务异常基类：携带退出码，CLI 边界统一收口。

纯类型层，不依赖 rich / 终端 / 领域模型。既有 ``ParseError``、``ConfigError``
沿用各自名字与既有 ``except`` 捕获语义，仅继承本基类以统一退出码口径。
"""

from __future__ import annotations


class PyTeXLogsError(Exception):
    """所有业务异常的基类：携带建议退出码与人类可读消息。

    Args:
        code: CLI 边界据此决定进程退出码；0 表示正常退出。
        message: 面向调用方/终端的错误描述。
    """

    #: 建议退出码。
    code: int
    #: 面向调用方的错误消息。
    message: str

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
