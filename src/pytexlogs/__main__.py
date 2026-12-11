"""``python -m pytexlogs`` 入口。

复用 ``_entry`` 而不是直接调用 ``cli.main``：``--version`` 的快速路径（不导入 CLI）
和 PEP 810 惰性导入都只在 ``_entry`` 里配置。
"""

from __future__ import annotations

from ._entry import main

if __name__ == "__main__":
    raise SystemExit(main())
