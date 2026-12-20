#!/usr/bin/env python3
"""从 CHANGELOG.md 提取指定版本的章节，供 GitHub Release 正文与发布前校验使用。

用法：
    python tools/release/changelog_notes.py v0.6.7
    python tools/release/changelog_notes.py v0.6.7 --changelog path/to/CHANGELOG.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

DEFAULT_CHANGELOG = Path(__file__).resolve().parents[2] / "CHANGELOG.md"


def has_unreleased(changelog: Path = DEFAULT_CHANGELOG) -> bool:
    """CHANGELOG 是否仍有 ``## Unreleased`` 章节（发布前必须改成具体版本号）。"""
    lines = changelog.read_text(encoding="utf-8").splitlines()
    return any(re.match(r"^##\s+Unreleased(?:\s|$)", line, flags=re.IGNORECASE) for line in lines)


def extract(tag: str, changelog: Path = DEFAULT_CHANGELOG) -> str:
    """提取 ``tag`` 对应版本章节（含标题行），找不到或为空时抛 ``ValueError``。"""
    version = tag.removeprefix("v").strip()
    if not version:
        raise ValueError("tag/version 不能为空")
    lines = changelog.read_text(encoding="utf-8").splitlines()
    heading = re.compile(rf"^##\s+v?{re.escape(version)}(?:\s|$|（)")
    start = next((i for i, line in enumerate(lines) if heading.match(line)), None)
    if start is None:
        raise ValueError(f"CHANGELOG 中找不到版本 {version} 的二级标题")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = "\n".join(lines[start:end]).strip()
    if not body:
        raise ValueError(f"版本 {version} 的章节为空")
    return body + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="标签或版本号，例如 v0.6.7 或 0.6.7")
    parser.add_argument("--changelog", type=Path, default=DEFAULT_CHANGELOG)
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(extract(args.tag, args.changelog))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
