"""发布工具链（tools/release）纯离线单元测试。

覆盖 version 读取、CHANGELOG 提取、action 版本判定、标签运行定位、
GitHub Release 查询与 rollback 计划等逻辑；不访问网络，不执行真实 git/gh 命令。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

RELEASE_DIR = Path(__file__).resolve().parent.parent / "tools" / "release"
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import changelog_notes  # noqa: E402
import check_actions  # noqa: E402
import ci_dryrun  # noqa: E402
import release_common  # noqa: E402
import rollback  # noqa: E402
import upload  # noqa: E402


def _cp(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["fake"], returncode=returncode, stdout=stdout, stderr=stderr)


def _run(run_id: int, status: str, conclusion: str | None, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": run_id,
        "status": status,
        "conclusion": conclusion,
        "html_url": f"https://github.com/o/r/actions/runs/{run_id}",
        "path": ".github/workflows/Release.yml",
        "event": "push",
        "head_repository": {"full_name": "o/r"},
        "head_sha": "abc123",
        "head_branch": "v0.6.8",
    }
    data.update(extra)
    return data


# ---------------------------------------------------------------------------
# release_common: 版本读取
# ---------------------------------------------------------------------------


def test_read_version_and_release_tag() -> None:
    version = release_common.read_version()
    assert version and release_common.release_tag() == f"v{version}"


def test_read_version_missing_file(tmp_path: Path) -> None:
    with pytest.raises(release_common.ReleaseError, match="版本文件不存在"):
        release_common.read_version(tmp_path / "version.py")


def test_read_version_invalid_content(tmp_path: Path) -> None:
    file = tmp_path / "version.py"
    file.write_text('__version__ = "\n', encoding="utf-8")
    with pytest.raises(release_common.ReleaseError, match="无法在"):
        release_common.read_version(file)


# ---------------------------------------------------------------------------
# changelog_notes
# ---------------------------------------------------------------------------

SAMPLE_CHANGELOG = """# Changelog

## Unreleased

### 修复

- 某修复

## v0.6.7 - 2026-12-13

> 摘要

### 特性

- 新特性 A

## v0.6.6 - 2026-12-01

- 旧版本
"""


def _write_changelog(tmp_path: Path, text: str = SAMPLE_CHANGELOG) -> Path:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_changelog_extract_section(tmp_path: Path) -> None:
    path = _write_changelog(tmp_path)
    body = changelog_notes.extract("v0.6.7", path)
    assert body.startswith("## v0.6.7 - 2026-12-13")
    assert "新特性 A" in body
    assert "旧版本" not in body
    assert changelog_notes.extract("0.6.7", path) == body


def test_changelog_extract_missing_and_empty(tmp_path: Path) -> None:
    path = _write_changelog(tmp_path)
    with pytest.raises(ValueError, match="找不到版本"):
        changelog_notes.extract("v9.9.9", path)
    with pytest.raises(ValueError, match="不能为空"):
        changelog_notes.extract("v", path)


def test_changelog_has_unreleased(tmp_path: Path) -> None:
    assert changelog_notes.has_unreleased(_write_changelog(tmp_path)) is True
    released = _write_changelog(tmp_path, SAMPLE_CHANGELOG.replace("## Unreleased", "## v0.6.8"))
    assert changelog_notes.has_unreleased(released) is False


# ---------------------------------------------------------------------------
# check_actions
# ---------------------------------------------------------------------------

SAMPLE_WORKFLOW = """name: sample
steps:
  - uses: actions/checkout@v7
  - uses: ./.github/actions/set-utf8
  - uses: docker://alpine:3.20
  - uses: astral-sh/setup-uv@v10.4.2  # 注释
  - run: echo hi
"""


def test_parse_uses_skips_local_and_docker(tmp_path: Path) -> None:
    path = tmp_path / "wf.yml"
    path.write_text(SAMPLE_WORKFLOW, encoding="utf-8")
    refs = check_actions.parse_uses(path)
    assert [(slug, ref, line) for slug, ref, line, _ in refs] == [
        ("actions/checkout", "v7", 3),
        ("astral-sh/setup-uv", "v10.4.2", 6),
    ]


@pytest.mark.parametrize(
    ("current", "latest", "expected"),
    [
        ("v7", "v7.1.2", "major-tag"),
        ("v6", "v7.1.2", "outdated"),
        ("v10.4.2", "v10.5.0", "outdated"),
        ("v10.4.2", "v10.4.2", "up-to-date"),
        ("v10.4.2", None, "unknown"),
        ("latest", "v10.4.2", "unknown"),
    ],
)
def test_classify_action_version(current: str, latest: str | None, expected: str) -> None:
    status, note = check_actions.classify(current, latest)
    assert status == expected
    assert note


def test_latest_tag_prefers_release_then_tags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_actions, "api_get", lambda path, token: {"tag_name": "v1.2.3"})
    assert check_actions.latest_tag("a/b", "") == "v1.2.3"

    def fake_tags(path: str, token: str) -> object:
        if "releases/latest" in path:
            return None
        return [{"name": "v0.9.0"}]

    monkeypatch.setattr(check_actions, "api_get", fake_tags)
    assert check_actions.latest_tag("a/b", "") == "v0.9.0"
    monkeypatch.setattr(check_actions, "api_get", lambda path, token: [])
    assert check_actions.latest_tag("a/b", "") is None


# ---------------------------------------------------------------------------
# release_common: Release 查询 / 运行定位 / job 汇报
# ---------------------------------------------------------------------------


def test_find_release_prefers_tag_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_api(method: str, path: str, token: str, payload: Any = None, **kwargs: Any) -> Any:
        calls.append(path)
        return {"tag_name": "v1.0.0", "draft": False}

    monkeypatch.setattr(release_common, "api", fake_api)
    release = release_common.find_release("o/r", "v1.0.0", "t")
    assert release is not None and release["tag_name"] == "v1.0.0"
    assert calls == ["/repos/o/r/releases/tags/v1.0.0"]


def test_find_release_falls_back_to_list_for_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_api(method: str, path: str, token: str, payload: Any = None, **kwargs: Any) -> Any:
        if "/releases/tags/" in path:
            return None
        return [
            {"tag_name": "v0.9.0", "draft": False},
            {"tag_name": "v1.0.0", "draft": True},
        ]

    monkeypatch.setattr(release_common, "api", fake_api)
    release = release_common.find_release("o/r", "v1.0.0", "t")
    assert release is not None and release["draft"] is True


def test_find_release_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(release_common, "api", lambda *a, **k: None if "tags" in a[1] else [])
    assert release_common.find_release("o/r", "v1.0.0", "t") is None


def test_validate_tag_run_success_and_failures() -> None:
    run = _run(1, "completed", "success")
    release_common.validate_tag_run(run, "o/r", "v0.6.8", "abc123")

    broken = _run(2, "completed", "failure", head_branch="main")
    with pytest.raises(release_common.ReleaseError, match="标签一致"):
        release_common.validate_tag_run(broken, "o/r", "v0.6.8", "abc123")


def test_report_jobs_and_failed_names(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "jobs": [
            {"name": "build-package", "conclusion": "success"},
            {"name": "publish-to-pypi", "conclusion": "skipped"},
            {"name": "release-gate", "conclusion": "failure"},
        ]
    }
    monkeypatch.setattr(release_common, "api", lambda *a, **k: payload)
    lines: list[str] = []
    assert release_common.report_jobs("o/r", 1, "t", log=lines.append) is False
    assert any("[!!] release-gate -> failure" in line for line in lines)
    assert release_common.failed_job_names("o/r", 1, "t") == ["release-gate"]

    def boom(*a: Any, **k: Any) -> Any:
        raise release_common.ReleaseError("api down")

    monkeypatch.setattr(release_common, "api", boom)
    assert release_common.failed_job_names("o/r", 1, "t") == []


def test_resolve_tag_run_waits_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = iter(
        [
            {"workflow_runs": [_run(10, "in_progress", None)]},
            {"workflow_runs": [_run(10, "completed", "success")]},
        ]
    )
    monkeypatch.setattr(release_common, "api", lambda *a, **k: next(responses))
    monkeypatch.setattr(release_common.time, "sleep", lambda _s: None)
    lines: list[str] = []
    run = release_common.resolve_tag_run("o/r", "v0.6.8", "abc123", "t", interval=0, log=lines.append)
    assert run["id"] == 10
    assert any("仍在进行中" in line for line in lines)


def test_resolve_tag_run_failure_and_no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        release_common,
        "api",
        lambda path, *a, **k: {"workflow_runs": [_run(11, "completed", "failure")]},
    )
    monkeypatch.setattr(release_common, "failed_job_names", lambda *a, **k: ["release-gate"])
    with pytest.raises(release_common.ReleaseError, match="失败 job：release-gate"):
        release_common.resolve_tag_run("o/r", "v0.6.8", "abc123", "t", log=lambda _m: None)

    monkeypatch.setattr(
        release_common,
        "api",
        lambda *a, **k: {"workflow_runs": [_run(12, "queued", None)]},
    )
    with pytest.raises(release_common.ReleaseError, match="仍在进行中"):
        release_common.resolve_tag_run("o/r", "v0.6.8", "abc123", "t", wait=False, log=lambda _m: None)


def test_resolve_tag_run_no_matching_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        release_common, "api", lambda *a, **k: {"workflow_runs": [_run(13, "completed", "success", head_branch="main")]}
    )
    with pytest.raises(release_common.ReleaseError, match="未找到标签"):
        release_common.resolve_tag_run("o/r", "v0.6.8", "abc123", "t", attempts=1, log=lambda _m: None)


# ---------------------------------------------------------------------------
# upload
# ---------------------------------------------------------------------------


def test_upload_check_changelog(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(upload, "CHANGELOG_FILE", _write_changelog(tmp_path))
    with pytest.raises(release_common.ReleaseError, match="Unreleased"):
        upload._check_changelog("v0.6.8")

    monkeypatch.setattr(
        upload,
        "CHANGELOG_FILE",
        _write_changelog(tmp_path, SAMPLE_CHANGELOG.replace("## Unreleased", "## v0.6.8")),
    )
    with pytest.raises(release_common.ReleaseError, match="找不到版本"):
        upload._check_changelog("v0.6.9")
    upload._check_changelog("v0.6.8")


def test_upload_ensure_local_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_git(*args: str) -> str:
        calls.append(args)
        if args == ("tag", "-l", "v1.0.0"):
            return ""
        return ""

    monkeypatch.setattr(upload, "git", fake_git)
    upload._ensure_local_tag("v1.0.0")
    assert ("tag", "v1.0.0") in calls

    calls.clear()
    monkeypatch.setattr(upload, "git", lambda *args: "v1.0.0" if args[:2] == ("tag", "-l") else "abc")
    upload._ensure_local_tag("v1.0.0")
    assert not any(call[:1] == ("tag",) and len(call) == 2 and call != ("tag", "-l", "v1.0.0") for call in calls)

    def conflicting(*args: str) -> str:
        if args[:2] == ("tag", "-l"):
            return "v1.0.0"
        if args == ("rev-parse", "HEAD"):
            return "newsha"
        return "oldsha"

    monkeypatch.setattr(upload, "git", conflicting)
    with pytest.raises(release_common.ReleaseError, match="拒绝覆盖"):
        upload._ensure_local_tag("v1.0.0")


def test_upload_main_confirm(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    called: list[dict[str, Any]] = []
    monkeypatch.setattr(upload, "upload", lambda **kwargs: called.append(kwargs) or 0)

    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    assert upload.main([]) == 0
    assert called == []
    assert "已取消" in capsys.readouterr().out

    monkeypatch.setattr("builtins.input", lambda _prompt="": "yes")
    assert upload.main(["--no-wait", "--interval", "3"]) == 0
    assert called == [{"wait": False, "interval": 3}]


def test_upload_wait_no_wait_path(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert upload._wait_and_report("o/r", "v1.0.0", "abc", wait=False, interval=0) == 0
    assert "Release.yml" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# rollback
# ---------------------------------------------------------------------------


def test_rollback_describe_and_refuse_published(monkeypatch: pytest.MonkeyPatch) -> None:
    plan = {
        "tag": "v1.0.0",
        "local_sha": "a" * 12,
        "remote_sha": "b" * 12,
        "release": {"isDraft": True, "url": "https://example/release"},
    }
    lines = rollback.describe_plan(plan)
    assert len(lines) == 3
    assert any("草稿 Release" in line for line in lines)
    assert rollback.describe_plan({"tag": "v1.0.0", "local_sha": None, "remote_sha": None, "release": None}) == []

    monkeypatch.setattr(rollback, "_local_tag_sha", lambda tag: None)
    monkeypatch.setattr(rollback, "_remote_tag_sha", lambda tag: None)
    monkeypatch.setattr(
        rollback,
        "gh_release_view",
        lambda tag: {"isDraft": False, "url": "https://example/release"},
    )
    with pytest.raises(release_common.ReleaseError, match="已公开发布"):
        rollback.plan_rollback("v1.0.0")


def test_rollback_execute(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_git_result(*args: str) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return _cp(0)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return _cp(0)

    monkeypatch.setattr(rollback, "git_result", fake_git_result)
    monkeypatch.setattr(rollback.subprocess, "run", fake_run)
    plan = {
        "tag": "v1.0.0",
        "local_sha": "a" * 12,
        "remote_sha": "b" * 12,
        "release": {"isDraft": True, "url": "https://example/release"},
    }
    done = rollback.execute_rollback(plan)
    assert done == ["草稿 Release v1.0.0", "远端标签 v1.0.0", "本地标签 v1.0.0"]
    assert calls[0][:3] == ["gh", "release", "delete"]
    assert calls[1] == ["push", "origin", ":refs/tags/v1.0.0"]
    assert calls[2] == ["tag", "-d", "v1.0.0"]


def test_rollback_main_check_paths(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(
        rollback,
        "plan_rollback",
        lambda tag: {"tag": tag, "local_sha": None, "remote_sha": None, "release": None},
    )
    assert rollback.main(["--tag", "v1.0.0"]) == 0
    assert "无需清理" in capsys.readouterr().out

    monkeypatch.setattr(
        rollback,
        "plan_rollback",
        lambda tag: {"tag": tag, "local_sha": "a" * 12, "remote_sha": None, "release": None},
    )
    assert rollback.main(["--tag", "v1.0.0", "--check"]) == 0
    assert "--check 仅检查" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# ci_dryrun
# ---------------------------------------------------------------------------


def test_ci_dryrun_check(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ci_dryrun, "resolve_token", lambda: "token")
    monkeypatch.setattr(ci_dryrun, "repo_slug", lambda: "o/r")
    assert ci_dryrun.main(["--check", "--ref", "main"]) == 0
    out = capsys.readouterr().out
    assert "前置检查通过" in out and "去掉 --check" in out


def test_ci_dryrun_no_watch(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ci_dryrun, "resolve_token", lambda: "token")
    monkeypatch.setattr(ci_dryrun, "repo_slug", lambda: "o/r")
    monkeypatch.setattr(ci_dryrun, "git", lambda *args: "abc")
    triggered: list[tuple[Any, ...]] = []
    monkeypatch.setattr(ci_dryrun, "api", lambda *a, **k: triggered.append((a, k)) or {})
    monkeypatch.setattr(ci_dryrun, "wait_for_dispatch_run", lambda *a, **k: {"id": 7, "html_url": "https://run/7"})
    assert ci_dryrun.main(["--ref", "main", "--no-watch"]) == 0
    assert triggered
    out = capsys.readouterr().out
    assert "https://run/7" in out and "just upload" in out


def test_ci_dryrun_watch_failure(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ci_dryrun, "resolve_token", lambda: "token")
    monkeypatch.setattr(ci_dryrun, "repo_slug", lambda: "o/r")
    monkeypatch.setattr(ci_dryrun, "git", lambda *args: "abc")
    monkeypatch.setattr(ci_dryrun.time, "sleep", lambda _s: None)

    def fake_api(method: str, path: str, *a: Any, **k: Any) -> dict[str, Any]:
        if method == "POST":
            return {}
        return {"id": 8, "status": "completed", "conclusion": "failure", "html_url": "https://run/8"}

    monkeypatch.setattr(ci_dryrun, "api", fake_api)
    monkeypatch.setattr(ci_dryrun, "wait_for_dispatch_run", lambda *a, **k: {"id": 8, "html_url": "https://run/8"})
    monkeypatch.setattr(ci_dryrun, "report_jobs", lambda *a, **k: False)
    assert ci_dryrun.main(["--ref", "main", "--interval", "0"]) == 1
    assert "重新运行 just dryrun" in capsys.readouterr().out


def test_release_error_fail_helper(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        release_common.fail("原因", "下一步动作")
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "error: 原因" in out and "下一步：下一步动作" in out
