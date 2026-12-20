# ==============================================================================
# PyTeXLogs justfile - 项目构建与开发自动化脚本
# ==============================================================================
# 使用方法：just <配方>
# 示例：
#   just test        运行 pytest 测试套件
#   just lint        运行 ruff 检查 + 格式校验 + justfile 格式校验
#   just check       本地完整校验（lint + test + 编译检查 + CLI 冒烟）
#   just whl         清理后构建 wheel + sdist 分发包
#   just dryrun      远端演练 Release 构建（只构建、不发布）
#   just upload      交互确认后创建并推送 v<版本> 标签，触发 Release 自动发布
#   just rollback    发布前撤销本地/远端标签与未公开的草稿 Release
#   just             列出所有可用配方及说明
# ==============================================================================

# 固定官方 PyPI 索引：避免本机镜像环境变量导致 uv 锁文件误判
export UV_DEFAULT_INDEX := "https://pypi.org/simple"

# Shell 约定：
# - Windows 用 powershell.exe（系统自带）；macOS/Linux 用 sh。
# - sh 带 -euo pipefail：任一步失败立即返回非零，不会“带病继续”。
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]
set shell := ["sh", "-euo", "pipefail", "-c"]

# 发布流程引导（dryrun / upload / rollback 共用，保证步骤与命令一致）
release_guide := '''
PyTeXLogs 发布流程（纯 Python 包，无需人工验收；完整说明见 docs/release.md）：
  1) git push origin main    提交并推送 main（工作区干净，HEAD 与 origin/main 一致）
  2) just dryrun             远端演练构建（只构建、不发布）
  3) just upload             创建并推送 v<版本> 标签，并自动等待 Release 结果
  4) 检查发布结果            PyPI 与 GitHub Release 由 Release.yml 自动发布
  放弃发布：just rollback    发布前撤销本地/远端 v<版本> 标签与未公开的草稿 Release
'''

# 显示所有可用配方及说明（默认配方）
default:
    @just --list

# 兼容 make 习惯：just help 等同于 just
alias help := default

# 打印发布引导标题与流程（私有辅助配方，不作为公开命令展示）
[private]
_release_banner step title:
    @echo
    @echo "PyTeXLogs 发布引导（当前：第 {{ step }} 步 / 共 4 步 —— {{ title }}）"
    @echo "{{ release_guide }}"

# ------------------------------------------------------------------------------
# 开发与质量门禁
# ------------------------------------------------------------------------------

# 运行全量测试（与 CI 一致，回显 DeprecationWarning）
[group('开发')]
test:
    @uv run --locked pytest tests -q -W default

# 只检查代码与 justfile 格式（ruff check + ruff format --check + just --fmt --check）
[group('开发')]
lint:
    @uv run --locked ruff check src tools tests
    @uv run --locked ruff format --check src tools tests
    @just --fmt --check

# 自动格式化 Python 代码与 justfile（ruff format + just --fmt）
[group('开发')]
fmt:
    @uv run --locked ruff format src tools tests
    @just --fmt

# 本地完整校验：lint + test + 编译检查 + CLI 冒烟（与 AGENTS.md / CI 一致）
[group('开发')]
check: lint test
    @uv run --locked python -m compileall -q src/pytexlogs
    @uv run --locked python -m pytexlogs --version
    @uv run --locked pytexlogs --version

# 检查 .github/workflows 与 .github/actions 引用的 action 版本（附加 --apply 升级可升级的 semver 引用）
[group('开发')]
actions *args:
    @uv run --no-project python ./tools/release/check_actions.py {{ args }}

# 启动性能基准：10 次中位数 + 峰值内存（改导入图/CLI 入口后先跑这个）
[group('开发')]
bench:
    @uv run --locked python ./tools/bench_startup.py --runs 10 --memory

# 解析缓存基准：小/中/大三档，判断阈值与缓存写入是否划算
[group('开发')]
bench-cache:
    @uv run --locked python ./tools/bench_parse_cache.py --runs 15

# ignore 规则基准：file/text 预筛、rule 型 hint 匹配与缓存收益
[group('开发')]
bench-ignore:
    @uv run --locked python ./tools/bench_ignore.py --runs 5

# ------------------------------------------------------------------------------
# 构建 / 清理 / 安装
# ------------------------------------------------------------------------------

# 清理后构建 wheel + sdist 分发包
[group('构建')]
whl:
    @uv run --locked python ./tools/make.py whl

# 构建 whl 后强制重装到本地开发环境
[group('构建')]
inswhl:
    @uv run --locked python ./tools/make.py inswhl

# 清理所有构建产物与缓存（dist、build、__pycache__、*.pyc、.pytest_cache、.ruff_cache 等）
[group('构建')]
clean:
    @uv run --locked python ./tools/make.py clean

# ------------------------------------------------------------------------------
# 发布（说明见 docs/release.md；运行 dryrun / upload / rollback 时会自动打印引导）
# ------------------------------------------------------------------------------
# 发布顺序：
#   1) git push origin main    本地 HEAD 必须与 origin/main 一致
#   2) just dryrun             远端演练构建（不发布）
#   3) just upload             交互确认后创建并推送 v<版本> 标签，触发 Release 自动发布并等待结果
#   4) 检查发布结果            GitHub Release 与 PyPI 由 Release.yml 自动发布
# 放弃发布：just rollback      发布前撤销本地/远端标签与草稿 Release

# 发布第 2 步：打印发布引导并触发 GitHub Actions 的 Release 工作流做一次 dry_run：只构建、不发布（附加 --check 只校验，--no-watch 立即返回）
[group('发布')]
[no-exit-message]
dryrun *args: (_release_banner "2" "演练构建 dryrun")
    @echo "本命令只触发远端只构建不发布的演练，不会创建标签或公开发布。"
    @echo "前置条件：工作区干净、HEAD 与 origin/main 一致、GH_TOKEN 或已登录 gh（需 actions:write）。"
    @echo
    @uv run --no-project python ./tools/release/ci_dryrun.py {{ args }}

# 发布第 3 步：显示中文发布引导并交互确认（y/yes 确认，n 或回车取消；--yes 跳过确认），确认后创建并推送 v<版本> 标签，并自动等待 Release 结果（附加 --no-wait 立即返回，--interval <秒> 调整轮询间隔）
[group('发布')]
[no-exit-message]
upload *args: (_release_banner "3" "创建并推送版本标签")
    @uv run --no-project python ./tools/release/upload.py {{ args }}

# 发布兜底：撤销当前版本尚未公开的发布内容（本地标签、远端标签与草稿 Release；附加 --check 只检查，--yes 跳过确认）
[group('发布')]
[no-exit-message]
rollback *args:
    @echo
    @echo "PyTeXLogs 发布清理（仅撤销未公开内容）"
    @echo "会先列出将删除的本地标签、远端标签与 GitHub 草稿 Release 并二次确认；已公开的 Release 会拒绝删除。"
    @echo "不会改动 main 分支提交、Actions 运行记录，也不会撤销 PyPI 上已发布的版本。"
    @echo
    @uv run --no-project python ./tools/release/rollback.py {{ args }}
