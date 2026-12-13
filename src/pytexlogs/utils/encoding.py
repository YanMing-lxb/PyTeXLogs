"""日志文本编码辅助：多编码尝试、BOM 识别与 ANSI 清理。"""

import codecs
import logging
import os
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

#: GB18030 的双字节区几乎覆盖所有 0x81–0xFE 起始组合，Latin-1/CP1252 文本
#: 里的重音字母（``Bj\xf6rk``、``Eri\xb3en``）会被静默解成汉字。真正的中文
#: 日志里汉字不会夹在两个 ASCII 字母之间，因此把这种“字母-汉字-字母”视为
#: 误判信号，退回 Latin-1。显式 ``encoding=`` 或 ``PYTEXLOGS_ENCODING`` 可绕过。
_GB18030_SUSPICIOUS_RE = re.compile(r"[A-Za-z][\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff][A-Za-z]")

#: 日志解码候选编码（按"误判概率从低到高"排序）。
#:
#: 说明：
#: - ``utf-8-sig`` 只在有 BOM 时才会与 ``utf-8`` 产生差异；它同样能解码所有
#:   合法 UTF-8 字节，因此不再单列 ``utf-8``，避免一次无意义的重复尝试；
#: - 不再保留 ``utf-8``：``utf-8-sig`` 覆盖它；
#: - ``latin-1`` 只能放在**最后**：它对任意字节都能成功解码，放在前面会把
#:   GBK/Shift-JIS 日志静默解成乱码。只有 UTF-8/GB18030 都失败（或被
#:   ``_GB18030_SUSPICIOUS_RE`` 判为误判）时才说明日志是 TeX 直接吐出的
#:   8-bit 字节（例如 ``Eri\xb3en``），此时 latin-1 能保留原文而不是
#:   替换成 U+FFFD。
FALLBACK_ENCODINGS: tuple[str, ...] = (
    "utf-8-sig",
    "gb18030",
    "latin-1",
)


def strip_ansi(text: str) -> str:
    """删除 ANSI CSI 转义序列，保留正文与换行。"""
    return _ANSI_CSI_RE.sub("", text)


def _resolve_encoding(encoding: str | None) -> str | None:
    """显式参数优先；否则读取 ``PYTEXLOGS_ENCODING``。"""
    return encoding or os.environ.get("PYTEXLOGS_ENCODING") or None


def decode_log_bytes(
    data: bytes,
    *,
    source: str = "<unknown>",
    encoding: str | None = None,
) -> str:
    """把日志字节解码为文本：先认 BOM，再按候选编码兜底，最后剥离 ANSI。

    Args:
        data: 原始日志字节。
        source: 仅用于 warning 的来源描述。
        encoding: 强制编码（如 ``gbk`` / ``cp1252``）；也支持环境变量
            ``PYTEXLOGS_ENCODING``。强制编码解码失败会抛 ``UnicodeDecodeError``，
            不再静默回退，便于调用方发现配置错误。
    """
    forced = _resolve_encoding(encoding)
    if forced is not None:
        return strip_ansi(data.decode(forced))

    for bom, bom_encoding in _BOM_ENCODINGS:
        if not data.startswith(bom):
            continue
        try:
            return strip_ansi(data.decode(bom_encoding))
        except UnicodeDecodeError:
            break

    for candidate in FALLBACK_ENCODINGS:
        try:
            text = data.decode(candidate)
        except UnicodeDecodeError:
            continue
        if candidate == "gb18030" and _GB18030_SUSPICIOUS_RE.search(text):
            logger.debug("日志 %s 的 GB18030 解码疑似把 8-bit 字母解成汉字，改试 latin-1", source)
            continue
        return strip_ansi(text)

    logger.warning(
        "日志 %s 无法用 %s 解码，已按 utf-8 + replace 兜底，错误文本可能出现乱码",
        source,
        "/".join(FALLBACK_ENCODINGS),
    )
    return strip_ansi(data.decode("utf-8", errors="replace"))


def read_log_text(log_path: str | Path, *, encoding: str | None = None) -> str:
    """读取日志文件，多编码兜底。

    依次尝试 BOM 指定编码与 :data:`FALLBACK_ENCODINGS`；全部失败时用
    ``utf-8`` + ``errors="replace"`` 兜底，并记录一条 warning（乱码日志要在
    日志里留痕，否则解析出来的错误文本会"看起来正常但内容错位"）。

    ``encoding`` / ``PYTEXLOGS_ENCODING`` 可强制指定编码，适用于日志明确使用
    Latin-1、CP1252 等与 GB18030 冲突的 8-bit 编码。
    """
    path = Path(log_path)
    return decode_log_bytes(path.read_bytes(), source=str(path), encoding=encoding)
