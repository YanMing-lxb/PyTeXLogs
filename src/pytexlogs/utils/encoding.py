"""日志文本编码辅助：多编码尝试、BOM 识别与 ANSI 清理。"""

import codecs
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

#: 先按 BOM 判定的编码。UTF-32 必须排在 UTF-16 前面：``FF FE 00 00``
#: 也以 ``FF FE`` 开头，先判 UTF-16 会把 UTF-32LE 日志解成带 NUL 的乱码。
_BOM_ENCODINGS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

#: ANSI CSI 转义序列（颜色、光标移动等）；日志重定向后通常没有，但
#: ``latexmk -color=always`` 一类工具会保留，解析前必须剥掉。
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

#: 日志解码候选编码（按"误判概率从低到高"排序）。
#:
#: 说明：
#: - ``utf-8-sig`` 只在有 BOM 时才会与 ``utf-8`` 产生差异；它同样能解码所有
#:   合法 UTF-8 字节，因此不再单列 ``utf-8``，避免一次无意义的重复尝试；
#: - 不再保留 ``utf-8``：``utf-8-sig`` 覆盖它；
#: - ``latin-1`` 只能放在**最后**：它对任意字节都能成功解码，放在前面会把
#:   GBK/Shift-JIS 日志静默解成乱码。只有 UTF-8/GB18030 都失败时才说明日志
#:   是 TeX 直接吐出的 8-bit 字节（例如 ``Erişen`` 被写成 ``Eri\xb3en``），
#:   此时 latin-1 能保留原文而不是替换成 U+FFFD。
FALLBACK_ENCODINGS: tuple[str, ...] = (
    "utf-8-sig",
    "gb18030",
    "latin-1",
)


def strip_ansi(text: str) -> str:
    """删除 ANSI CSI 转义序列，保留正文与换行。"""
    return _ANSI_CSI_RE.sub("", text)


def decode_log_bytes(data: bytes, *, source: str = "<unknown>") -> str:
    """把日志字节解码为文本：先认 BOM，再按候选编码兜底，最后剥离 ANSI。"""
    for bom, encoding in _BOM_ENCODINGS:
        if not data.startswith(bom):
            continue
        try:
            return strip_ansi(data.decode(encoding))
        except UnicodeDecodeError:
            break

    for encoding in FALLBACK_ENCODINGS:
        try:
            return strip_ansi(data.decode(encoding))
        except UnicodeDecodeError:
            continue

    logger.warning(
        "日志 %s 无法用 %s 解码，已按 utf-8 + replace 兜底，错误文本可能出现乱码",
        source,
        "/".join(FALLBACK_ENCODINGS),
    )
    return strip_ansi(data.decode("utf-8", errors="replace"))


def read_log_text(log_path: str | Path) -> str:
    """读取日志文件，多编码兜底。

    依次尝试 BOM 指定编码与 :data:`FALLBACK_ENCODINGS`；全部失败时用
    ``utf-8`` + ``errors="replace"`` 兜底，并记录一条 warning（乱码日志要在
    日志里留痕，否则解析出来的错误文本会"看起来正常但内容错位"）。
    """
    path = Path(log_path)
    return decode_log_bytes(path.read_bytes(), source=str(path))
