"""撤销当前版本尚未公开的发布内容：清理本地标签、远端标签与 GitHub 草稿 Release。

PyTeXLogs 的 Release.yml 在标签推送后会自动公开 GitHub Release 并发布到 PyPI，
因此 rollback 的定位是“发布前/失败后的兜底”：
- 只删除未公开的草稿 Release；若 Release 已公开发布，拒绝任何删除，避免误删已发布版本；
- 不触碰 main 分支提交与 Actions 运行记录；
- PyPI 已发布的版本无法撤销或覆盖，只能发布新版本。

用法：
    python tools/release/rollback.py            先列出清单并交互确认后清理
    python tools/release/rollback.py --check    只检查并列出将清理的内容
    python tools/release/rollback.py --yes      跳过交互确认直接清理
    python tools/release/rollback.py --tag v0.6.7
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_common import (  # noqa: E402
    ROOT_DIR,
    ReleaseError,
    gh_release_view,
    git_result,
    release_tag,
)

CONFIRM_PROMPT = "是否继续？输入 y 回车确认，输入 n 或直接回车取消 (y/N)"


def _detail(result: subprocess.CompletedProcess[str]) -> str:
    return result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"


def _local_tag_sha(tag: str) -> str | None:
    result = git_result("rev-list", "-n", "1", tag)
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return result.stdout.strip()


def _remote_tag_sha(tag: str) -> str | None:
    result = git_result("ls-remote", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}")
    if result.returncode != 0:
        raise ReleaseError(f"读取远端标签失败：{_detail(result)}")
    shas = [line.split()[0] for line in result.stdout.splitlines() if len(line.split()) == 2]
    return shas[-1] if shas else None


def plan_rollback(tag: str) -> dict[str, Any]:
    """收集待清理的本地标签、远端标签与草稿 Release；已公开的 Release 直接拒绝。"""
    local_sha = _local_tag_sha(tag)
    remote_sha = _remote_tag_sha(tag)
    release = gh_release_view(tag)
    if release and release.get("isDraft") is not True:
        raise ReleaseError(
            f"Release {tag} 已公开发布（{release.get('url', '')}），rollback 只撤销未公开内容，拒绝继续；"
            "PyPI 已发布的版本不可覆盖，如发布有误请提升版本号后发布新版本"
        )
    return {"tag": tag, "local_sha": local_sha, "remote_sha": remote_sha, "release": release}


def describe_plan(plan: dict[str, Any]) -> list[str]:
    """把清理计划转成人类可读的条目列表。"""
    tag = plan["tag"]
    lines: list[str] = []
    if plan["release"]:
        lines.append(f"删除 GitHub 草稿 Release {tag}（{plan['release'].get('url', '')}）")
    if plan["remote_sha"]:
        lines.append(f"删除远端标签 origin/{tag}（{plan['remote_sha'][:12]}）")
    if plan["local_sha"]:
        lines.append(f"删除本地标签 {tag}（{plan['local_sha'][:12]}）")
    return lines


def execute_rollback(plan: dict[str, Any]) -> list[str]:
    """按草稿 Release → 远端标签 → 本地标签的顺序删除，返回已删除项。"""
    tag = plan["tag"]
    done: list[str] = []
    if plan["release"]:
        delete = subprocess.run(
            ["gh", "release", "delete", tag, "--yes"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if delete.returncode != 0:
            raise ReleaseError(f"删除草稿 Release 失败：{_detail(delete)}")
        done.append(f"草稿 Release {tag}")
    if plan["remote_sha"]:
        result = git_result("push", "origin", f":refs/tags/{tag}")
        if result.returncode != 0:
            raise ReleaseError(f"删除远端标签 {tag} 失败：{_detail(result)}")
        done.append(f"远端标签 {tag}")
    if plan["local_sha"]:
        result = git_result("tag", "-d", tag)
        if result.returncode != 0:
            raise ReleaseError(f"删除本地标签 {tag} 失败：{_detail(result)}")
        done.append(f"本地标签 {tag}")
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default=release_tag(), help="要撤销的版本标签（默认当前版本）")
    parser.add_argument("--check", action="store_true", help="只检查并列出将清理的内容，不执行删除")
    parser.add_argument("--yes", action="store_true", help="跳过交互确认直接清理")
    args = parser.parse_args(argv)

    try:
        plan = plan_rollback(args.tag)
    except (ReleaseError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("下一步：按上方提示处理后重新运行 just rollback。", file=sys.stderr)
        return 1

    lines = describe_plan(plan)
    if not lines:
        print(f"无需清理：未发现 {args.tag} 的本地标签、远端标签或草稿 Release。")
        print("下一步：如需发布，运行 just upload 创建并推送标签；若只是检查状态，可运行 just dryrun。")
        return 0

    print(f"将撤销 {args.tag} 尚未公开的发布内容：")
    for line in lines:
        print(f"  - {line}")
    print("不会改动 main 分支提交与 Actions 运行记录，也不会撤销 PyPI 上已发布的版本。")
    if args.check:
        print("（--check 仅检查，未执行删除）")
        print("下一步：确认清单无误后运行 just rollback 执行清理。")
        return 0

    if not args.yes:
        try:
            answer = input(f"{CONFIRM_PROMPT}: ").strip().lower()
        except EOFError, KeyboardInterrupt:
            answer = ""
        if answer not in {"y", "yes"}:
            print("已取消：未删除任何标签或草稿。")
            return 0

    try:
        done = execute_rollback(plan)
    except (ReleaseError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("下一步：按上方提示处理后重新运行 just rollback（会自动检查并清理剩余项）。", file=sys.stderr)
        return 1

    print(f"✓ 已撤销 {args.tag}：{'、'.join(done)}。")
    print(
        "下一步：修复问题后重新运行 just upload 创建并推送标签；如需修改版本号，请同步更新 version.py 与 CHANGELOG.md。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
