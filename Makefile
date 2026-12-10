# ==============================================================================
# PyTeXLogs Makefile - 项目构建与开发自动化脚本
# ==============================================================================
# 使用方法：make <目标>
# 示例：
#   make test    - 运行 pytest 测试套件
#   make lint    - 运行 ruff 代码风格检查
#   make whl     - 先清理再构建 wheel + sdist 分发包
#   make help    - 显示所有可用目标及说明
# ==============================================================================

# 默认目标：显示帮助
.DEFAULT_GOAL := help

# Windows 下使用 cmd 作为 shell（确保 echo 等内置命令可用）
ifeq ($(OS),Windows_NT)
SHELL := cmd.exe
endif

# ------------------------------------------------------------------------------
# 帮助信息
# ------------------------------------------------------------------------------
help:
	@echo PyTeXLogs - Available targets:
	@echo   help     Show this help message
	@echo   test     Run pytest test suite (uv run pytest tests -v)
	@echo   lint     Run ruff check + format check (src tests)
	@echo   bench    Run startup benchmark (uv run python ./tools/bench_startup.py)
	@echo   bench-cache  Run parse-cache benchmark (uv run python ./tools/bench_parse_cache.py)
	@echo   bench-ignore Run ignore filter benchmark (uv run python ./tools/bench_ignore.py)
	@echo   whl      Clean then build Python distribution (wheel + sdist)
	@echo   inswhl   Build whl then force-reinstall locally (pip install --force-reinstall)
	@echo   clean    Remove all build artifacts (dist, build, __pycache__, *.pyc, .pytest_cache)
	@echo   upload   Create and push git tag for release (PyPI publishing via CI Release.yml)

# ------------------------------------------------------------------------------
# 开发相关目标
# ------------------------------------------------------------------------------

test:
	uv run pytest tests -v

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

# 启动性能基准：10 次中位数 + 峰值内存，改导入图/CLI 入口后先跑这个
bench:
	@uv run python ./tools/bench_startup.py --runs 10 --memory

# 解析缓存基准：小/中/大三档，判断阈值与缓存写入是否划算
bench-cache:
	@uv run python ./tools/bench_parse_cache.py --runs 15

# ignore 规则基准：file/text 预筛、rule 型 hint 匹配与缓存收益
bench-ignore:
	@uv run python ./tools/bench_ignore.py --runs 5

# ------------------------------------------------------------------------------
# 构建 / 清理 / 安装 / 发布（全部委托给 ./tools/make.py，与 PyTeXMK UX 对齐）
# ------------------------------------------------------------------------------

whl:
	@uv run python ./tools/make.py whl

inswhl:
	@uv run python ./tools/make.py inswhl

clean:
	@uv run python ./tools/make.py clean

upload:
	@uv run python ./tools/make.py upload
