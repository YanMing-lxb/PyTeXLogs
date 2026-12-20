# Changelog

## Unreleased

### 🐛 修复

- 🧷 **CR-only 日志不再被合并成一行**：`LatexLogParser` 与 `GlossariesParser` 的
  归一化从删除单独 `\r` 改为把它转成 `\n`。此前 `LaTeX Warning: first.\rLaTeX
  Warning: second.\r` 会被解析成一条 warning；现在保留两行边界，`raw_text` 也统一为
  LF。
- 🧪 新增 CR-only 回归：`parse_log_text`、`parse_file` 与 Glossaries 文件读取三条
  路径都断言行边界与 `raw_text`。

### 🛠️ CI & 构建

- 🧩 **发布工作流拆分与加固**：`Release.yml` 作为唯一发布入口，构建 job 抽为可复用工作流
  `build-package.yml`；新增 `release-gate`（校验标签与 `version.py` 一致，并在干净虚拟环境
  安装 wheel 验证 `import pytexlogs` 与 CLI）；`CI.yml` 改为 Ubuntu + Windows 双平台矩阵、
  Windows UTF-8 复合 action、锁文件镜像守卫、分发包冒烟与 `actionlint` 工作流检查。
- 🚀 **发布脚本与 `justfile` 对齐**：新增仅用标准库的 `tools/release/` 脚本
  （`ci_dryrun.py`、`upload.py`、`rollback.py`、`check_actions.py`、`changelog_notes.py`），
  支持 `just dryrun` / `just upload`（交互确认、前置检查、推标签后自动等待结果）/
  `just rollback`（仅撤销未公开内容）/ `just actions`，每条发布命令结束都会给出下一步指引。
- 🧹 **`just clean` 补全缓存清理**：修正 `.ruff_cache` 未清理的问题，并补充 `.mypy_cache`、
  `htmlcov`、`coverage.xml` 与 `*.egg-info`。

### 🧪 测试

- 📸 **真实 LaTeX 语料矩阵**：新增 6 个 TeX Live 2022/dev/Debian + Linux 真实日志
  （pdflatex normal / `-file-line-error` / `-interaction=nonstopmode` / no-output /
  fatal，xelatex 缺字形），并与既有 MiKTeX 样本合并为 11 个 manifest case。
- 🧭 **manifest + golden 快照**：`tests/fixtures/latex_corpus/manifest.json` 记录
  引擎、发行版、平台、编译命令、脱敏说明与 SHA256；golden 只锁 error/warning
  条目，避免 info 文案漂移。
- 🛠️ **维护脚本**：新增 `tools/latex_corpus_manifest.py`，支持 `--update-sha`、
  `--update-golden`、`--check`、`--matrix`。

## v0.6.7 - 2026-12-13

> 💥 **破坏性变更版本**：报告 schema 升至 **4**、模型收敛为单一 `LogEntry`，删除
> CSV / SARIF 导出、四类附属命令与多组旧接口；下游依赖请钉到 `pytexlogs>=0.6.7`。
> 🏗️ 代码按 `base / config / core / parsers / display / exporters / cli` 分层重组，
> 并去掉库对上层调用方工具的品牌耦合。
> ✅ 验证：Windows（3.15.2）与 Linux 双平台 **1337 passed, 7 skipped**，
> 覆盖率 **92%**，`ruff check` / `ruff format --check` 全绿。

### 💥 破坏性变更

- 🧾 **报告 schema 升至 4，旧格式拒绝回读**：`REPORT_SCHEMA_VERSION = 4`；缺
  `schema_version`、版本过旧、顶层非对象、缺少 `tool_results`，或
  `export --format json` 的列表形状，一律抛 `ParseError`，不写迁移层；仅“高于当前
  版本”给警告。
- 🗑️ **砍掉 CSV / SARIF 导出**：`to_csv`、`to_sarif`、`--format csv|sarif`、SARIF
  rule-style 参数与对应 exporter 全部移除；结构化导出只保留 JSON（`to_json`）。
- 🗑️ **砍掉附属命令**：删除 `cache info/clear`、`doctor`、`completion`、`demo`
  子命令与库内演示入口。
- 🗑️ **砍掉编辑器跳转**：删除 `format_editor_jumps` / `log_editor_jumps` 与
  `--open` / `--editor` 整条链路。
- 🧱 **单一 `LogEntry` 模型**：移除旧报告层条目模型及公共双向转换；`ToolResultReport`
  的 `_from_parsed_log` / `_from_tool_result` 仅作为管线内部私有折叠保留，
  `to_parsed_log(entries=...)` 仍公开；条目容器统一持有 `LogEntry`，报告视图
  （`sorted_entries` / `entries_by_level` / `grouped_by_tool` / `iter_entries`）
  产出的元素均为 `LogEntry`。
- 🏷️ **去调用方品牌耦合**：状态文件 `PROJECT_STATE_FILENAME` 由
  `.pytexmk_refcache.json` 改为 `.pytexlogs-state.json`（旧文件不自动迁移、不删除）；
  未显式传 `report_path` 时，默认报告由 `{jobname}.pytexmk-report.json` 改为
  `{jobname}.pytexlogs-report.json`；库自身版本仍写在报告 JSON 的
  `pytexlogs_version`，不再借用调用方版本位。
- 🔁 **`print_summary` 返回值改为 `RenderSummary`**：不再返回拼接后的字符串；纯文本用
  `format_summary_plain(summary)`，markup 源串用 `format_summary_markup(summary)`。
- 🚪 **删除旧入口**：`show_log_entries`、`print_report_summary` 不再提供；任意受支持的
  记录类型（`ParsedLog` / `ToolResultReport` / `ToolResult` / `LogEntry` 或列表）统一走
  `render_summary` / `print_summary`。
- 🖥️ **控制台不再持有模块级全局**：只能由调用方注入，或由 `build_default_console`
  按策略当场创建；不再保留任何模块级控制台属性或 setter。
- 🔤 **版本字段更名 `caller_version`**：管线 / 报告元数据的 `pytexmk_version` 更名为
  `caller_version`，未注入时默认 `"unknown"`；旧 JSON 残留的 `pytexmk_version` 键进入
  `custom_fields`，不做读取兼容层。
- 🧩 **删除调用方专用状态 helper**：`ProjectStateStore.get_build()` /
  `update_build(...)` / `clear()` 移除；改用通用 `get_namespace(name)` /
  `update_namespace(name, **kwargs)` / `update_section(namespace, section, **kwargs)` /
  `remove_namespace(name)`。
- 🛠️ **删除引擎 `project_config` 兼容通道**：`run_pipeline(project_config=...)` 形参与
  `_project_config_values()` 整体移除；配置规则改由 `load_config()` 经
  `Config.pipeline_kwargs()` 折成 `ignore_specs` 等显式入参传入。
- 📌 **消费方依赖下限**：依赖 `report_to_issues` / `iter_entries` / `sorted_entries`
  等新接口的下游应把下限钉到 `pytexlogs>=0.6.7`；0.6.6 的 PyPI wheel 不含这些接口。
  PyTeXMK 一侧的依赖下限抬升作为发版后的独立 follow-up。

### 🏗️ 架构重构

- 🗂️ **分层重组**：新增 `base/`（异常基类、版本、语言上下文、可选 console 构造）；
  `config/` 拆为 `model` / `schema` / `loader`；`core/` 模块归位（`parse_cache.py` →
  `cache.py`、`reftracker.py` → `refs.py`、顶层 `hints.py` → `core/hints.py`）；
  `exporters/json.py` 成为唯一 JSON 出口（`full` / `issue` 两视图）。
- 📦 **模块迁移**：版本模块迁至 `base/version.py`；`__version__` 顶层公共名不变。
  直接导入旧深路径的代码（如 `pytexlogs.core.parse_cache`）需要同步更新。
- 🧠 **领域逻辑提升到 core**：`core/report` 提供 `entry_key` /
  `filter_against_baseline` / `assemble_report`；新增 `core/budget.py`
  （`evaluate_budget` + 冻结小数据类 `BudgetViolation`：纯函数只评估超限，不打印、
  不返回退出码，规格非法抛 `ValueError`）与 `core/paths.py`（目录扫描与 jobname /
  主文件 / auxdir 推导纯函数）；`core/fls` 新增 `collect_fls_missing` 汇总各报告
  `.fls` 的缺失 INPUT / OUTPUT。
- 🔪 **CLI 按命令拆分**：`cli/commands/` 下 `check` / `summary` / `export` /
  `explain` / `diff` 各自暴露 `run(args, lang)`；共享「收集 → 基线 → ignore →
  severity」管线落在 `cli/_pipeline.py`，文本 / JSON 渲染落在 `cli/_summary.py`，
  argv 与配置优先级、退出码判定落在 `cli/_adapters.py`；`main.py` 只负责引导、
  配置回填与路由兜底。
- 🧪 **测试改打 core seam**：移除对 `cli.main` 下划线私有符号的导入，以及
  `sys.modules["pytexlogs.cli.main"].<私有名>` 模块补丁；预算 / 统计 / 基线键 /
  路径发现改为直接断言 core 领域结果。
- 🚫 **core 不再反向依赖 display**：`run_pipeline` 新增可选 `summary_renderer`
  回调，core 只把摘要数据 / 配置封装为 `SummaryRenderRequest` 传给回调，不再惰性
  `import display.printer`；未注入回调时不渲染、`render_ms` 保持 0。
  `print_terminal` 保留为旧调用兼容形参，是否真正出摘要取决于是否注入回调。
- 🧹 **内部清理**：`cli.main` 直引 `bootstrap.configure_logging`（移除私有别名）；
  commands 下指向 core 的三点相对导入改为绝对路径；多异常捕获统一加括号；
  CI 门禁退出码只留在 `check`，`summary` / `export` 恒返回 0。
- 📚 **文档同步**：README / README.en / api-guide / playbook 中的旧文件名、旧字段名与
  旧优先级链表述更新；过期规划文档（refactor-plan、ownership-boundary、性能基线
  记录）加注后续状态，不再与源码矛盾。

### ✨ 新增公共 API

- 🎨 `render_summary(records, ...) -> RenderSummary`：纯渲染器，分组、折行、截断、
  配色标记全部算成 `RenderLine`，不打印、不碰控制台。
- 🧱 `RenderSummary` / `RenderLine` / `LineKind`：渲染模型数据结构
  （`LineKind.NOTICE` 用于诊断不完整 / 不可用提示行）。
- 🖥️ `ColorPolicy`（`AUTO` / `ALWAYS` / `NEVER`）、`build_default_console(policy, ...)`、
  `ConsoleSink` / `PlainSink` / `LoggerSink`：输出终端适配器。
- 🖨️ `format_summary_plain(summary)` / `format_summary_markup(summary)`。
- 🚨 `ParseError`（`ValueError` 子类）：解析 / 反序列化阶段的预期内失败（基线 / 报告
  结构非法等）；既有 `except ValueError` 调用方无需改动，编程错误仍为 `TypeError`。
- 🌈 `format_summary_ansi(summary, *, color=True, console=None)`：把摘要拼成带 ANSI
  转义色的字符串；`color=False` 或 rich 不可用时退回纯文本；注入 `console` 时行直接
  交由该 console 输出，颜色策略由调用方 console 决定，库不再套用
  `NO_COLOR` / `FORCE_COLOR` / TTY 探测，返回空串。
- 🏷️ **等级语义常量**：`LEVEL_ORDER`（与 `LogLevel` severity 顺序一致：
  ERROR → WARNING → INFO → TYPESET → FONT → GRAPHIC → PAGE）、`LEVEL_NAME`、
  `LEVEL_LABEL`（短标签，如 `error → 错误`）；`LevelMeta` 新增 `short_label` 与可选
  `theme_key`（`error` / `warning` / `info` 对应外部 Theme 键，其余为 `None`，
  内置色值保留为回退）。
- 📊 **报告条目标准视图**：`ToolResultReport.entries_by_level()` /
  `sorted_entries()`；`ParsedPipelineReport.grouped_by_tool()` /
  `parsed_logs(entries=None)`（按工具还原 `ParsedLog` 列表，传子集条目时按所属工具
  归属过滤）/ `iter_entries()`（产出 `(ToolResultReport, LogEntry)`）/
  `iter_sorted_entries()`（排序且保留工具上下文）/ `sorted_entries()` /
  `entries_by_level()`；`severity_totals` 只读派生属性跨类别合计各等级与 `total`，
  不写入 JSON 序列化。
- 🗃️ **状态存储段直读**：`ProjectStateStore.get_section(namespace, section)`，与
  `update_section` 对称的只读入口，段缺失或类型异常返回空字典。
- 📝 **编排型写报告入口**：`run_persisted_report(..., write_report_file=None,
  preserve_on_unavailable=True)` 先解析再按日志可用性决定是否落盘；不可用且保留旧
  报告时不落盘、旧文件原样保留，可用时原子写盘、失败留旧文件。底层
  `run_pipeline` / `write_report` 原语保持不变，`report_write.ok` 仍是唯一成功判据。
- 🔍 **issue 序列化**：`entry_to_dict(entry, view="issue")`（固定
  `level/file/line/text/rule_id`，文本单行归一，`rule_id` 为空省略键）；
  `report_to_issues(obj, *, max_entries=None, min_level=None)` 接受
  `ParsedPipelineReport` / `ToolResultReport` / `ToolResult` / `ParsedLog` /
  `LogEntry` 或列表，排序后截断，`min_level` 复用 severity 口径。
- ⚙️ **配置归一与发现**：`Config.ignore_specs`（= `ignore` 别名）、
  `Config.pipeline_kwargs()`（把 `ignore/lang/width/max_entries` 映射为 pipeline
  入参，未配置键不写入）、`Config.unsupported_fields()`；`find_config_file(cwd=None)`
  按父目录链发现配置文件（遇 `.git` 停止，排除无 `[tool.pytexlogs]` 的
  `pyproject.toml`）；`config_fingerprint(path)` 返回纯 stat 指纹
  `(路径, st_mtime_ns, st_size)`，缺失 / `None` / stat 失败返回 `("", 0, 0)`，
  缓存表与失效生命周期由调用方持有。
- 🧭 **元数据派生访问器**：`PipelineMeta.is_available` / `is_complete` /
  `parse_failure_steps()` / `parse_failures_text()`；`ParseFailure.short_text()`；
  `ParsedPipelineReport.is_available` / `is_complete` 直通委托。
- 💬 **诊断提示同源构造**：`format_diagnostic_notice(report, *, language=None)` 与
  `render_diagnostic_notice(...) -> list[RenderLine]`；日志不可用 / 不完整、解析失败
  步骤、构建结局提示由库统一生成，中英双语。
- ⚡ **进程内缓存 memo**：磁盘缓存之外加一层进程内 FIFO memo（上限 256 条，core
  内部使用，不进顶层公共 API），随 `PYTEXLOGS_NO_CACHE=1` 一并关闭；`clear_cache()`
  同时清空。
- 📄 `REPORT_FILENAME_TEMPLATE`（`core.models`）：默认报告文件名模板
  `{jobname}.pytexlogs-report.json`，与 `PROJECT_STATE_FILENAME` 一样单点定义；
  调用方拼默认报告路径时复用该常量，不各自写死文件名。

### 🐛 修复

- 🧵 **LaTeX 文件栈归因**：`))` 连续闭合行、以及 `luaotfload ... .luc.gz)` 这类
  “路径文本后跟闭合括号”现在会正确弹栈；真实 MiKTeX 日志里的 `fontspec` 错误与
  biblatex 首遍警告重新归属 `main.tex`，不再误标到 `article.cls` / `expl3.sty`。
- 🏷️ **Nomencl style error 等级**：`nomencl.ist` 的 `Unknown specifier lethead_*`
  与 Makeindex 共用同一降级规则，按 WARNING 报告；`check` 不再把成功生成目录的
  构建判成 ERROR。
- 🔤 **8-bit 日志编码**：GB18030 解码结果若出现“ASCII 字母夹汉字”，视为把
  `Bj\xf6rk` / `Eri\xb3en` 误判为中文，回退 Latin-1；新增 `encoding=` 参数与
  `PYTEXLOGS_ENCODING` 环境变量强制指定编码。
- 🧾 **页面标记污染**：shipout 页面标记 `[1]` / `[]` / `[1{...pdftex.map}]` 不再拼进
  上一条 warning / info 的 `text`。
- ⚙️ **损坏的 `pyproject.toml`**：声明了 `[tool.pytexlogs]` 但 TOML 语法错误时抛
  `ConfigError`，不再静默退回默认配置；没有该段的损坏文件仍按无关文件忽略。
- 🌍 **跨平台路径归属**：新增 `is_absolute_any()`，同时识别 POSIX 与 Windows 两种
  绝对路径。Windows 构建产出的日志 / `.blg` / `.fls` 在 Linux、macOS 上解析时，
  `C:/Users/...` 不再被拼到本地 auxdir 前变成 `/aux/C:/Users/...`；反向（POSIX
  路径在 Windows 上解析）同样保持原样。相对路径的 auxdir 锚定行为不变。

### ♻️ 健壮性、效率与终端体验

- 🧪 **解析器覆盖**：10 个 parser 补空串 / 纯空白 / 乱码字节样本与深花括号、超长
  重复行回溯压力用例；空样本返回合法空结构，不抛未捕获异常。
- 🚨 **类型化异常**：基线形状非法（缺 `tool_results` / `results`、`results` 非数组、
  数组项非对象）由裸 `ValueError` 归为 `ParseError`；CLI 退出码与 `ParseFailure`
  汇总结构不变。
- ⚡ **效率**：解析缓存改为进程内记账阈值淘汰（达文件数 / 字节上限才真实扫描 stat）；
  jobname `.tex` 候选 `main.tex` 优先；hints 原始匹配结果按 `tool_name` 维度 LRU 缓存。
- 🪵 **降级留痕**：缓存 / 报告 / rich 探测 / shlex 分词 / bcf 解析等可选路径失败补
  debug 日志，不再静默吞掉。
- 🎨 **终端色板**：基础 ANSI 命名色（red / yellow / blue / cyan / green / dim），等级
  符号 `[E]/[W]/[I]/...` 与 `+--`、`↳`、`·`、`-->` 版式不变；纯文本 PlainSink 与
  JSON、`--output` 落盘路径仍零 ANSI。

### 🧹 内部收敛

- 🏷️ 等级展示元数据（标题、短标签、符号、标题色、logger 等级、色板、主题键）集中到
  `core/level_meta.py`，formatter 只消费；新增等级只改一处。
- 🧩 单一 `LogEntry` 模型下，`fill_report_rule_ids` 统一在 models.py 回填条目
  `rule_id`，engine 不再重复条目转换与 `rule_id` 回退。
- 🖥️ CLI 文本摘要改为 renderer + sink 分派，移除私有控制台接管段；非 text 格式与
  落盘路径仍零 ANSI。
- 📦 配置归一、报告视图、issue 序列化、元数据派生与诊断提示均收口到库侧；
  `PipelineOptions`、`_ParseStageResult`、`_run_pipeline_impl` 及 `sinks` 内部构造
  保持内部实现，不进顶层公共 API。
- 🗂️ 解析缓存审计表落进 `core/cache.py` docstring：逐 parser 标注开缓存 / 显式关闭 /
  保守关闭及原因；memo 与磁盘缓存共用同一套关闭开关与失效口径。

### ⚠️ 已知限制

- 🖌️ **FONT / GRAPHIC / PAGE 分组暂未由内置 parser 产出**：三个等级的元数据、过滤桶
  与英文映射齐备，但当前内置规则只产出 error / warning / info / typesetting；字体、
  图形、页面类条目仍按 parser 既定等级落在 INFO / WARNING，尚未按 hint `kind` 升到
  对应分组。规则到等级的映射口径需后续单独确认后再接。

### 🔧 工程与 CI

- 📦 **锁文件回归官方源**：`uv.lock` 全部改回官方 PyPI（86 处 registry / 下载 URL），
  `pyproject.toml` 显式声明 `index-url`；CI 新增锁文件 registry 守卫，防止第三方
  镜像回流。
- 🐧 **新增 Linux CI job**（`ubuntu-latest`）：锁文件守卫 → `uv sync --locked --dev`
  → 全量测试 → `import pytexlogs` / `pytexlogs --version` 冒烟 → ruff，让
  `Operating System :: OS Independent` 成为可验证的承诺，而不是只在 Windows 上
  跑过一次。
- 📈 **`pytexlogs diff` 进程内回归**：新增直测 `diff_reports()` 的用例，
  `cli/commands/diff.py` 覆盖率由 41% 提升到 95%。
- ⏱️ **10 万行性能门禁**：改为三次取中位数、阈值 600ms，避免 Windows 冷启动单次
  毛刺造成假失败。

### 🧪 测试与验证

| 平台 | 解释器 | 结果 |
| --- | --- | --- |
| 🪟 Windows 11 | CPython 3.15.2 | `1337 passed, 7 skipped` |
| 🐧 Linux（Ubuntu 22.04.5） | CPython 3.14.0rc1 | `1337 passed, 7 skipped` |

> 📅 以上为 **2026-12-13** 采集值，测试数量随回归用例增长，以最近一次 CI 输出为准。
> Linux 侧用 3.14 RC 是因为验证机暂无 3.15 包；CI 的 `linux-smoke` 固定 3.15。

- 🌍 **新增 `tests/test_cross_platform_paths.py`**（17 例）：`is_absolute_any`
  真值表、Windows 绝对栈路径不被 auxdir 前缀、POSIX 绝对路径任意主机原样、相对栈项
  仍锚定 auxdir、`.blg` / `.fls` 的 foreign 绝对路径、`.fls` 相对路径仍跟随 `PWD`、
  macOS / Linux 缓存目录分支。
- 🔬 **新增 6 例文件栈与页面标记回归**（`tests/test_round10_latex.py`）：`))` 弹栈、
  警告后的双闭合不追加、路径文本后闭合、URL 括号不弹栈、页面标记不入条目文本、
  独立页面标记终止 pending 条目；`tests/test_real_miktex_round6.py` 给真实 MiKTeX
  fixture 补 `file == "main.tex"` 断言。
- 🧾 **`tests/test_diff_cli.py` 补 5 例**：`diff_reports()` 直测、文本落盘、JSON
  stdout + `--fail-on-regression`、missing / invalid 用法错误、无 rule / text 条目。
- 🗃️ **状态存储测试重写**：全量改为通用命名空间口径（不再断言调用方专用 helper）。
- 🖥️ **渲染与 sink 覆盖**：渲染器逐行快照、sink 策略矩阵（NEVER / ALWAYS / AUTO，
  含 `NO_COLOR` / `FORCE_COLOR` / 非 TTY / `TERM=dumb`）、plain 隔离、logger 等级
  映射与并发隔离。
- ⏱️ **性能**：`CI_PERF=1` 下 Linux 7 个 perf 用例全过；10 万行解析三次取中位数，
  Windows 首次采样 385ms、中位数 99ms。
- 📊 **覆盖率与打包**：TOTAL **92%**；`uv lock --locked` 通过；wheel 在干净 venv 中
  `import pytexlogs` 与 `pytexlogs --version` 正常。

## v0.6.6 - 2026-12-11

> 体验与集成优化：让 PyTeXMK 与独立 CLI 共用同一套项目配置与页脚文案，
> 并修复折行路径、基线形状、配置可见性三类“静默失效”。

### 测试与工程

- **测试**：pipeline 级 `to_parsed_logs()` 往返补逐字段断言，覆盖 `rule_id` / `line_end` /
  `page` / `metrics` / `context` 保真，防止消费方退回手写重建丢字段。
- **工程**：恢复被会话镜像变量改写的 `uv.lock`（索引对齐 `pyproject.toml` 清华源），
  `uv lock --locked` 一致性校验通过。

### 体验与集成优化（UX 评审批次 1–3）

- **公共 API 新增配置入口**：`Config` / `ConfigError` / `IgnoreSpec` / `load_config` 进入
  顶层 `__all__`（惰性导出）。集成方（如 PyTeXMK）可把 `pytexlogs.toml` 的 ignore/lang/width
  注入 `run_pipeline`，与独立 CLI 共用同一套项目过滤；`load_config` 新增 keyword-only
  `lang="zh"`，只影响错误/警告文案语言，默认行为不变。
- **`format_footer(language=...)`**：新增 keyword-only `language`，仅本次调用临时覆盖
  语言并恢复上下文（含注入的 `translate_fn`）；集成方不必再自存一份英文页脚。
- **`--open` 编辑器跳行**：VSCode 系（code/codium/cursor/windsurf）之外，Sublime
  （`file:line`）、vim/emacs 系（`+line file`）、Notepad++（`-n<line> file`）也自动跳到
  行号；无文件信息的 ERROR 条目跳过并在 stderr 说明，不再打开不存在的 `unknown.tex`。
- **cwd 回退明示**：无有效输入回退扫描当前目录时打印提示；纯日志目录（如只有
  `main.log` 的 `Build/`）也能被回退识别。
- **目录模式多 job 提示**：同目录存在其它 job 的非空 `.log` 时，stderr 列出并提示
  `--jobname`，不再静默忽略。
- **`--top-boxes` 空转提示**：显式请求排行但当前 `--severity` 滤掉排版提示时，
  stderr 提示需要 `--severity info/all`。
- **`diff --fail-on-regression` help 对齐行为**：文案补全「构建结局退化 / 新增失败步骤」
  两种触发条件（行为本身不变，README 早已写全）。
- **i18n 收口**：`step_status` 失败条目文本按 `language` 出中/英（`rule_id="tool_failed"`
  稳定，baseline 规则键不受影响；英文文本变化会影响旧文本键，迁移期以规则键为准）；
  配置错误/警告按 `lang` 出中/英；engine 操作性 logger 警告统一英文。
- **文档**：README 注明默认报告名 `{jobname}.pytexmk-report.json` 的由来与改名方式
  （`report_path=`），公共 API 速查补 `load_config` 与 `format_footer(language=)`。
- **测试**：新增 `tests/test_round11_ux.py`、`tests/test_round11_i18n.py`；全量
  1030 passed / 7 skipped（基线 990 + 40）。

### 折行路径、基线形状与配置可见性（UX 评审批次 A/B/C）

- **折行文件路径还原**：TeX 在 `max_print_line`（默认 79 列）处硬折行，长绝对路径会断在
  字符中间，旧实现只解析到前半段（例如 `C:\...\agent_mode\works`），编辑器跳转、SARIF
  的 URI 与 diff 的文件聚合一并失效。解析前新增 `_join_wrapped_stack_paths` 粘合：
  - 判定只看该行**最后一个** `(` 起的路径段（真实日志常写 `) (C:\...`，括号不在行首）；
  - 路径段必须无 `)`、行尾无空白（TeX 折行必断在字符中间）、像路径且**缺**已知日志后缀；
  - 续行不得缩进、不得以 `(`/`!` 开头、不得是条目起始行；拼接上限 512 字符，
    拼到完整后缀即停（避免把紧随其后的 `File: ...` 吞进路径）；
  - 公开正则 `file_stack_open_re` 未改，`raw_text` 仍保留规范化原文（缓存命中与冷解析
    逐字一致）。
- **基线形状不再静默退化**：`load_baseline_report` 新增 keyword-only `on_degraded` 回调，
  命中 `export --format json` 列表形状（无 `rule_id`、只能按文本比对）时通知调用方；
  `check --baseline` 与 `diff` 在 stderr 提示，`--strict-baseline` 直接返回 2 供 CI 拦截。
  stdout 的 JSON/CSV/SARIF 不受污染。
- **`doctor` 显示项目配置**：新增「项目配置」行（路径、ignore 条数、lang、width），
  `--json` 增加 `config` 字段；配置写坏时该项显示错误而不中断体检，且不参与 `ok` 判定。
- **配置新增 `max_entries`**：与 `--max-entries` 对应，未显式传参时生效；
  `0` 与命令行同义表示不限制，负数报 `ConfigError`。
- **`max_entries` 的 0/负数在四处统一**：`print_summary(max_entries=0)` 与
  `summary_max_entries=0` 也按「不限制」处理（此前 0 会折叠成一条不显示），
  命令行 `--max-entries` 负数改为报用法错误返回 2，与配置侧同口径。
- **显式缩写参数不再被配置覆盖**：`--max-e 20` 这类 argparse 无歧义前缀此前不被
  认作「显式传参」，会被配置文件的值静默盖掉；现在归一化到长选项名后再比对，
  `--top-b 5` 的空转提示也同口径触发。
- **新增 [API 调用指引](./docs/api-guide.md)**：解析、pipeline、配置注入、基线比对、
  展示层复用、SARIF/CSV 导出与项目状态的签名与可运行示例，README 链接已补。
- **`--completion` 补子命令**：四个 shell 均输出子命令名；bash 按子命令切换选项集，
  fish 用 `__fish_seen_subcommand_from` 收窄到子命令独有选项。
- **顶层 `--help` 退出码说明对齐实现**：补上 `explain` 未命中返回 1、`diff
  --fail-on-regression` 检出回归返回 1、`--strict-baseline` 返回 2。
- **测试**：新增 `tests/test_round12_wrapped_paths.py`、`tests/test_round12_baseline_shape.py`、
  `tests/test_round12_batch_c.py`、`tests/test_round13_review_fixes.py`；全量
  1087 passed / 7 skipped。

## v0.6.5 - 2026-12-11

> 0.6.4 之后的收尾版本：完成 F-01～F-26 的契约修复、结构收敛、缓存试点与发布验收；
> 同时包含此前工作区的输入兼容、`cache`/`doctor`、项目配置与 ignore 优化。

### 核心解析与契约

- **`\output` 坏盒子不再丢失**：`Overfull/Underfull ... has occurred while \output is active`
  同时接受 `(7)`、`[2]`、`[]`、`[iv]` 与裸 `active`；真实 TeX 日志里的方括号页号不再被静默丢弃。
- **构建结局建模**：`pipeline.outcome` 取 `ok / fatal / no_output / truncated / unknown`，
  由“`No pages of output.` / `Output written on` / `Transcript written on`”与错误帧判定；
  `check` 新增 `--fail-on-no-output`，摘要显示“构建结局：日志不完整/未产出 PDF”。
- **稳定规则 ID 落盘**：`LogEntry` / `ReportEntry` 新增 `rule_id`，解析器优先给结构化 ID，
  其余经 hints 规则回退。SARIF 默认 `ruleId=pytexlogs/<rule_id>`（`--sarif-rule-style level`
  保留旧行为）；baseline 同时按规则键与旧文本键匹配，文案变化不再误报新增。
- **坏盒子结构化数值**：新增 `line_end` / `page` / `metrics`（`kind`、`magnitude_pt`、`badness`），
  SARIF 输出 `region.endLine`；摘要新增「最宽盒子 Top N」（`--top-boxes`，默认 5，
  仅 `--severity info/all` 时展示）。
- **错误帧上下文**：新增 `context` 字段收集 `Runaway argument?`、`<argument>`、`See the ...`；
  `--context` 在 ERROR 条目下折叠展示，`text` 快照保持旧行为。
- **`python -m pytexlogs`**：补齐 `__main__.py`，与 console script 输出逐字节一致。
- **空结果文案修正**：没有条目被 baseline/severity 过滤时不再误报“没有新增条目”。

### 修复

- **缓存不再丢失结构化字段**：`parse_cache` 持久化 `rule_id` / `line_end` / `page` /
  `metrics` / `context`，并将 `CACHE_SCHEMA` 递增到 5；同一日志缓存前后条目完全一致。
- **缓存内容哈希防陈旧命中**：缓存键纳入日志文本短哈希（`content`），同尺寸原地改写、
  文件系统时间戳精度不足导致 `mtime_ns` 未推进时，不再误命中旧结果；`CACHE_SCHEMA`
  递增到 6，旧缓存自然失效。
- **`.fls` 相对路径按 `PWD` 解析**：`-output-directory` 构建不再把存在于项目根的
  `INPUT main.tex` 误报为缺失。
- **裸路径 CLI 参数归一化**：`--top-boxes`、`--min-box-pt`、`--sarif-rule-style`
  放在路径前时会连同取值一起跳过，不再被 argparse 当成位置参数。
- **CLI 报告构建事实修正**：多文件 `--write-report` 的 `outcome_detail` 取最严重结果；
  stdin 不再写成 `<stdin>` 日志路径，CLI 报告显式标记 `references_tracked=False`。
- **报告转换统一补 `rule_id`**：`ToolResult.to_report()` 也走「结构化优先、hints 回退」，
  与 `from_parsed_log` / pipeline 转换保持一致。
- **内置演示走无损报告还原**：`run_demo()` 不再手写 `LogEntry` / `ParsedLog` 重建，改用
  `ParsedPipelineReport.to_parsed_logs()`，与消费方契约一致，不再丢 `rule_id` / `metrics` / `context`。
- **畸形基线降级为用法错误**：`--baseline` / `diff` 指向顶层为 JSON 数组或标量（非 object）的
  报告时，映射为可读用法错误并退出码 2，不再冒 Python 堆栈到顶层处理器。

### 新增命令与 CI 预算

- **`pytexlogs diff OLD.json NEW.json`**：按「规则 + 文件」聚合 added / fixed / persisting，
  支持 `--format json`、`--fail-on-regression`（新增 ERROR 返回 1）。
- **`diff` 构建事实与双键匹配**：摘要新增 `outcome` 退化/改善与新增 failed step；
  `--fail-on-regression` 扩展为「新增 ERROR 或 outcome 退化或新增 failed step」。
  条目匹配改为 `(file, rule_id, level)` 与 `(file, 归一化文本, level)` 双键，规则 ID 漂移仍能判 persisting；
  同一问题从 warning 升级为 error 不再算持续，会记为新增 ERROR。
- **`diff --lang zh|en`**：summary、Added/Fixed/Persisting 与报告错误全部本地化。
- **`check --max-warnings N` / `--max-rule RULE=N`**：ignore 之后、severity 之前计数；
  项目配置新增 `max_warnings` 与 `[max_rule]`。
- **`check --max-non-error N`**：所有非 ERROR 条目（WARNING/Info 等）总预算；配置新增
  `max_non_error`。`--max-rule` 对缺少 `rule_id` 的旧报告先做结构化回退、再走 hints 规则。
- **缺失输入可失败**：`check --fail-on-missing-input` 让不存在的输入路径返回 1；
  默认仍只警告并跳过。
- **`.fls` 缺失诊断**：`PipelineMeta` 新增 `fls_missing_inputs` / `fls_missing_outputs`，
  `check --fail-on-fls-missing` 可将其升级为失败（默认只报告）。
- **`run_pipeline(step_status=...)`**：`pipeline.step_status` / `failed_steps` 记录各 step 状态；
  退出码非零且没有日志的 step 生成 `tool_failed` ERROR。
- **`.fls` 索引**：`pipeline.fls_file` 记录本次可用的 `-recorder` 文件（早于 `.log` 视为过期），
  不据此改写条目归属。
- **多 job 归属**：递归模式下每个 `ToolResultReport` 带 `jobname` / `auxdir`，顶层字段保持旧语义。
- **多 job 分组摘要**：递归结果 ≥2 个 job 时按 `(jobname, auxdir)` 分组，每组一行
  “任务 … · 构建结局 … · fls=…”；每组只渲染一次页脚，单 job 版式不变。
- **`check --min-box-pt PT`**：最宽盒子排行过滤低于阈值的轻微溢出（默认 0 不过滤）。
- **诊断完整性**：新增 `log_available` / `diagnostics_complete` / `parse_failures` /
  `outcome_detail`；解析器或日志读取失败不再被消费方误读成“零警告”。
- **消费边界无损**：`ReportEntry.to_log_entry()` / `ToolResultReport.to_parsed_log()` /
  `ParsedPipelineReport.to_parsed_logs()` 保留 `rule_id/metrics/context` 等字段。
- **`hint_for_entry` rule_id 优先**：解析器给出的结构化 ID 不再被通用 `log_hint` 覆盖。
- **轻量诊断**：`run_pipeline(include_references=False)` 跳过引用跟踪，适合每次构建的摘要。

### 契约变更

- `REPORT_SCHEMA_VERSION` 1 → 2 → 3（新增构建诊断与公开报告写盘结果；旧报告可读，
  新字段按默认值回退）。
- JSON 条目新增 `rule_id` / `line_end` / `page` / `metrics` / `context`；tool result 新增
  `jobname` / `auxdir` / `outcome` / `fls_file`；CSV 表头末尾新增 `rule_id`。
- `PipelineMeta` 新增 `outcome_detail` / `log_available` / `log_file` /
  `diagnostics_complete` / `parse_failures` / `references_tracked`；
  `ToolResultReport` 新增 `outcome` / `fls_file`。`check --fail-on-*` 与预算类开关均为
  opt-in，默认退出码不变。
- `ParsedPipelineReport.report_write` 替代 `custom_fields["_report_path"]` /
  `["_report_write_error"]`；`ReportWriteResult` 提供 `attempted/path/error/ok`。
  **旧私有键不再生成，也不做兼容读取。**
- `ParsedPipelineReport.to_parsed_logs()`、`ToolResultReport.to_parsed_log()` 与
  `ReportEntry.to_log_entry()` 提供无损转换；`hint_for_entry` 优先使用条目 `rule_id`。
- `run_pipeline(..., include_references=False)` 可跳过引用跟踪与状态回写。
- 解析器注册改为惰性加载；`parsers/__init__.py` 使用 PEP 562，导入注册中心不再
  提前加载 Biber/XML 解析器。
- SARIF `ruleId` 默认仍为 `pytexlogs/<rule_id>`（可用 `--sarif-rule-style level`
  或 `rule_id_style="level"` 回退）。

### 终端摘要版式

- **统一 0/4/8 缩进**：等级横幅、类别框、参考文献标题、Top 引用标题与页脚标签在 0 列；
  条目、参考文献 key、总计行、Top 引用行、头部统计在 4 列；`↳` hint 与 `$` 命令统一到
  8 列（原命令为 10 列）。
- **页脚独立**：摘要末尾改为「74 列分隔线 + 0 列 `下一步：`」，正文续行按标签宽度对齐；
  不再复用 hint 的 `↳`。`format_footer()` 仍只返回文案。
- **参考文献分块**：`[+]` / `[-]` 前新增 dim 分隔线；参考文献总计行缩进 4 列；Top 引用块
  的收尾分隔线直接充当页脚分隔线，避免连续两条分隔线。等级组之间、等级与参考文献之间
  增加空行。
- **宽度固定 74**：默认仍为 `SUMMARY_TOTAL_LEN = 74`，`--width` 继续可覆盖（最小 40）。

### CLI 彩色输出

- 新增 `--color auto|always|never`（默认 `auto`）。`auto` 仅在 text + TTY + 未设置
  `NO_COLOR` + `TERM != dumb` 时上色；`FORCE_COLOR=1` 视为 always。
- `--color` 在 `check` / `summary` / `export` 子命令后均可使用；`export` 仅对 text
  摘要生效，JSON/CSV/SARIF 与 `--output` 始终纯文本，写在子命令前的全局 `--color`
  也不会被子命令默认值覆盖。
- `--output`、JSON、CSV、SARIF 始终纯文本；rich 缺失时自动回落 plain。
- 色板集中到 `display.formatter`：error `#e06c75`、warning `#e5c07b`、info `#61afef`、
  accent `#d79921`、cyan `#56b6c2`、green `#98c379`、muted `#8b949e`、dim `#5c6370`；
  `file:line` 用 muted，`$` 用 green。Windows 上显式关闭 rich 的 `legacy_windows`，
  避免 Windows Terminal 支持 ANSI 却被剥色。
- 英文页脚补齐翻译，`--lang en` 不再在末尾冒出中文。

### CLI 与流水线

- **CLI 去冗余**：移除 `demo` 子命令和用户侧 `cache prune`（自动淘汰仍保留）；`export`
  不再接受编辑器/版式选项；`explain` 只保留 `--lang` / `--root-file` / `--jobname` /
  `--tool` / 项目配置；顶层 help 只展示全局选项，历史公共选项仍兼容但不再重复展示。
- **CLI 契约（F-01/F-02/F-10/F-11/F-26）**：新增 `check --fail-on-parse-error`；`--baseline`
  兼容 `tool_results` 与 `results`，新增 `--write-report`；`--severity` 明确不影响
  `check` 退出码；`export` 帮助注明默认 `text`；参数/子命令错误向 stderr 打印出错层级
  完整 help（rc=2）。
- **流水线参数（F-03/F-04/F-05/F-12/F-22）**：`run_pipeline` 新增内部
  `PipelineOptions`、`ignore_specs`、`show_hints/show_info`；`project_config` 与
  `ref_tracker_translate_fn` 真正生效；ignore 与 CLI `[[ignore]]` 统一走 `apply_ignore`。
- **发现与执行（F-06/F-07/F-08/F-09/F-13）**：`main.log` 优先、其次最大 `.log`；仅缺
  `auxdir` 时建临时目录；`consumed_paths` 成功后再标记；目录不再被当日志；Glossaries
  统一 BOM/CRLF 归一化。
- **可观测性（F-14/F-15/F-16/F-17）**：状态锁超时/写失败改为 warning；未注册 step
  提示可用列表；报告新增 `skipped_reasons`、`errored_steps`、引用
  `mode/aux_file/bcf_file/summary`，旧报告兼容。

### 审查修复（0.6.5）

- `--write-report` 纳入顶层取值选项规范化，放在子命令前时不再被当成位置参数。
- baseline 加载保留“`tool_results` 存在但为空数组”的合法完整报告；只有
  `tool_results` 与 `results` 都缺失的 `{}` 才拒绝。
- `Config()` 的空 `ignore` 默认值不再覆盖显式 `ignore_patterns`；显式
  `ignore_specs` / `ignore_patterns` 继续优先于项目配置。
- `summary_max_entries` 用内部哨兵区分“省略参数”和显式 `20`，显式值始终优先于
  `PipelineOptions` / 项目配置。
- 解析缓存保留合法行号 `0`（Makeindex/Nomencl 的 `Warning line 0`），并递增
  `CACHE_SCHEMA` 使旧缓存失效。
- `ignore_specs` 的鸭子类型规则先收敛为 `IgnoreSpec`，避免 `apply_ignore` 访问
  缺失的 `rule` 属性。

### 结构、展示与缓存

- **F-18**：`engine` 拆为解析/引用/ignore/渲染/写盘阶段；`ToolResult.to_report()` /
  `ToolResultReport.from_tool_result()` / `manager.run_reports()` 统一模型转换；新增
  `print_report_summary()`，旧 `print_summary` 签名保留。
- **F-19**：`pytexlogs.cli` 改 PEP 562 惰性导出 `main`；`python -m pytexlogs.cli --version`
  不加载 `cli.main`。
- **F-20**：摘要语言改为 `ContextVar`，线程/协程并发 zh/en 不串语言；
  `print_summary(language=...)` 返回后恢复上下文。
- **F-21**：`MakeindexParser`、`NomenclParser` 开启解析缓存并补 parity；`BibtexParser`
  因路径探测依赖兄弟文件，评估后保持不缓存。

### 其它变更

- 输入兼容：UTF-16/UTF-32 BOM、ANSI 清理、CLI `-` 读 stdin；`cache info/clear`、
  `doctor` 子命令；`pytexlogs.toml` / `[tool.pytexlogs]` 项目配置；`[[ignore]]` 规则过滤
  与 `--show-ignored`。
- 配置错误统一为 `ConfigError` 并返回 2；空 stdin 不再回退扫描 cwd；缓存命中保留
  `raw_text` 归一化；缓存签名加入绝对路径。
- `--version` 快速路径、`pytexlogs._entry` 启动器、PEP 810 惰性导入；非 TTY 下不加载
  `rich.console`；`PYTEXLOGS_NO_LAZY_IMPORTS=1` 可关闭。
- 性能：导入 119.6 → 42.8 ms，`--version` 142.4 → 54.7 ms，3.4 MB 解析
  364.1 → 285.1 ms；56 KB 日志缓存命中约 1.04 ms（0.6.5 复测，缓存体积 89.7 KB）；
  ignore rule 快路径 1267.99 → 672.77 ms。数据与口径见
  `docs/2026-12-10-启动性能基线与优化.md`。
- 发布：版本 `0.6.4 → 0.6.5`；`Makefile lint` 覆盖 `src tests` 并检查 format；CI 增加
  `ruff format --check`；README 增加 `run_pipeline` vs `manager.run` 对照、库级/CLI
  默认值、baseline/退出码说明；wheel/sdist 构建与干净 venv 冒烟通过。

### 测试

- 更新 hint/command 缩进、参考文献缩进与页脚断言；新增页脚独立块、`[+]` 前分隔线、
  Top 引用收尾分隔线复用、英文页脚等回归测试。
- 新增 `export` 子命令前后的 `--color`、机器格式强制 plain、`FORCE_COLOR` 覆盖
  auto 的测试；`tests/conftest.py` 统一隔离宿主的 `FORCE_COLOR` / `NO_COLOR`，
  避免 CI/本地环境差异影响断言。
- 新增 `tests/fixtures/latex_real/` 最小真实格式夹具，锁定 entries / rule_id / metrics /
  outcome；新增 `tests/perf/test_recursive_smoke.py`（`CI_PERF=1`，60 目录 <3s）。
- 全量 **997 passed**（`CI_PERF=1` 全量，0 skipped；以最近一次本地/CI 输出为准）；
  `ruff check` / `ruff format --check` 全绿。
- 新增 `tests/test_065_contracts.py`、`test_065_engine_hardening.py`、
  `test_065_lazy_display.py`、`test_parse_cache_parity.py`，覆盖 F-01～F-26 的
  契约、硬化、展示隔离与缓存 parity。

## v0.6.4 - 2026-11-24

### ✨ 新增

- ⏱️ **流水线分段计时**：`PipelineMeta` 新增 `parse_ms`、`refs_ms`、`render_ms`；`duration_ms` 语义保持不变（仍是解析阶段），旧消费方不受影响。PyTeXMK 可据此把「日志分析」从 Python 残差里单独核对。
- 💬 **一行版 hint**：`Hint` 新增 `brief` / `brief_en`；`print_summary(..., hint_style="brief")`（默认）只输出一行说明，`"full"` 保留完整排查步骤与 `$ 命令`，供 `-r --verbose` 或排障使用。
- 🦶 **统一页脚**：新增 `format_footer(has_errors=...)`，摘要末尾只给一条「下一步」，不再重复分组标题里的计数；无 ERROR 时不会让人去修不存在的问题。
- 🧾 **非 ASCII bib 键提示**：新规则 `bib_key_non_ascii`，把 BibTeX 的 `database entry for "…"` 告警直接指向「键名含非 ASCII 字符，改成纯 ASCII 后重跑」，不再落进通用兜底。
- 🗂️ **索引样式说明符提示**：新规则 `makeindex_style_specifier`，解释 `Unknown specifier lethead_*` 是 `.ist` 与 makeindex 版本不匹配，索引产物已生成即可忽略。

### ♻️ 变更

- 🔇 **`Unknown specifier` 降级**：MiKTeX 的 `Input style error ... Unknown specifier lethead_*` 由 ERROR 改为 WARNING；同一份 `.ilg` 已写明 `0 warnings` 且索引产物正常时，成功摘要不再凭空出现「3 个错误」。
- 🧹 **hint 去重**：同一 `(rule_id, 规范化文案)` 只显示一次；biblatex 的 undefined citation 同时出现在 `.blg` 与 `.log` 时不再重复两条提示。
- 🔤 **8-bit 日志兜底**：`read_log_text` 在 `utf-8-sig` / `gb18030` 都失败后追加 `latin-1`，TeX 直接吐出的 `Eri\xb3en` 不再被替换成 U+FFFD（GBK/Shift-JIS 仍先走 CJK 编码，不会被 latin-1 抢先误解）。

### 🧪 测试

- ✅ 全量 **762 passed, 6 skipped**；新增 `tests/test_2026_11_24_fixes.py` 覆盖 brief/full、非 ASCII 键、索引降级、页脚分支、hint 去重与 latin-1 兜底；`ruff` 全绿。

## v0.6.3 - 2026-11-23

### ✨ 新增

- 📐 **摘要宽度可配置**：`print_summary(..., width=N)`、`show_log_entries(..., width=N)`、`run_pipeline(..., summary_width=N)` 与 CLI `--width N` 统一覆盖默认 74 列版式；PyTeXMK 等调用方可按自身控制台宽度传入，低于 40 列时自动收敛到 40，避免版式被压坏。
- 🪜 **换行悬挂缩进**：条目正文、hint、可执行命令与统计行折行后，续行均与首行文本起始列对齐；路径超宽时保留 `:line` 并做中间省略，正文区至少保留 12 列。
- 🧮 **CJK 显示宽度**：标题、条目和分隔线改用 `unicodedata.east_asian_width` 计算显示列数（全角/宽字符按 2 列），修复中文标题居中/分隔线长度偏差。

### ♻️ 变更

- 🧱 **摘要版式统一**：等级标题沿用旧版 `==== 错误汇总 · 3 ====` 居中横幅（保留条数），分类标题沿用 `+-- [一般编译] · 3 ---` 框线；移除 0.6.3 开发中新增的整行 `─` 底边。条目 4 列起、hint 8 列起、命令 10 列起，宽度与悬挂缩进保持可配置。
- 🎨 **颜色收敛**：error / warning / info 保留红黄蓝，`typesetting` / `font` / `graphic` / `page` 统一 dim 灰，仅用 `[T]` / `[F]` / `[G]` / `[P]` 区分，避免弱对比色相堆叠。
- 🏷️ **标题与统计**：CLI 文本头改为本地化计数形式（如 `PyTeXLogs 摘要 · 17 条 · 0 个错误 · 3 个警告 · 14 个提示`），类别/解析器统计改为显示标签并支持按段折行。
- 📚 **参考文献块**：总计行修复中文 `篇 ，` 多空格与英文 `Total 12 ,Unchanged 8` 的逗号/行尾空格；Top 引用 key 列宽随版式宽度收缩。
- 💡 **Hint 命令**：hint 内的可执行命令单独成行并加 `$` 前缀，续行对齐命令文本；日志正文进入 rich markup 前统一转义，避免 `[foo]` 被当成样式标签。
- 🖥️ **demo 宽度**：`pytexlogs demo --width N` 的标题框与摘要同步使用指定宽度。

### 🐛 修复

- 🖼️ **缺文件提示跨行**：`_MISSING_FILE_RE` 不再排除换行，TeX 79 列硬折行拆开的文件名（如 `pressure_cold_` + `layer5.pdf`）重新命中 `missing_file` / `missing_graphic`，不再退回 `package_error` 兜底；提示文案与 `kpsewhich` 命令里的文件名会接回完整名称。

### 🧪 测试

- ✅ 全量 **749 passed, 6 skipped**；新增 `tests/test_summary_layout.py` **9** 个回归，覆盖宽度收敛、悬挂缩进、旧版分隔线、CJK 宽度、参考文献空格、hint/命令对齐、`run_pipeline` / `show_log_entries` / CLI `--width` 透传；`ruff` 全绿。

## v0.6.2 - 2026-11-22

### 🐛 修复

- 🧩 **解析与去重**：LaTeX 修复连续 Info/Warning 重复入队、文件栈误弹、含空格路径、`(biblatex) main` 续行、截断 `Missing character`、BOM/CRLF 与点号 jobname；BibTeX 修复多行 `Warning--` 重复记录、O(1) 去重与警告计数；Biber 接入 `Found N citekeys`，`unique_citations` 取同目录 `.bcf` 去重键数。
- 🚀 **流水线与路由**：executor 统一为 `iter_steps()` / `StepOutcome`，parser 异常保留 `parse_exception`；`run_pipeline` 未给 `jobname` 时自动推断，`steps=None` 时并入 `captured_outputs` 的 key；`.xlg` 路由 Xindy，`.blg` 按头部优先于陈旧 `.bcf`，引用追踪先读 `.aux` 标记；`.bcf` 不再作为通用日志后缀，仅作 Biber citekey 统计输入。
- 💡 **提示与展示**：17 条 LaTeX 规则补齐工具作用域，`runaway`、`missing_bbl` 不再误报；英文 `commands_en` 补全；`show_log_entries()` 支持 `ToolResult`、`ToolResultReport` 与混合列表；plain/stream 摘要保留 `[一般编译]`、`[E]` / `[W]` 和参考文献块标签。
- 📦 **导出与契约**：`to_json` 支持报告、`ParsedLog`、单条/混合条目并输出 `parse_exception`；CSV 对 `= + - @` 开头单元格加 `'` 防公式注入；`--no-hints` 对 JSON/CSV/SARIF 生效；`write_report` 失败返回 `None`，`run_pipeline` 记录 `_report_write_error`；`aggregate_stats` 非法 `group_by` 抛 `ValueError`，第三方 parser 返回 `None` 抛清晰 `TypeError`。
- 🛡️ **健壮性**：非法 `ignore_patterns` 只告警；过滤后统一重算等级桶、错误/警告、盒子与未定义引用计数；未知引用源不清空缓存；状态写入失败不穿透；`load_report` 对非 JSON object 给出可读错误。
- 🧷 **CLI 与可见性**：CLI 接受裸路径参数；解析失败通过 `parse_exception` 显式暴露，不再静默丢失。
- 🔒 **状态保护**：状态文件写入前校验版本，陌生或更高版本 schema 不会被降级覆盖。
- 🎯 **导出过滤**：`min_level` 对列表形态的 `ParsedLog` 同样生效（`to_json` / `to_csv` / `to_sarif`）。

### ♻️ 变更

- 🧹 删除未使用的正则、常量、旧转发与重复统计代码；xindy 与 BibTeX/Biber 路径处理收敛到共享模块；等级展示合并为 `_LEVEL_DISPLAY`，`_group_by` 改为 O(1) 归组。
- 🧮 **统计契约统一**：stats 结构归一为一套契约；`aggregate_stats` 纳入 `__all__` 公共 API。
- 🔤 **未定义引用文案**：提示改为英文（**BREAKING**，依赖中文文案的下游需更新）。
- 🧹 移除未使用的 `bib_empty_re`。
- ⚡ 继续 Python 3.15 现代化：移除冗余 `__future__` 导入，递归扫描用 `Path.walk()`，原子写统一 `Path.open/replace/unlink`。
- 🧩 `hints` 规则仍为 **41** 条；`CATEGORY_ORDER` 增加 `external` / `custom`；`BaseLogParser.parse_file()` 通过 `_source_path_hint` 让 Biber 定位同目录 `.bcf`。

### 🧪 测试

- ✅ 全量 **706 passed, 6 skipped**；覆盖率约 **88%**；`CI_PERF=1` 性能 **6 passed**；`ruff` 全绿；`compileall` 通过；wheel 独立安装后 `pytexlogs --version` 为 `0.6.2`。
- 📊 保留 12 份真实 MiKTeX 26.5 日志 fixture，相关测试 **38 passed**；Round 8/9 新增 **26** 个回归。

## v0.6.1 - 2026-11-18

### 破坏性变更（无兼容层，旧接口一律删除）



* `run_pipeline`**&#x20;只保留一套签名**：删除 0.4/0.5 的 `tex_engine` / `tex_output` / `bibtex_output` / `biber_output` / `other_engine_outputs` / `quiet` 旧位置参数与 `write_report` 旧名（连同其 `DeprecationWarning`）。捕获输出统一用 `steps=` + `captured_outputs=`。

* **删除&#x20;**`pytexlogs/__init__.py`**&#x20;中的别名**：`run_log_pipeline`（`run_pipeline` 的 DeprecationWarning 包装）、`Manager` / `Registry` / `Report`（`LogParserManager` / `LogParserRegistry` / `ParsedPipelineReport` 的裸别名）。请直接使用真实类名。

* **删除&#x20;**`StateFileCorrupted`：该异常从未被 `raise` 过，抛出即死代码；状态文件损坏统一降级为空骨架并记日志。

* **删除&#x20;**`reftracker`**&#x20;的&#x20;**`input_re`**&#x20;/&#x20;**`citation_command_re`：定义并导出但全库无调用者。

* `LogParserRegistry.get_instance()`**&#x20;不再返回空表**：改为委托 `get_default_registry()`；原先 `get_instance()` 返回 "什么都没注册" 的实例属于静默失效陷阱。

* `easy.parse_log_file(engine=...)`**&#x20;未知引擎直接&#x20;**`ValueError`：不再静默回退 pdflatex；可选值由 registry 的 `all_step_names()` 列出。

* `bibtex`**&#x20;注册后缀移除&#x20;**`.bcf`：`.bcf` 是 biber 的 XML 构建文件，不是 bibtex 的日志。

### 修复



* `TYPESET`**&#x20;排序错误**：`LogLevel` 重排为 `ERROR(0) WARNING(1) INFO(2) TYPESET(3) FONT(4) GRAPHIC(5) PAGE(6)`。0.5 的 `ERROR < WARNING < TYPESET < INFO` 让 "提示" 排在 `INFO` 之前，`filter_severity(min_level=INFO)` 的过滤结果与语义相反。

* **报告回读把&#x20;**`font/graphic/page`**&#x20;降级成&#x20;**`info`：`_VALID_LEVELS` 改为由 `LogLevel` 派生，CLI 的等级映射删除自建表，统一走新增的 `level_from_value()`。

* `--severity all`**&#x20;漏掉提示级**：`all` 原映射成 `LogLevel.INFO`，把 `TYPESET`/`FONT`/`GRAPHIC`/`PAGE` 一起滤掉；改为映射枚举末级（不过滤）。

* `print_summary`**&#x20;整组丢弃排版提示**：`display/formatter._group_by` 的等级表只写死 `error/warning/info`，`TYPESET` 条目虽有解析结果却从不进入摘要；改为按 `_LEVEL_ORDER` 派生映射，并在 `show_info=True` 时展开 "排版提示汇总" 分组。

* `severity_counts`**&#x20;丢桶**：分级桶按枚举动态生成，不再只写死 `error/warning/typesetting/info`（否则 `font/graphic/page` 计入 `total` 却没有自己的桶）。

* **编码兜底静默乱码**：候选顺序改为 `utf-8-sig → utf-8 → gb18030`，删除 `latin-1`（对任意字节都能解码，等于永不失败地把乱码交给解析器）与冗余 `gbk`（`gb18030` 是其超集）；全部失败时 `utf-8 + errors="replace"` 并 `warning`。`models.BaseLogParser._read_log_text` 的第二份编码列表删除，统一委托 `utils.encoding.read_log_text`。

* **状态文件并发丢键**：`ProjectStateStore.update_build/update_refs` 改为 `_update_section()` 全程锁内读 - 改 - 写；0.5 在锁外读快照、锁内合并，会把过期快照覆盖别人刚写的键。

* `clear()`**&#x20;抹掉别人的命名空间**：改为 `remove_namespace("pytexmk")` + `_prune_if_empty()`（仅剩 `schema_version/timestamp/jobs` 才删文件），不再整份 `unlink`。

* **CLI 异常无任何可见输出**：`_configure_logging()` 挂 stderr handler（`PYTEXLOGS_DEBUG=1` 开 `DEBUG` 含堆栈），`except Exception` 同时向 stderr 打印类型与消息。

* `explain`**&#x20;文案硬编码中文**：空输入 / 无匹配 / 无结果三条提示走新增 `_MSG`（zh/en）。

* `LogParserManager`**&#x20;死分支**：删除 `_fallback_registered` 与 `discover_log_path` 中两条都 `return None` 的分支；`run()` 统一走 `discover_log_path`。

* `RefChangeTracker.detect_mode`**&#x20;整份读 aux**：改为逐行流式扫描，命中即返回。

* **报告反序列化吞掉&#x20;**`TypeError`：删除 `_from_dict_simple` 的 `try/except TypeError` 兜底与 `_unknown_keys_*` 污染键；未知字段直接进 `custom_fields`。

* `schema_version`**&#x20;两处字面量**：新增 `models.REPORT_SCHEMA_VERSION = 1`，写盘 / 回读共用同一常量。

### 变更



* 覆盖率不再 `omit` 12 个核心模块（`engine` / `report` / `manager` / `reftracker` / 6 个 parser 等）；覆盖率低就补测试，而不是隐藏被测对象。

* `display/printer.py` 删除仅供日志分支使用的 `_format_separator_old`（连同 `_LEVEL_ANSI` / `_ANSI_RESET`），日志与终端共用同一份分隔符。

* `display/printer.py::print_summary` 的 12 处 `if use_logger / elif stream / else` 三路分派收敛为单一 `emit()`：原先每加一段输出就要抄一遍三分支，漏改一处就会让终端与日志里的同一段内容不一致（返回字符串也可能漏记）。

* `core/state.py` 内联 `_monotonic/_time_now/_sleep` 三个纯转发封装。

* `hints.py`**&#x20;改为规则表**：28 条匹配模式收敛成 23 条 `_Rule(rule_id, match, build)`，`_hint_for_text_raw` 只按表顺序跑一遍；顺序本身是语义（`Emergency stop` 必须先于 `Undefined control sequence`），因此新增 `RULE_IDS` 快照供测试断言。原先是一段 250 行的 if 阶梯，新增规则要手工找插入位置，改错顺序不会有任何提示。

* **CLI 聚合层直接建在报告模型上**：`_collect_from_paths` 统一返回 `list[ToolResultReport]`，删除 CLI 内的 `ToolResultReport → ToolResult` 转换（以及 `_aggregate_stats`/`_filter_against_baseline`/ 文本摘要对它二次拆装的代码）。两套模型之间只保留一个转换点 `ToolResultReport.from_parsed_log()`（单文件 `ParsedLog` 并进报告列表时用），`_as_parsed_logs()` 只服务展示层（`print_summary` 需要枚举等级）。

* **导出器支持报告列表**：`to_json` / `to_csv` / `to_sarif` / `filter_by_level` / `_flatten_to_entries` 均可接受 `list[ToolResultReport]`；`ReportEntry → LogEntry` 的等级映射抽成 `_report_entry_to_log_entry()` 一处，替代各导出器自建映射表。

* **README API 表与真实导出对齐**：删掉 0.6.1 已删除的别名（`run_log_pipeline` / `Manager` / `Registry` / `Report`，照文档抄会直接 `ImportError`），补上 `ToolResultReport`（含 `from_parsed_log`）、`level_from_value`，`LogLevel` 枚举补齐到 7 级。

### 修复



* `--baseline`**&#x20;指向不存在的文件**：原先 `FileNotFoundError` 冒到 CLI 顶层，用户只看到 “CLI 异常” 与堆栈；现在打印 `基线报告不存在：<path>（先用 --output 导出一次 JSON 报告）`（中英双语）并以 2 退出。

* **过滤到空仍打印统计**：`--baseline` 把条目全部过滤掉后，摘要依旧输出 `By category: compile=1`（统计的是 “结果个数”，看着像有内容）；现在空结果不再参与统计，文本模式提示 “没有新增条目”，JSON 输出 `results: []`。

### 行为变化（`--format json`）



* CLI 导出的 `results[*]` **不再包含&#x20;**`raw_text`：文件模式下它会把整份日志原文再抄一遍，与 `entries` 重复；库 API `to_json(list[ToolResult])` 形状不变。

* 单文件输入的 `tool_name` 改为解析器标识（如 `latex`），不再取文件后缀（如 `log`）；`category` 仍为 `compile`。

### 测试



* `test_state_store.py::test_state_file_corrupted_exception_is_exportable` 改写为 `test_broken_json_degrades_to_empty_skeleton`（验证损坏 JSON 降级为空骨架）。

* 新增 `tests/test_level_semantics.py`：锁定 `ERROR < WARNING < INFO < TYPESET < FONT < GRAPHIC < PAGE`、"`--severity all` 保留提示级 "、"`--severity warning` 过滤 Overfull" 三条语义。

* 新增 `tests/test_hints_bilingual.py`：23 条语料覆盖 `hints.py` 全部规则分支，断言每条规则中文含汉字、`--lang en` 输出无汉字；并锁定内建提示表（LaTeX 9 + BibTeX 4 + Biber 3，共 16 键）英文说明无缺口，避免英文环境回退到中文。

* 新增 `tests/test_hints_precedence.py`：`RULE_IDS` 顺序快照 + 30 条语料逐条断言命中规则（要求每条规则都有覆盖）+ 5 组优先级对（致命 > 未定义命令、缺 `.sty` > 缺文件、缺字形不被 “字体未找到” 抢答、多行错误 > 内建提示、缺宏包 > 宏包错误）。

* 新增 `tests/test_cli_report_pipeline.py`：锁定 CLI 收集返回报告模型、`from_parsed_log` 是唯一转换点、`--format json` 字段形状、`--baseline` 缺文件的可读报错、基线过滤到空后的输出。

* `test_summary.py` 新增 `test_typesetting_entries_are_grouped`（`show_info=True` 时 Overfull 进入 "排版提示汇总" 分组）。

* 全量：**239 passed, 1 skipped**。

## v0.5.0 - 2026-11-16

### 新增



* **可执行建议（hints）**：新增 `pytexlogs/hints.py`。`Hint(text, commands, kind)` 把每条错误 / 警告映射为 "人话解释 + 可直接复制的命令"：


  * 缺宏包抓 ``File `x.sty' not found`` 与 `Package X Error:`，给出 `tlmgr install X` / `miktex packages install X` 两条命令；

  * `hint_for_text` / `hint_for_entry` 支持 `jobname` / `root_file` 上下文，把 `biber <jobname>`、`xelatex <主文件>.tex` 替换成 `biber main`、`xelatex main.tex`；

  * 未定义控制序列、`Overfull \\hbox`、缺字体、biber/bibtex 常见错误等均有对应建议；

  * 匹配前做反斜杠归一化，日志里的 `\hbox` 与提示表里的 `\\hbox` 不再错配；

  * 新增高频规则：`Unicode character ...`、未定义 `Citation`/`Reference`/`Environment`、找不到 `.bib`、`Missing character`、`Too many unprocessed floats`、`TeX capacity exceeded`、`No pages of output`、`Runaway argument`、`Missing $ inserted`、`Emergency stop`、`Package ... Error`；

  * **修正误判**：不再把任何 `Package X Error:` 都当成 "缺宏包 X"（fontspec 找不到字体时曾误报 `tlmgr install fontspec`）。

  * **中英双语**：`hint_for_text` / `hint_for_entry` 新增 `language` 参数；`Hint.text_en` 覆盖全部内置规则，`--lang en` 下摘要与 `explain` 的建议正文都是英文，不再是中文。

* **日志类型嗅探**：新增 `core/logkind.py`。`sniff_bib_tool()` 按 `.bcf` 优先判断 biber、再看日志头；`sniff_index_tool()` 区分 xindy/makeindex；`sniff_tex_engine()` 从 `.log` 头部识别 pdflatex/xelatex/lualatex；`plan_default_steps()` 按实际存在的 `.blg/.bcf/.ilg/.glg/.alg/.slg/.nlg/.pytxcode/*.asy/*.pygmented` 规划步骤，每份日志只归一个 step，并用真实引擎名作为首个 step。

* **Shell 补全**：新增 `--completion bash|zsh|fish|powershell`，选项从 argparse 自动提取，输出纯文本脚本后退出，不混入摘要。

* **递归目录扫描**：新增 `--recursive`，批量检查时只进入真正含 `.log/.tex` 的子目录，支持一个仓库多个子项目。

* **报告与过滤**：`write_report_file()`（`write_report` 保留为兼容别名并 `DeprecationWarning`）；`language` / `summary_max_entries` 参数；`--jobname`、`--severity` 同时作用于 text/json/csv/sarif；`--baseline` 只保留新增 / 变化条目；`--max-entries`、`--no-hints`、`--open-all`。

* `explain`**&#x20;子命令**：对单条日志 / 单条消息给出归类与建议，不生成整篇报告。

* **SARIF 升级**：`tool.driver.rules`、`partialFingerprints`、相对路径 + 正斜杠 + `quote`，可直接被 GitHub Code Scanning 消费；非 error/warning 映射为 `note`。

### 修复



* `sniff_index_tool`**&#x20;回退永远判成 xindy**：`Path.glob()` 返回生成器，`if parent.glob("*.xdy")` 恒为真；改为 `any(...)`，只有真的存在 `.xdy` 才回退 xindy。

* **缺图片被误判成缺宏包**：`detect_missing_package` 只认 `.sty/.cls/.def/.cfg/.clo/.ldf`；`fig.png` / `refs.bib` 分别给出 `missing_graphic` / `missing_bib` 建议，不再输出 `tlmgr install fig.png`。

* **Windows 编辑器路径被&#x20;**`shlex`**&#x20;吃掉反斜杠**：`shlex_split` 在 Windows 使用 `posix=False`，`custom:` 也走同一分词逻辑。

* **本地化条目没有 hint**：LaTeX parser 把引用 / 交叉引用条目翻译成 “找不到 citation/reference `key`”，hint 现在同时匹配英文原文和本地化文本。

* **baseline / SARIF 行号漂移误报**：baseline 去重键与 SARIF `partialFingerprints` 不再包含行号，正文插入几行不会把旧问题当成新增告警；行号仍保留在 `region.startLine` 和展示中。

* `explain`**&#x20;无上下文**：`pytexlogs explain ... --jobname main --root-file main.tex` 现在会把建议里的占位符替换成真实命令。

* **报告写盘 100% 失败**：`core/report.py` 误写 `from .exporters`（应为 `..exporters`），异常被吞后一直表现为 "没有报告"。

* **状态锁形同虚设**：`core/state.py::_mutate` 未获锁时仍然写盘；现在直接返回 `False`，不写。

* **JSON/CSV 列表输入崩溃**：`json.dumps(default=...)` 处理 `LogLevel` 枚举；CSV 换行压成空格、列序固定。

* **同一条警告打印两遍**：`print_summary(stream=...)` 支持 CLI 捕获，不再 "先流式打一遍、再汇总打一遍"。

### 变更



* 目录模式 `run_pipeline(..., print_terminal=False)`；无 `.tex` 时用最大 `.log` 的 stem 推断 jobname；`_default_lang()` 读 `PYTEXLOGS_LANG`/`LANG`/locale。

* `print_summary` 支持分组截断（"… 还有 N 条"）与 `↳ 建议` 行。

* 公共 API 新增导出：`Hint`、`detect_missing_package`、`hint_for_entry`、`hint_for_text`、`filter_by_level`、`plan_default_steps`、`sniff_bib_tool`、`sniff_index_tool`。

### 测试



* 新增 `tests/test_050_features.py`（21 例）、`tests/test_hints_deep.py`（14 例）与 `tests/test_completion.py`（6 例）：报告落盘无 `.tmp`、旧 kwarg 兼容、步骤不重复、index 嗅探（含无 `.xdy` 回退）、引擎嗅探、单反斜杠匹配、缺宏包命令、缺图片 / 缺 bib 分类、hint 上下文替换、中英文 hint、多格式 severity 过滤、SARIF URI / 指纹、baseline 行号漂移、递归目录扫描、全局选项位置、同条警告只打一次、锁失败不写盘、报告失败无 `.tmp`、补全脚本；以及 Unicode / 引用 / 环境 / 缺 bib / 容量 / 致命错误等新建议。

* 全量：**162 passed, 1 skipped**。

## v0.4.0 - 2026-10-18

### 破坏性变更



* **最低 Python 版本提升到 3.15**：`requires-python` 从 `>=3.14` 改为 `>=3.15`；CI 矩阵由 `3.10–3.14` 收敛为 `3.15`（原矩阵与 `requires-python` 本就矛盾，3.10–3.13 的 job 无法安装本包）

* **状态文件格式升级到 schema v3，不兼容旧版**：`.pytexmk_refcache.json` 由 "扁平结构" 改为 "命名空间结构"。旧版 PyTeXLogs 读写新文件、或新版读旧文件，都会得到空的引用缓存（表现为 "首次运行，新增 N 篇"）。此取舍是为了让文件结构只有一种形态，避免长期维护双写逻辑

### 新增



* `ProjectStateStore`**：单文件多命名空间状态存储**（`pytexlogs.core.state`，已加入公共 API）


  * 解决的问题：多个工具共用一个状态文件时，"整文件覆写" 会导致后写者抹掉先写者。改造前 `RefChangeTracker.save_cache()` 就是整文件覆写，PyTeXMK 想持久化任何构建状态都会被冲掉

  * 做法：每个写入者只拥有自己的顶层键（`pytexlogs` / `pytexmk` / 第三方），写入时**读 - 改 - 写**，只替换自己命名空间内的键

  * **原子写**：同目录临时文件 + `os.replace`，Ctrl+C 中断不会留下半截 JSON

  * **轻量文件锁**：`O_CREAT | O_EXCL` 哨兵 + 超时降级（拿不到锁就跳过本次写入，最多退化为下次多编一轮，绝不阻塞或报错）；30 秒以上的陈旧锁会被自动清理

  * **容错**：文件缺失 / JSON 损坏 / 顶层非对象 /schema 版本不符，一律降级为空骨架，不删除文件、不中断主流程

  * 公共方法：`load` / `get_namespace` / `update_namespace` / `replace_namespace` / `get_build` / `update_build` / `get_refs` / `update_refs` / `clear`

### 变更



* `RefChangeTracker`**&#x20;改用&#x20;**`ProjectStateStore`：`load_cache()` / `load_cache_counts()` / `save_cache()` 读写 `pytexlogs.refs` 命名空间，不再整文件覆写。`self.cache_path` 保留以兼容外部读取路径

* `pytexlogs.__init__` 新增导出：`ProjectStateStore`、`PROJECT_STATE_FILENAME`、`SCHEMA_VERSION`、`StateFileCorrupted`

* `pyproject.toml`：`tool.ruff` 增加 `target-version = "py315"`；`tool.mypy.python_version` 改为 `"3.15"`；classifier 改为 `Python :: 3.15`

### 新增文件



* 状态文件结构（schema v3）：



```
{
  "schema_version": 3,
  "timestamp": "2026-10-18T13:59:04+08:00",
  "pytexlogs": { "refs": { "keys": [...], "key_counts": {...} } },
  "pytexmk":   { "build": { "fingerprint": "...", "artifacts": {...}, "sources": {...} } },
  "jobs":      { "main": { "updated_at": "..." } }
}
```

### 测试



* 新增 `tests/test_state_store.py`（19 例）：命名空间隔离、v2 丢弃、v3 自动升级、原子写无残留、锁释放、并发交替写、坏 JSON 降级、`clear()` 幂等

* 全量：**100 passed, 1 skipped**（Python 3.15.0）

* 端到端验证：`run_pipeline()` 写入 `pytexlogs.refs` 后，预先放在 `pytexmk.build` 里的数据原样保留



***

## v0.3.0 - 2026-08-04

### 架构重构



* 按功能模块重新组织代码：core/、parsers/、cli/、display/、exporters/、utils/

* 消除薄层转发层，简化调用链

* formatter 与 printer 分离为独立模块，支持 GUI/Web 输出

### Python 3.14 兼容性



* 移除所有 `from __future__` 兼容性残留

* 全面采用现代类型注解（`|` 联合类型）

* 使用 `datetime.UTC`、`slots=True` 等新特性

* requires-python 更新为 `>=3.14`

### 功能改进



* 10 种日志解析器功能完善（LaTeX、BibTeX、Biber、Makeindex、Xindy、Glossaries、Nomencl、PythonTeX、Minted、Asymptote）

* SARIF 导出符合 v2.1.0 规范

* Minted 解析器添加高亮计数检测

* Nomencl 解析器支持 Warning-- 格式

* LaTeX 解析器修复 assert 语句安全问题

* 参考文献追踪修复首次运行判断逻辑

* 报告加载添加异常处理

* 解析器注册冲突添加警告日志

### 代码质量



* ruff 检查通过，无 E/F 级别错误

* 类型注解完整

* 文档字符串清晰

## v0.2.0 - 2026-08-01

### FR-1: Public API 命名分层 + 兼容别名

新增 run\_pipeline / Manager / Registry / Report 四个高频短别名；run\_log\_pipeline 等旧名通过 DeprecationWarning 向后兼容；**all** 按「便捷 API / 解析器 / 数据结构 / 常量 / 解析器类 / 演示」六段注释清晰分层。

### FR-2: 类型注解完整补齐 + mypy --strict 通关

所有公共函数、私有变量、11 个 \*Parser 子类签名严格对齐 BaseLogParser；pyproject.toml \[tool.mypy] 配置 strict=true、python\_version="3.10"，mypy --strict src/pytexlogs 零错误。

### FR-3: 高阶便捷函数组（一行搞定常见场景）

新增 easy.py 五个顶层函数：parse\_log\_file（按后缀自猜 parser）、parse\_log\_text（captured\_outputs 场景）、parse\_auxdir（整辅助目录扫描）、filter\_severity（按严重度裁剪条目）、aggregate\_stats（category/level/parser 分组统计）。

### FR-4: 统计聚合 API

aggregate\_stats (obj, group\_by="category" | "level" | "parser") 接受 ParsedPipelineReport | list \[ToolResult]，返回直方图 dict，可直接用于 CLI 打印或可视化。

### FR-5: 三种结构化导出（JSON / CSV / SARIF）

在 \_report.py 新增 to\_json /to\_csv/to\_sarif 三个公共函数；SARIF 为 v2.1.0 最小子集，可直接喂 GitHub Code Scanning；CSV 严格表头 file,line,level,category,tool,text,hint,source\_path。

### FR-6: Entry Point 插件化机制

LogParserRegistry.get\_default\_registry () 首次构造时自动扫描 pytexlogs.parsers Entry Point 组；外部包可在自己 pyproject.toml 中注册自定义解析器，无需改动 pytexlogs 源码。

### FR-7: CLI（argparse）开箱即用

新增 pytexlogs = "pytexlogs.cli:main" 入口脚本，支持全局 --version /--lang/--format /--output/--severity /--root-file/--open /--editor 参数；退出码 0 = 无 error，1 = 有 error，2 = 参数 / IO 错。

### FR-8: 编辑器跳转打开能力

\--open + --editor auto|code|subl|nvim|gvim|custom:，自动按 VISUAL > EDITOR > code > subl > nvim > gvim 优先级选编辑器，失败仅 warning 不中断；支持 % f:% l 模板替换。

### FR-9: i18n 可插拔翻译（中英文摘要）

set\_summary\_language (lang, translate\_fn=None) 全局切换；CLI --lang zh/en 直接生效；translate\_fn 参数允许注入任意自定义翻译逻辑，无 gettext 依赖。

### FR-10: summary 子命令

pytexlogs summary \[LOG ...] 等价 check 但专注摘要输出，忽略退出码；检测到 rich 时用 rich.table 彩色表格，无 rich 退化为纯文本对齐。

### FR-11: export 子命令

pytexlogs export --format=json|csv|sarif LOG/DIR --output PATH 一步生成结构化报告；--output 缺省则打印到 stdout，方便 shell 管道。

### FR-12: filter\_severity 便捷过滤

filter\_severity (entries, min\_level=WARNING) 利用 LogLevel.**lt** 比较，一行保留 min\_level 以上条目，常用于 CI 告警筛选。

本次共实现 49 条公共 API；新增 check /summary/export /demo 四类 CLI 子命令；wheel 体积控制在 <= 70KB；requires-python>=3.10 提高 PyPI 覆盖率。

## v0.1.0 - 2026-07-30



* 新增：从 PyTeXMK v1.1.0 抽离日志解析子包为独立 PyPI 库 pytexlogs

* 改进：移除对 pytexmk.\* 的反向依赖，成为纯标准库可运行的包；独立库 logger 名改为 pytexlogs

* 测试：独立命名空间 B 验证（NFR-3）4 PASS，可单独解析 LaTeX/BibTeX 等日志