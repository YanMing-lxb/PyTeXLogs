# 发布流程（PyTeXLogs）

PyTeXLogs 是纯 Python 库，发布链路只包含“构建 → 门禁 → GitHub Release + PyPI”，
没有人工验收记录（不涉及 `records/`、`assets/` 暂存目录）。

## 一次完整发布

```powershell
# 1. 准备版本与 CHANGELOG（提交并推送到 main）
#    修改 src/pytexlogs/base/version.py 的 __version__，
#    把 CHANGELOG.md 的 ## Unreleased 改写为 ## v<版本> - <日期>
git push origin main

# 2. 远端演练：只构建、不发布，验证工作流本身可用
just dryrun

# 3. 交互确认后创建并推送 v<版本> 标签，自动等待 Release 结果
just upload
```

`just upload` 会先显示说明并交互确认（脚本场景可加 `--yes` 跳过确认），推送标签后 `Release.yml` 会自动完成：

1. `build-package`（可复用工作流 `build-package.yml`）：构建 wheel + sdist 并上传工件；
2. `release-gate`：校验标签与 `version.py` 一致，并把 wheel 装进干净虚拟环境执行
   `import pytexlogs` 与 `pytexlogs --version`；
3. `publish-to-github-release`：从 `CHANGELOG.md` 提取当前版本章节作为 Release 正文并公开；
4. `publish-to-pypi`：通过 PyPI 可信发布上传 `dist/` 下的 wheel 与 sdist。

`publish-to-pypi` 必须留在 `.github/workflows/Release.yml` 内：PyPI 可信发布按
工作流文件名与 `pypi` 环境绑定，拆到其他文件会导致发布鉴权失效。

## 放弃发布：just rollback

`just rollback` 只撤销尚未公开的内容：GitHub 草稿 Release → 远端标签 → 本地标签。
若 GitHub Release 已公开发布（说明本次标签已进入自动发布阶段），脚本会拒绝执行；
PyPI 已发布的版本不可覆盖，只能提升版本号后发布新版本。

```powershell
just rollback --check   # 只列出将清理的内容，不删除
just rollback           # 交互确认后清理
just rollback --yes     # 跳过确认（脚本场景）
```

## 本地校验命令

| 命令 | 作用 |
| --- | --- |
| `just test` | 全量 pytest（与 CI 一致） |
| `just lint` | `ruff check` + `ruff format --check` + `just --fmt --check` |
| `just fmt` | 自动格式化 Python 代码与 `justfile` |
| `just check` | lint + test + compileall + CLI 冒烟 |
| `just actions` | 检查 `.github/**` 里引用的 action 版本（`--apply` 升级 semver 引用） |
| `just whl` | 清理后构建 wheel + sdist 到 `dist/` |
| `just clean` | 清理构建产物、`__pycache__`、`.pytest_cache`、`.ruff_cache` 等缓存 |

## CI 门禁（`.github/workflows/CI.yml`）

- `lint-and-test`：Ubuntu + Windows 双平台矩阵（单平台失败不取消另一平台），
  Windows 通过复合 action `set-utf8` 统一 UTF-8；锁文件注册表守卫阻止第三方 PyPI 镜像；
  ruff、pytest（分支覆盖率门槛 90%）、compileall、CLI 冒烟；
- `package-smoke`：构建分发包并在干净虚拟环境安装 wheel，验证独立导入与 CLI；
- `workflow-lint`：用 `actionlint` 检查所有工作流与复合 action。

## 发布脚本（仅标准库）

`tools/release/` 下的脚本都用 `uv run --no-project python ...` 运行，不依赖项目虚拟环境：

- `ci_dryrun.py`：`just dryrun`，触发 `Release.yml` 的 `dry_run=true` 演练（支持 `--check`、`--no-watch`）；
- `upload.py`：`just upload`，前置检查（工作区干净、main、与 origin/main 一致、CHANGELOG 校验）后打标签并等待结果；
- `rollback.py`：`just rollback`；
- `check_actions.py`：`just actions`；
- `changelog_notes.py`：从 `CHANGELOG.md` 提取版本章节；
- `release_common.py`：共用 git / GitHub API / 运行轮询工具。

每个发布命令无论成功还是失败，末尾都会打印对应的“下一步”指引。