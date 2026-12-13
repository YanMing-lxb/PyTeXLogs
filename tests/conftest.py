"""PyTeXLogs 测试不允许 import pytexmk。"""

import os
import sys
import tempfile

import pytest

# tests/ 是包（带 ``__init__.py``），pytest 只把仓库根加入 sys.path；
# 测试内部辅助模块（``_entry_helpers`` 等）需要 tests/ 本身可被解析。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

assert "pytexmk" not in sys.modules, "pytexmk must NOT be imported in PyTeXLogs tests"


@pytest.fixture(scope="session", autouse=True)
def _isolated_parse_cache() -> None:
    """把解析缓存重定向到临时目录，避免测试写进用户缓存、也避免跨轮复用脏缓存。"""
    os.environ["PYTEXLOGS_CACHE_DIR"] = tempfile.mkdtemp(prefix="pytexlogs-test-cache-")
    # 测试固件普遍小于 128 KB 的生产阈值；统一放开，保证缓存契约测试覆盖真实写入路径。
    os.environ["PYTEXLOGS_CACHE_MIN_KB"] = "0"


@pytest.fixture(autouse=True)
def _isolate_color_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """颜色环境变量会改变 CLI/argparse 输出，测试默认必须隔离宿主终端。

    需要验证 ``FORCE_COLOR`` / ``NO_COLOR`` 的测试，在用例内部显式设置即可；
    这个 fixture 只负责给其余测试一个确定性的 plain 起点。
    """
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)


class _BlockPyTeXMKFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "pytexmk" or fullname.startswith("pytexmk."):
            raise ImportError(f"PyTeXLogs tests MUST NOT import pytexmk (violation: {fullname}).")


sys.meta_path.insert(0, _BlockPyTeXMKFinder())
