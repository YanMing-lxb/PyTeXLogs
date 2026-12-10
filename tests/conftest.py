"""PyTeXLogs 测试不允许 import pytexmk。"""

import os
import sys
import tempfile

import pytest

assert "pytexmk" not in sys.modules, "pytexmk must NOT be imported in PyTeXLogs tests"


@pytest.fixture(scope="session", autouse=True)
def _isolated_parse_cache() -> None:
    """把解析缓存重定向到临时目录，避免测试写进用户缓存、也避免跨轮复用脏缓存。"""
    os.environ["PYTEXLOGS_CACHE_DIR"] = tempfile.mkdtemp(prefix="pytexlogs-test-cache-")
    # 测试固件普遍小于 128 KB 的生产阈值；统一放开，保证缓存契约测试覆盖真实写入路径。
    os.environ["PYTEXLOGS_CACHE_MIN_KB"] = "0"


class _BlockPyTeXMKFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "pytexmk" or fullname.startswith("pytexmk."):
            raise ImportError(f"PyTeXLogs tests MUST NOT import pytexmk (violation: {fullname}).")


sys.meta_path.insert(0, _BlockPyTeXMKFinder())
