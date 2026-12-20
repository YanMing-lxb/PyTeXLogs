"""创建并推送版本标签（PyPI 与 GitHub Release 由 Release.yml 在标签推送后自动发布）。

纯 Python 包没有人工验收环节：标签一旦推送，Release 工作流会自动完成构建、
门禁校验、GitHub Release 与 PyPI 发布；因此推送前会做完整前置检查：
工作区干净、在 main、HEAD 与 origin/main 一致、CHANGELOG 已写入当前版本、
远端没有指向其它提交的同名标签。

用法：
    python tools/release/upload.py                  交互确认后创建并推送标签，并等待发布结果
    python tools/release/upload.py --yes            跳过交互确认直接执行（脚本场景）
    python tools/release/upload.py --no-wait        推送后立即返回，不等待构建
    python tools/release/upload.py --interval 15    等待时的轮询间隔秒数
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from changelog_notes import extract, has_unreleased  # noqa: E402
from release_common import (  # noqa: E402
    CHANGELOG_FILE,
    ReleaseError,
    ensure_clean_worktree,
    git,
    read_version,
    release_tag,
    repo_slug,
    report_jobs,
    resolve_tag_run,
    resolve_token,
    validate_tag_run,
)

FAILURE_NEXT_STEP = (
    "按上方提示修正后重新运行 just upload；若标签已推送但决定放弃本次发布，"
    "先运行 just rollback --check 查看状态，再运行 just rollback 撤销未公开内容。"
)
CONFIRM_PROMPT = "是否继续？输入 y 回车确认，输入 n 或直接回车取消 (y/N)"


def _confirm() -> bool:
    """交互确认；EOF 或 Ctrl+C 视为取消。"""
    try:
        answer = input(f"{CONFIRM_PROMPT}: ").strip().lower()
    except EOFError, KeyboardInterrupt:
        return False
    return answer in {"y", "yes"}


def _print_intro() -> None:
    print("本步骤会创建并推送 v<版本> 标签（版本取自 src/pytexlogs/base/version.py）；")
    print("标签推送后 Release.yml 会自动构建并发布到 GitHub Release 与 PyPI（纯 Python 包，无需人工验收）。")
    print("前置条件：工作区干净、在 main、HEAD 与 origin/main 一致、CHANGELOG.md 已写入当前版本、远端无冲突标签。")
    print()


def _check_changelog(tag: str) -> None:
    """发布前要求 CHANGELOG 已把 Unreleased 改成当前版本章节。"""
    if has_unreleased(CHANGELOG_FILE):
        raise ReleaseError(f"CHANGELOG.md 仍有 ## Unreleased 章节，请先改为当前版本章节（## {tag} - <日期>）并提交")
    try:
        extract(tag, CHANGELOG_FILE)
    except ValueError as exc:
        raise ReleaseError(f"CHANGELOG.md 校验失败：{exc}") from exc


def _preflight(tag: str) -> str:
    """检查发布前置条件，返回当前 HEAD 的 SHA。"""
    ensure_clean_worktree()
    branch = git("branch", "--show-current")
    if branch != "main":
        raise ReleaseError(f"发布标签只能从 main 分支创建，当前为 {branch or '未知'}")
    head_sha = git("rev-parse", "HEAD")

    remote = git("ls-remote", "origin", "refs/heads/main", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}")
    remote_main = None
    remote_tag_shas: set[str] = set()
    for line in remote.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        sha, ref = parts
        if ref == "refs/heads/main":
            remote_main = sha
        elif ref in (f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"):
            remote_tag_shas.add(sha)
    if remote_main != head_sha:
        raise ReleaseError("本地 HEAD 与 origin/main 不一致，请先提交并推送 main（或先同步远端）")
    if remote_tag_shas and head_sha not in remote_tag_shas:
        raise ReleaseError(f"远端标签 {tag} 已存在且不指向当前 HEAD，拒绝覆盖；请确认版本号或先处理旧标签")

    _check_changelog(tag)
    return head_sha


def _ensure_local_tag(tag: str) -> None:
    """本地标签不存在则创建；已存在时必须正好指向 HEAD（上次中断后的可重试场景）。"""
    existing = git("tag", "-l", tag)
    if not existing:
        git("tag", tag)
        print(f"✓ 标签 {tag} 创建成功")
        return
    head_sha = git("rev-parse", "HEAD")
    tag_sha = git("rev-list", "-n", "1", tag)
    if tag_sha != head_sha:
        raise ReleaseError(f"本地标签 {tag} 已存在且不指向当前 HEAD，拒绝覆盖；请确认版本号或先运行 just rollback")
    print(f"ℹ️ 标签 {tag} 已存在并指向当前 HEAD，跳过创建")


def _push_tag(tag: str) -> None:
    git("push", "origin", tag)
    print(f"✓ 标签 {tag} 已推送到 origin")


def _wait_and_report(slug: str, tag: str, head_sha: str, *, wait: bool, interval: int) -> int:
    if not wait:
        print(f"已推送标签 {tag}，Release 工作流正在运行：https://github.com/{slug}/actions/workflows/Release.yml")
        print("下一步：到 Actions 页面查看 Release 结果（GitHub Release 与 PyPI 会自动发布）。")
        return 0

    token = resolve_token()
    print(f"等待标签 {tag} 的 Release 构建结束…")
    run = resolve_tag_run(slug, tag, head_sha, token, wait=True, interval=interval)
    print(f"✓ 标签 {tag} 的 Release 构建已成功（运行 #{run['id']}：{run.get('html_url', '')}）")
    report_jobs(slug, int(run["id"]), token)
    validate_tag_run(run, slug, tag, head_sha)
    version = read_version()
    print(f"✓ 发布完成：https://github.com/{slug}/releases/tag/{tag}")
    print(f"✓ PyPI 页面：https://pypi.org/project/pytexlogs/{version}/")
    print("下一步：核对 GitHub Release 与 PyPI 页面内容；如需回退请发布新版本（PyPI 已发布版本不可覆盖）。")
    return 0


def upload(*, wait: bool = True, interval: int = 10) -> int:
    """执行完整的标签创建、推送与（可选）等待发布结果流程。"""
    tag = release_tag()
    head_sha = _preflight(tag)
    print(f"版本 v{read_version()} 前置检查通过，开始推送标签 {tag}")

    _ensure_local_tag(tag)
    _push_tag(tag)
    return _wait_and_report(repo_slug(), tag, head_sha, wait=wait, interval=interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="跳过交互确认直接执行")
    parser.add_argument("--no-wait", action="store_true", help="推送标签后立即返回，不等待发布结果")
    parser.add_argument("--interval", type=int, default=10, help="等待构建时的轮询间隔秒数（默认 10）")
    args = parser.parse_args(argv)
    _print_intro()
    if not args.yes and not _confirm():
        print("已取消：未创建标签、未推送。")
        return 0
    return upload(wait=not args.no_wait, interval=args.interval)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print(f"下一步：{FAILURE_NEXT_STEP}", file=sys.stderr)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print("\n已中断：本地/远端标签可能已创建，可运行 just rollback --check 查看状态")
        raise SystemExit(130) from None
