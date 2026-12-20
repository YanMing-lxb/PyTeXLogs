"""PyTeXLogs 发布辅助脚本共用工具（仅标准库）。

ci_dryrun / upload / rollback / changelog_notes 都以
``uv run --no-project python tools/release/<脚本>.py`` 运行，不依赖项目虚拟环境：
同一仓库在 Windows 与 WSL 之间切换时 ``.venv`` 会互相重建，纯标准库脚本更稳。

约定：
- 可预期的失败统一抛 ``ReleaseError``，由各脚本入口打印中文“下一步”指引；
- GitHub token 优先取 ``GH_TOKEN`` / ``GITHUB_TOKEN``，其次是已登录的 ``gh`` CLI；
- token 只放在请求头里，不会写进日志。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

ROOT_DIR = Path(__file__).resolve().parents[2]
SRC_VERSION_FILE = ROOT_DIR / "src" / "pytexlogs" / "base" / "version.py"
CHANGELOG_FILE = ROOT_DIR / "CHANGELOG.md"

GITHUB_API = "https://api.github.com"
DEFAULT_WORKFLOW = "Release.yml"
WORKFLOW_PATH = ".github/workflows/Release.yml"
FALLBACK_SLUG = "YanMing-lxb/PyTeXLogs"
DEFAULT_WAIT_INTERVAL = 10
DEFAULT_WAIT_ATTEMPTS = 180


class ReleaseError(RuntimeError):
    """发布流程中可预期的失败，携带面向用户的中文原因。"""


def read_version(version_file: Path = SRC_VERSION_FILE) -> str:
    """从 ``src/pytexlogs/base/version.py`` 读取 ``__version__``。"""
    if not version_file.exists():
        raise ReleaseError(f"版本文件不存在：{version_file}")
    content = version_file.read_text(encoding="utf-8")
    match = re.search(r"""^__version__\s*=\s*['"]([^'"]+)['"]""", content, flags=re.MULTILINE)
    if not match:
        raise ReleaseError(f"无法在 {version_file} 中找到 __version__")
    return match.group(1)


def release_tag() -> str:
    """返回当前版本对应的标签名（``v<version>``）。"""
    return f"v{read_version()}"


def git_result(*args: str) -> subprocess.CompletedProcess[str]:
    """在仓库根目录执行 git，不做失败检查。"""
    return subprocess.run(
        ["git", *args],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def git(*args: str) -> str:
    """在仓库根目录执行 git；失败时抛 ``ReleaseError``。"""
    result = git_result(*args)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        raise ReleaseError(f"git {' '.join(args)} 失败：{detail}")
    return result.stdout.strip()


def ensure_clean_worktree() -> None:
    """要求工作区没有未提交或未跟踪改动。"""
    if git("status", "--porcelain"):
        raise ReleaseError("工作区存在未提交或未跟踪改动，请先提交、清理后再继续")


def repo_slug() -> str:
    """从 origin 远程地址解析 ``owner/repo``，解析不出时回落到常量。"""
    url = git("remote", "get-url", "origin")
    match = re.search(r"github\.com[:/]+(.+?)(?:\.git)?$", url)
    return match.group(1) if match else FALLBACK_SLUG


def current_tag() -> str:
    """返回当前版本对应的标签，并确保本地标签存在且正好指向 HEAD。"""
    tag = release_tag()
    try:
        tag_sha = git("rev-list", "-n", "1", tag)
    except ReleaseError as exc:
        raise ReleaseError(f"本地缺少标签 {tag}，请先完成 just upload 并推送标签") from exc
    head_sha = git("rev-parse", "HEAD")
    if tag_sha != head_sha:
        raise ReleaseError(f"当前 HEAD（{head_sha[:12]}）与标签 {tag}（{tag_sha[:12]}）不一致，请检出标签提交后再继续")
    return tag


def run_gh(args: list[str], *, input_text: str | None = None) -> str:
    """调用 gh CLI，统一处理缺失、未登录与命令失败。"""
    try:
        result = subprocess.run(
            ["gh", *args],
            input=input_text,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise ReleaseError("未找到 gh 命令，请先安装 GitHub CLI 并执行 gh auth login") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        if "401" in detail or "authentication" in detail.lower() or "auth login" in detail.lower():
            detail += "（请先执行 gh auth login）"
        raise ReleaseError(f"gh {' '.join(args)} 失败：{detail}")
    return result.stdout.strip()


def gh_release_view(tag: str) -> dict[str, Any] | None:
    """查询 GitHub Release 状态；不存在时返回 None。"""
    result = subprocess.run(
        ["gh", "release", "view", tag, "--json", "isDraft,url"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        lowered = detail.lower()
        if "not found" in lowered or "could not resolve" in lowered:
            return None
        raise ReleaseError(f"查询 GitHub Release 失败：{detail}（请确认 gh 已安装并登录）")
    return json.loads(result.stdout) if result.stdout.strip() else None


def resolve_token() -> str:
    """取 GitHub token：环境变量优先，其次是已登录的 gh CLI。"""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    try:
        result = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    except OSError:
        result = None
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    raise ReleaseError(
        "未找到 GitHub token：请设置 GH_TOKEN（或 GITHUB_TOKEN），或先执行 gh auth login。\n"
        "token 需要 actions:write 权限（经典 token 勾选 workflow 即可）。"
    )


def api(
    method: str,
    path: str,
    token: str,
    payload: dict[str, Any] | None = None,
    *,
    allow_not_found: bool = False,
) -> dict[str, Any] | None:
    """调用 GitHub REST API；token 只放在请求头，不会写进日志。"""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(GITHUB_API + path, data=data, method=method)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        if allow_not_found and exc.code == 404:
            return None
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ReleaseError(f"GitHub API 调用失败 {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise ReleaseError(f"无法访问 GitHub API：{exc.reason}") from exc


def parse_ts(value: str) -> datetime:
    """解析 GitHub API 返回的 UTC 时间戳。"""
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def wait_for_dispatch_run(
    slug: str,
    workflow: str,
    ref: str,
    token: str,
    since: datetime,
    *,
    attempts: int = 20,
    interval: int = 3,
) -> dict[str, Any]:
    """等刚触发的 workflow_dispatch 出现在 runs 列表里。"""
    path = f"/repos/{slug}/actions/workflows/{workflow}/runs?event=workflow_dispatch&branch={ref}&per_page=10"
    for _ in range(max(attempts, 1)):
        for run in (api("GET", path, token) or {}).get("workflow_runs", []):
            if parse_ts(run["created_at"]) >= since:
                return run
        time.sleep(interval)
    raise ReleaseError("触发成功但 60s 内没在 runs 列表里看到本次运行，请到 Actions 页面确认")


def wait_for_run_completion(
    slug: str,
    run_id: int,
    token: str,
    *,
    interval: int = DEFAULT_WAIT_INTERVAL,
    log: Any = print,
) -> dict[str, Any]:
    """轮询指定运行直到结束，返回最终运行对象。"""
    while True:
        run = api("GET", f"/repos/{slug}/actions/runs/{run_id}", token) or {}
        if run.get("status") == "completed":
            return run
        log(f"运行 #{run_id} 仍在进行中（{run.get('status') or '未知'}）…")
        time.sleep(interval)


def report_jobs(slug: str, run_id: int, token: str, *, log: Any = print) -> bool:
    """打印各 job 结论；存在失败 job 时返回 False。"""
    jobs = (api("GET", f"/repos/{slug}/actions/runs/{run_id}/jobs?per_page=50", token) or {}).get("jobs", [])
    ok = True
    for job in jobs:
        conclusion = job.get("conclusion") or "?"
        mark = "[OK]" if conclusion == "success" else ("[--]" if conclusion == "skipped" else "[!!]")
        log(f"  {mark} {job.get('name')} -> {conclusion}")
        if conclusion not in {"success", "skipped"}:
            ok = False
    return ok


def failed_job_names(slug: str, run_id: int, token: str) -> list[str]:
    """返回失败 job 名称列表；查询失败时返回空列表（只影响提示细节）。"""
    try:
        jobs = (api("GET", f"/repos/{slug}/actions/runs/{run_id}/jobs?per_page=50", token) or {}).get("jobs", [])
    except ReleaseError:
        return []
    return [str(job.get("name", "?")) for job in jobs if job.get("conclusion") not in {None, "success", "skipped"}]


def find_release(slug: str, tag: str, token: str) -> dict[str, Any] | None:
    """查找 tag 对应的 Release（包括草稿）。

    REST 的 ``/releases/tags/{tag}`` 不返回草稿（404），因此找不到时再扫列表接口；
    发布状态字段是 ``draft``（``isDraft`` 只存在于 gh CLI / GraphQL）。
    """
    release = api("GET", f"/repos/{slug}/releases/tags/{tag}", token, allow_not_found=True)
    if release:
        return release
    releases = api("GET", f"/repos/{slug}/releases?per_page=100", token) or []
    for item in releases:
        if item.get("tag_name") == tag:
            return item
    return None


def _base_mismatches(run: dict[str, Any], slug: str, tag: str, head_sha: str) -> list[str]:
    """检查运行是否属于本仓库同标签提交的 tag push 构建（不含成功状态）。"""
    repo = (run.get("head_repository") or {}).get("full_name")
    checks = {
        "工作流路径": run.get("path") == WORKFLOW_PATH,
        "触发事件为 tag push": run.get("event") == "push",
        "仓库一致": repo == slug,
        "提交一致": run.get("head_sha") == head_sha,
        "标签一致": run.get("head_branch") == tag,
    }
    return [name for name, ok in checks.items() if not ok]


def validate_tag_run(run: dict[str, Any], slug: str, tag: str, head_sha: str) -> None:
    """复核运行确实是本仓库同标签提交的成功 tag 构建。"""
    repo = (run.get("head_repository") or {}).get("full_name")
    checks = {
        "工作流路径": run.get("path") == WORKFLOW_PATH,
        "触发事件为 tag push": run.get("event") == "push",
        "仓库一致": repo == slug,
        "提交一致": run.get("head_sha") == head_sha,
        "标签一致": run.get("head_branch") == tag,
        "运行已成功": run.get("conclusion") == "success",
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise ReleaseError(
            f"运行 #{run.get('id', '未知')} 校验失败（{'、'.join(failed)}）；"
            f"status={run.get('status') or '未知'}，conclusion={run.get('conclusion') or '未知'}"
        )


def resolve_tag_run(
    slug: str,
    tag: str,
    head_sha: str,
    token: str,
    *,
    wait: bool = True,
    interval: int = DEFAULT_WAIT_INTERVAL,
    attempts: int = DEFAULT_WAIT_ATTEMPTS,
    log: Any = print,
) -> dict[str, Any]:
    """定位标签推送触发的 Release 运行。

    wait=True 时，若构建仍在排队/运行会持续轮询到出结果：成功返回运行对象；
    失败抛出的 ``ReleaseError`` 附带运行链接与失败 job。
    """
    path = f"/repos/{slug}/actions/workflows/{DEFAULT_WORKFLOW}/runs?event=push&per_page=50"
    last_active_id: int | None = None
    max_attempts = max(attempts, 1)
    for attempt in range(max_attempts):
        runs = (api("GET", path, token) or {}).get("workflow_runs", [])
        matching = [run for run in runs if not _base_mismatches(run, slug, tag, head_sha)]
        active = [run for run in matching if run.get("status") != "completed"]
        if active:
            newest = max(active, key=lambda item: int(item.get("id", 0)))
            newest_id = int(newest.get("id", 0))
            url = newest.get("html_url", "")
            if not wait:
                raise ReleaseError(
                    f"标签 {tag} 的 Release 构建仍在进行中（{newest.get('status') or '未知'}）："
                    f"{url or '请到 Actions 查看'}；稍后到 Actions 页面查看结果"
                )
            if last_active_id != newest_id:
                log(f"标签 {tag} 的 Release 构建仍在进行中（{newest.get('status') or '未知'}）：{url}")
                log("等待构建结束…（失败会立即给出日志链接与失败 job）")
                last_active_id = newest_id
            if attempt + 1 < max_attempts:
                time.sleep(interval)
            continue

        successes = [run for run in matching if run.get("conclusion") == "success"]
        if successes:
            return max(successes, key=lambda item: int(item.get("id", 0)))

        if matching:
            newest = max(matching, key=lambda item: int(item.get("id", 0)))
            url = newest.get("html_url", "")
            failed = failed_job_names(slug, int(newest.get("id", 0)), token)
            detail = f"，失败 job：{'、'.join(failed)}" if failed else ""
            raise ReleaseError(
                f"标签 {tag} 的 Release 构建未成功（conclusion={newest.get('conclusion') or '未知'}{detail}）："
                f"{url or '请到 Actions 查看'}；请查看日志修复后重试，或运行 just rollback 撤销标签"
            )

        if wait and attempt + 1 < max_attempts:
            if last_active_id != 0:
                log(f"尚未看到标签 {tag} 的 Release 构建运行，等待工作流触发…")
                last_active_id = 0
            time.sleep(interval)
            continue
        raise ReleaseError(f"未找到标签 {tag} 对应的 Release 构建运行；请确认标签已推送且 Actions 构建完成")

    raise ReleaseError(
        f"等待标签 {tag} 的 Release 构建超时；请到 Actions 页面确认："
        f"https://github.com/{slug}/actions/workflows/{DEFAULT_WORKFLOW}"
    )


def fail(message: str, next_step: str) -> NoReturn:
    """统一错误输出：先原因，后下一步指引，退出码 1。"""
    print(f"error: {message}", flush=True)
    print(f"下一步：{next_step}", flush=True)
    raise SystemExit(1)
