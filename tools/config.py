"""开发/打包脚本共用的路径常量（仅被 tools/make.py 消费）。"""

from pathlib import Path

PROJECT_NAME = "pytexlogs"
ROOT_DIR = Path(__file__).parent.parent
SRC_DIR = ROOT_DIR / "src" / "pytexlogs"

__all__ = ["PROJECT_NAME", "ROOT_DIR", "SRC_DIR"]
