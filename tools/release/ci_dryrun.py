"""触发 GitHub Actions 的 Release 工作流做一次 dry_run（只构建、不发布）。

用途：打 tag 之前先验证构建链路是否还通。dry_run 模式下工作流只构建并上传
artifact，不会往 PyPI 或 GitHub Release 推任何东西。

为什么是独立脚本且只用标准库：
    justfile 里其它 python 配方走 `uv run`（项目虚拟环境），但同一个仓库被 Windows
    与 WSL 交替使用时会互相重建 `.venv`，Windows 侧常因 `.venv/lib64` 报警失败。
    这个命令本质上只是一次 HTTP 调用 + 轮询，因此写成纯标准库脚本，
    配合 `uv run --no-project` 在两边都稳定可跑。

用法：
    python tools/release/ci_dryrun.py                 触发并跟踪到结束（失败时退出码 1）
    python tools/release/ci_dryrun.py --check         只校验 token 与目标，不真的触发
    python tools/release/ci_dryrun.py --no-watch      触发后立即返回，只打印运行地址
    python tools/release/ci_dryrun.py --ref <分支>    指定分支（默认当前分支）

需要 token：环境变量 GH_TOKEN 或 GITHUB_TOKEN，或者已登录的 gh CLI。
token 需要 actions:write（经典 token 勾选 workflow 即可）。
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_common import (  # noqa: E402
    DEFAULT_WORKFLOW,
    ReleaseError,
    api,
    git,
    repo_slug,
    report_jobs,
    resolve_token,
    wait_for_dispatch_run,
)

SUCCESS_NEXT_STEP = "演练通过；确认版本与 CHANGELOG 后运行 just upload 创建并推送标签，发布结果会自动等待并打印。"
FAILURE_NEXT_STEP = "按上方运行链接排查失败 job；修复并 push 到 main 后重新运行 just dryrun。"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="触发 Release 工作流的 dry_run（只构建不发布）")
    parser.add_argument("--workflow", default=DEFAULT_WORKFLOW, help="工作流文件名（默认 Release.yml）")
    parser.add_argument("--ref", default="", help="分支名（默认当前分支）")
    parser.add_argument("--check", action="store_true", help="只校验 token 与目标，不触发")
    parser.add_argument("--no-watch", action="store_true", help="触发后立即返回，不跟踪结果")
    parser.add_argument("--interval", type=int, default=20, help="跟踪时的轮询间隔秒数（默认 20）")
    args = parser.parse_args(argv)

    ref = args.ref or git("rev-parse", "--abbrev-ref", "HEAD") or "main"
    slug = repo_slug()
    token = resolve_token()

    if args.check:
        print(f"[OK] 前置检查通过：将触发 {slug} 的 {args.workflow}（ref={ref}，dry_run=true）")
        print("下一步：去掉 --check 正式运行 just dryrun。")
        return 0

    # workflow_dispatch 跑的是远端代码，本地未推送的改动不会生效
    local = git("rev-parse", "HEAD")
    remote = git("rev-parse", f"origin/{ref}")
    if not remote:
        print(f"[!] 没有 origin/{ref}：请确认分支已推送到远端")
    elif local and local != remote:
        print(f"[!] 本地 {ref} 与 origin/{ref} 不一致：CI 跑的是远端代码，请先 push")

    since = datetime.now(UTC).replace(microsecond=0)
    print(f"[>] 触发 {slug} 的 {args.workflow}（ref={ref}，dry_run=true，只构建不发布）")
    api(
        "POST",
        f"/repos/{slug}/actions/workflows/{args.workflow}/dispatches",
        token,
        {"ref": ref, "inputs": {"dry_run": "true"}},
    )

    run = wait_for_dispatch_run(slug, args.workflow, ref, token, since)
    print(f"运行地址: {run['html_url']}")
    if args.no_watch:
        print("已触发，未跟踪结果（去掉 --no-watch 可自动跟踪）。")
        print("下一步：到运行地址查看构建结果；通过后运行 just upload。")
        return 0

    print("等待构建结束…")
    while True:
        run = api("GET", f"/repos/{slug}/actions/runs/{run['id']}", token) or {}
        if run.get("status") == "completed":
            break
        time.sleep(args.interval)

    print(f"结论: {run.get('conclusion') or '未知'}（{run.get('html_url', '')}）")
    jobs_ok = report_jobs(slug, int(run["id"]), token)
    ok = jobs_ok and run.get("conclusion") == "success"
    print(f"下一步：{SUCCESS_NEXT_STEP if ok else FAILURE_NEXT_STEP}")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print(f"下一步：{FAILURE_NEXT_STEP}", file=sys.stderr)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print("\n已中断（已触发的那次运行不会因此取消）")
        raise SystemExit(130) from None
