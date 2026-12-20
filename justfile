# ==============================================================================
# PyTeXLogs justfile - 项目构建与开发自动化脚本
# ==============================================================================
# 使用方法：just <配方>
# 示例：
#   just test         - 运行 pytest 测试套件
#   just lint         - 运行 ruff 代码检查 + 格式校验
#   just whl          - 先清理再构建 wheel + sdist 分发包
#   just              - 列出所有可用配方及说明
# ==============================================================================

# 列出所有可用配方及说明
default:
    @just --list

# 运行 pytest 测试套件（uv run pytest tests -v）
test:
    uv run pytest tests -v

# 运行 ruff check + format check（src tests）
lint:
    uv run ruff check src tests
    uv run ruff format --check src tests

# 启动性能基准：10 次中位数 + 峰值内存（改导入图/CLI 入口后先跑这个）
bench:
    @uv run python ./tools/bench_startup.py --runs 10 --memory

# 解析缓存基准：小/中/大三档，判断阈值与缓存写入是否划算
bench-cache:
    @uv run python ./tools/bench_parse_cache.py --runs 15

# ignore 规则基准：file/text 预筛、rule 型 hint 匹配与缓存收益
bench-ignore:
    @uv run python ./tools/bench_ignore.py --runs 5

# ------------------------------------------------------------------------------
# 构建 / 清理 / 安装 / 发布（全部委托给 ./tools/make.py）
# ------------------------------------------------------------------------------

# 清理后构建 wheel + sdist 分发包
whl:
    @uv run python ./tools/make.py whl

# 构建 whl 后强制重装到本地开发环境
inswhl:
    @uv run python ./tools/make.py inswhl

# 清理所有构建产物与缓存（dist、build、__pycache__、*.pyc、.pytest_cache 等）
clean:
    @uv run python ./tools/make.py clean

# 创建并推送 git tag，触发 CI Release.yml 发布
upload:
    @uv run python ./tools/make.py upload