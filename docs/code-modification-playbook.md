# PyTeXLogs 代码修改手册

> 来源：PyTeXMK / PyTeXLogs 多轮重构、0.6.1 发布、Python 3.15 迁移与纯风格清理。
> 整体重构的目标分层、删除清单与分阶段验收见 [`refactor-plan.md`](./refactor-plan.md)；
> 本手册只记录日常维护约定。
> 适用：后续维护者与编码代理。PyTeXLogs 是**可独立复制使用的第三方库**，改代码时
> 首先考虑“作为顶级包还能不能工作”，而不是“在 PyTeXMK 里能不能跑”。

## 0. 一句话原则

**先证据，后改动；公共 API 与解析结果优先稳定；行为修复、API 迁移、风格清理分开做。**

## 1. 架构红线（不要破坏）

来自 `src/pytexlogs/__init__.py` 的现有约定：

- 本包必须能作为**顶级包** `import pytexlogs` 独立工作。
- **禁止**跳到父包的双点相对 import；禁止 import 上层调用方包的
  `language` / `version` / `config` 等主包模块。
- 外部依赖只能通过 `run_pipeline` 的可空参数注入（默认纯英文 / `unknown`）。
- 所有外部使用必须走 `__all__` 中的公共 API；不要新建 `log_parser.py` 之类的薄转发文件。
- `rich` 只是可选增强（`pytexlogs[rich]`），不能变成硬依赖；终端渲染必须在
  `ImportError` 时可降级。

### 包内分层（`src/pytexlogs/`）

- `base/`：横切基础设施，纯类型层，不 import rich / 终端；`errors.py`（`PyTeXLogsError`
  业务异常基类）、`version.py`、`i18n.py`（语言上下文）、`console.py`（可选 console 构造）。
- `config/`：`model.py`（`Config` / `IgnoreSpec` / `ConfigError`）、`schema.py`（纯
  校验，只收集错误不打印）、`loader.py`（发现/加载）。
- `core/`：领域模型、hints、缓存（`cache.py`，旧 `parse_cache.py`）、引用跟踪
  （`refs.py`，旧 `reftracker.py`）、engine、报告、状态存储等。
- `parsers/`：内置 parser 与抽象基类。
- `display/`：渲染模型 / 纯渲染器 / sink / 文案翻译 / 诊断 notice。
- `exporters/`：唯一 JSON 出口 `json.py`（`full` / `issue` 两视图）。
- `cli/`：薄引导（`bootstrap.py`）、参数（`args.py`）、视图（`views.py`）、路由（`main.py`）、管线适配（`_pipeline.py` / `_summary.py` / `_adapters.py`）与 `commands/`（`check` / `summary` / `export` / `explain` / `diff`）。
- 条目/容器数据类 `slots=True`；配置/计划值对象 `frozen=True, slots=True`。

### 显示层分层（`display/`）

- `model.py`：`RenderLine` / `RenderSummary` / `LineKind` 纯数据结构，不 import rich、不打印。
- `renderer.py`：`render_summary` 纯渲染器，分组、折行、截断、配色标记全部算成
  `RenderLine`；不打印、不持有控制台、不存全局状态。
- `sinks.py`：`ConsoleSink` / `PlainSink` / `LoggerSink` 与 `ColorPolicy`、
  `build_default_console`；控制台由调用方注入或按策略当场创建，禁止模块级全局缓存。
- `printer.py`：薄封装，只做「渲染 + 选 sink」；`format_summary_plain/markup` 转字符串。
- `formatter.py`：翻译表、宽度/缩进常量、色板常量与纯测量函数；等级元数据不在此持有，
  统一来自 `core/level_meta.py`。

## 2. 每次动手前的固定流程

1. 读 `src/pytexlogs/__init__.py` 的架构注释和 `__all__`，确认改动是否在公共契约内。
2. 读相关 parser / state / exporter 的测试与 fixtures；解析类改动先确认样本日志期望。
3. 建基线：`ruff` 与测试先跑一遍，记录通过数。
4. 划边界：本次是行为修复、公共 API 变更、parser 输出变更，还是纯风格。
5. 最小改动，优先保留旧字段、旧别名与旧导出格式。
6. 定向测试通过后再跑全量；涉及打包时再装 wheel 做独立导入验证。

最近一次本地全量基线（2026-12-13，0.6.7 收口批次；以实际输出为准）：

```text
pytest: 1337 passed, 7 skipped（Windows 3.15.2；Linux 3.14 验证同数）
ruff check: All checks passed
ruff format --check: 全部已格式化
```

> 测试数量会随回归用例增长，不要把这里的数字当成永久契约；以最近一次 CI 或
> 本地 `uv run pytest tests -q` 的输出为准，并在 `CHANGELOG.md` 标注采集日期。

## 3. 公共 API 稳定性

优先保持这些入口的行为与签名：

- 解析：`parse_log_file`、`parse_log_text`、`parse_auxdir`
- 流水线：`run_pipeline`、`run_persisted_report`、`LogParserManager`、`LogParserRegistry`
- 状态：`ProjectStateStore`（`PROJECT_STATE_FILENAME`、`SCHEMA_VERSION`）
- 提示：`hint_for_text`、`hint_for_entry`、`detect_missing_package`
- 配置：`load_config`、`find_config_file`、`config_fingerprint`、`Config`、`ConfigError`、`IgnoreSpec`
- 导出：`to_json`
- 报告：`load_report`、`write_report`、`report_to_issues`
- 展示：`render_summary`、`print_summary`、`format_summary_plain/markup/ansi`、`format_footer`、`format_diagnostic_notice`、`render_diagnostic_notice`、`set_summary_language`

改动 `__all__` 或别名时，至少跑：

```text
tests/test_api_aliases.py
tests/test_standalone_import.py
tests/test_easy_api.py
tests/test_export_formats.py
```

不要为了“统一命名”删除旧别名；需要弃用时先保留别名并写迁移说明。唯一例外是
0.6.7 这次已批准的 breaking 收敛（旧报告模型、旧命令、旧别名按 CHANGELOG 删除），
不再补兼容层；后续版本恢复“先弃用、后删除”的节奏。

### 新增公共名字的登记纪律

新增一个对外公共名字（函数 / 类 / 异常 / 常量）时，必须同时补齐下面三处，否则
惰性导出会抛 ``AttributeError``、类型检查器与 IDE 补全看不到：

1. 顶层 `src/pytexlogs/__init__.py` 的 ``__all__``；
2. 同文件 ``_LAZY`` 映射（名字 → 子模块路径）；
3. 同文件 ``TYPE_CHECKING`` 块里的类型导入。

若名字由子包 `display/`（或其它子包）再导出，还要同步该子包自身的
`__init__.py` import 与 `__all__`。新增后跑 `tests/test_api_aliases.py` 与
`tests/test_065_lazy_display.py` 复核；异常类型（如 `ParseError`）与普通函数
走同一套登记流程。

### 公共 API 与内部实现分层

- 进入 `__all__` 的只放跨版本稳定入口：报告视图访问器（`entries_by_level` /
  `sorted_entries` / `grouped_by_tool` / `iter_entries`）、`report_to_issues`、
  `Config` 归一出口（`ignore_specs` / `pipeline_kwargs` / `unsupported_fields`）、
  元数据派生访问器、诊断提示构造函数与等级语义常量。
- `PipelineOptions`、`_ParseStageResult`、`_run_pipeline_impl`、各模块下划线前缀
  私有函数、sink 内部构造与缓存 memo 等保持为内部实现：不进顶层 `__all__`，也不写
  进 README API 索引；确需复用的能力优先提升为稳定公共入口，而不是把内部细节抄出去。
- 注入 `console` 时颜色策略由调用方 console 决定；库内不为它套用
  `NO_COLOR` / `FORCE_COLOR` / TTY 探测，也不持有模块级全局 console。

## 4. Parser 与解析结果

- 每个 parser 的字段、等级映射、去重规则、错误/警告分类都属于**可观察输出**；改之前先看
  `tests/fixtures` 与对应 `test_log_parsers.py` / `test_parser_miktex_formats.py`。
- 新增 parser 优先走 `LogParserRegistry` + Entry Point，不要在 CLI 里加分支。
- 解析结果变化必须补 fixture 或最小样本测试；不要只改正则就宣称完成。
- `sniff_*` / `plan_default_steps` 是“日志类型嗅探”入口，改动要保持默认步骤顺序。
- 错误等级语义由 `LogLevel` / `level_from_value` 统一，不要在单个 parser 里另造等级。

## 5. `ProjectStateStore` 与命名空间

- 状态文件由 `ProjectStateStore` 统一读写；**上层调用方不要自己碰 JSON**。
- 命名空间隔离：库自己的 `pytexlogs` 段与调用方命名空间各写各的键，不要互相覆盖。
- 写操作要经过 `update_namespace` / `update_section` / `replace_namespace`，保留锁与原子写。
- 不要改成“先读后直接覆盖整个文件”；并发下会丢另一个命名空间的键。
- 删除命名空间要明确语义：清理调用方自己的段时必须保留库的 `pytexlogs.refs` 段。

## 6. CLI、导出与国际化

- CLI 退出码、报告 JSON 字段（`level/file/line/text/rule_id` 与 pipeline 元数据）都是
  外部契约；改格式先补 `test_cli_report_pipeline.py`、`test_export_formats.py`。
- JSON / 落盘路径失败路径也要有可解析载荷；不要让未捕获异常把 stdout 变成空。
- 国际化走现有 `lang` / `set_summary_language` 机制；英文默认回退不能破坏。
- 不引入联网检查更新；CLI 默认不发起网络请求。

## 7. Python 3.15 与风格

与 PyTeXMK 共用同一套判定：

- `ruff check --select UP` 通过 ≠ 全部现代化；PEP 758 需单独扫描无 `as` 的元组异常处理器。
- `except A, B as e` 在 3.15.2 仍非法；带 `as` 的处理器保留括号。
- `Path.copy` / `Path.move` / `Path.walk`、`hashlib.file_digest`、`StrEnum`、`typing.Self`、
  `tomllib` 按实际场景采用；`Path.info` 因缓存语义否决；`uuid7` 无场景不引入。
- `Path.replace` / `Path.open` / `Path()` 替换前确认异常类型、路径相对性与调用点类型。
- `contextlib.suppress` 只能替换**相同异常类型**的 `try/except/pass`；不要顺手扩大捕获范围。
- `extend` / 列表推导替换 `append` 循环时，必须保持元素顺序、过滤条件与求值副作用。

### 正则编译纪律

- 解析器 / hints 的固定正则一律在**模块级** `re.compile` 成常量，禁止在方法或热循环内
  每次调用重编译。
- 只有“每条用户配置规则一个”的正则（ignore spec、配置文件文本模式）在构造/校验时按需编译，
  保留现状；不要把这类正则提到模块级。
- hints 原始匹配结果由 `_hint_for_text_raw` 经 `@lru_cache` 缓存，缓存键含 `tool_name`；
  改动匹配器时不要让返回的 `Hint` 携带每次调用都变的可变状态。
- `Path.symlink_to` 的方向是 `link.symlink_to(target)`；测试在 Windows 上可能因权限跳过。

## 8. 验证命令

```bash
# 在 PyTeXLogs 根目录
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest tests -v

# 打包与独立安装验证
just whl
uv pip install --force-reinstall dist/*.whl
pytexlogs --version
```

如果没有 `uv`/`just`，可用项目 venv 的 Python 直接跑：

```powershell
# Windows venv 布局
& .\.venv\Scripts\python.exe -m pytest -q tests

# POSIX venv 布局
.venv/bin/python -m pytest -q tests
```

（先看实际目录，不要假定 `.venv` 一定是 `Scripts\python.exe` 还是 `bin/python`。）

涉及打包/独立导入时，必须验证：

1. wheel 能安装；
2. `import pytexlogs` 不依赖 PyTeXMK；
3. `pytexlogs --version` 与一个最小 `parse_log_file` 调用正常；
4. 没有把 `rich` 变成必需依赖。

## 9. 文档同步

- 公共 API、退出码、报告 JSON 字段变化：更新 `README.md` / `README.en.md` 与 `CHANGELOG.md`。
- 架构红线、parser 扩展方式、状态命名空间：更新本手册或新增 `docs/` 说明。
- 历史结论被后续轮次推翻时，加“后续状态”注记，不要留下与源码矛盾的旧结论。

## 10. 禁止事项

- 禁止 `from ..` 跳出子包、禁止 import 上层调用方主包模块。
- 除 0.6.7 这类已批准的一次性 breaking 收敛外，禁止删除公共 API/别名而不保留迁移期兼容。
- 禁止绕过 `ProjectStateStore` 直接写状态 JSON。
- 禁止把 `rich` 从可选依赖提升为硬依赖。
- 不在 `pyproject.toml`、脚本或环境变量中配置第三方镜像索引；依赖解析走官方 PyPI，锁文件来源须与配置一致。
- 不联网、不修改系统环境变量；不提交、不改用户文件，除非用户明确要求。
- 不用“改断言/改 fixture 期望”来掩盖解析行为回归；先确认是代码错还是样本错。
