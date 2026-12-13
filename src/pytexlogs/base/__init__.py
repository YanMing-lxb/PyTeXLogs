"""横切基础设施层：版本、异常、语言上下文、可选 rich 控制台构造。

本包只依赖标准库与可选的 ``rich``，不 import CLI / 解析器 / 领域模型，
保证 ``import pytexlogs`` 的快速路径不被终端渲染依赖拖累。
"""

from __future__ import annotations
