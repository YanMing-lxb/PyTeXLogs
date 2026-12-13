# pytexlogs API 调用指引

把 pytexlogs 当**库**用（而不是命令行）时的调用方式。面向集成方：构建工具、编辑器插件、CI 脚本。

- 要求 Python 3.15+（`tomllib` 为标准库、默认 UTF-8 行为）。
- 所有外部调用只走 `from pytexlogs import ...`；`__all__` 是唯一契约，下划线模块和子模块路径都属于内部实现。
- CLI 的退出码（0/1/2）只属于命令行，库函数用返回值或异常表达结果，不会调用 `sys.exit`。

## 0. 三条最快路径

| 目标 | 入口 | 返回 |
| --- | --- | --- |
| 解析单个 `.log` / `.blg` / `.ilg` | `parse_log_file(path)` | `ParsedLog` |
| 扫描整个辅助目录 | `parse_auxdir(jobname, auxdir)` | `list[ToolResult]` |
| 端到端（解析 → 过滤 → 汇总 → 报告） | `run_pipeline(...)` | `ParsedPipelineReport` |

```python
import pytexlogs

print(pytexlogs.__version__)          # 0.6.7
```

导入是惰性的：`import pytexlogs` 只加载版本模块，其余名字在首次访问时导入并缓存，`from pytexlogs import X` 与 `pytexlogs.X` 语义相同。

## 1. 解析单个日志

```python
parse_log_file(path, *, engine=None, root_file=None) -> ParsedLog
parse_log_text(text, *, engine="pdflatex", root_file=None) -> ParsedLog
```

- `engine` 不写时按后缀选解析器；`.blg` 先嗅探 bibtex/biber、`.ilg` 在 makeindex/xindy 间嗅探，同名 `.bcf` 可作 biber 兜底；`.log` 默认 pdflatex，遇到 XeLaTeX/LuaLaTeX 日志可显式写 `engine="xelatex"`。
- `root_file` 是主 `.tex` 路径，供建议文案里的 `<主文件>` 占位符替换。

`LogEntry` 字段（`ParsedLog.entries` 的元素；全仓只有这一个条目模型）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `level` | `LogLevel` | `ERROR < WARNING < INFO < TYPESET < FONT < GRAPHIC < PAGE` |
| `file` / `line` | `str` / `int` | 定位；缺失时 `file=""`、`line=0` |
| `text` | `str` | 单条消息正文（已规范化） |
| `rule_id` | `str \| None` | 稳定规则 ID（`overfull_hbox` 等），文案会变、ID 不变 |
| `line_end` / `page` / `metrics` / `context` | 可选 | 表格/图表类条目的补充定位 |
| `error_pos_text` | `str` | `! Undefined control sequence.` 的实际命令片段 |

`ParsedLog` 还带 `tool_name`、`category`、`importance`、`stats`、`raw_text`，以及 `errors` / `warnings` / `info` 属性（`@property`，返回条目列表）与 `by_level()` 方法。

```python
from pytexlogs import LogLevel, filter_severity, parse_log_file

parsed = parse_log_file("Auxiliary/main.log", root_file="main.tex")
for entry in filter_severity(parsed.entries, min_level=LogLevel.WARNING):
    print(f"{entry.level.value:10} {entry.file}:{entry.line} {entry.text}")
```

`filter_severity` 保留 `entry.level <= min_level` 的条目（按上表顺序，`ERROR` 最严重）。

## 2. 扫描整个辅助目录

```python
parse_auxdir(jobname, auxdir, steps=None, captured_outputs=None, *, root_file=None) -> list[ToolResult]
```

`steps` 不写时按目录里实际存在的日志自动规划；`captured_outputs` 用于传入没有落盘的子进程文本（如 `{"biber": stdout}`）。`ToolResult` 带 `tool_name`、`category`、`entries`、`stats`（`ToolResultStats`）。

## 3. 端到端 pipeline

```python
run_pipeline(
    jobname=None, auxdir=None, steps=None, captured_outputs=None,
    ignore_patterns=None, root_file=None,
    write_report_file=False, report_path=None, print_terminal=None,
    ref_translate_fn=None, caller_version=None, text_len_fn=None,
    ignore_specs=None, *,
    options=None, language=None, summary_max_entries=..., summary_width=None,
    show_hints=None, show_info=None, step_status=None, include_references=True,
    summary_renderer=None,
) -> ParsedPipelineReport
```

常用参数：

| 参数 | 用途 |
| --- | --- |
| `jobname` / `auxdir` / `root_file` | 定位 `jobname.log`、`jobname.aux/.bcf/.fls` |
| `captured_outputs` | 纯文本输出（`biber`、`makeindex` 等），key 为 step 名 |
| `steps` | 只解析指定步骤；不写则按产物规划 |
| `ignore_specs` | 忽略规则（`IgnoreSpec` 元组或带同名属性的对象） |
| `ignore_patterns` | 纯文本正则集合，旧快捷方式；优先级低于 `ignore_specs` |
| `print_terminal` | 旧调用兼容形参；是否真正出摘要取决于是否注入了 `summary_renderer`，core 自身不拉起展示层 |
| `summary_renderer` | 可选摘要渲染回调：core 把数据与配置封装为 `SummaryRenderRequest` 传给回调，自身不 import display；回调为 `None` 时不渲染、`render_ms` 保持 0 |
| `language` | `"zh"` / `"en"`，影响摘要与建议文案 |
| `summary_max_entries` | 每组最多展示条数；**省略 = 20，显式 `None` 或 `0` = 全量** |
| `summary_width` | 版式宽度，默认 74 列 |
| `show_hints` / `show_info` | 是否追加建议行 / 提示级条目（默认都 `False`） |
| `write_report_file` / `report_path` | 写 JSON 报告；`report_path` 不写时用 `{jobname}.pytexlogs-report.json` |
| `include_references` | `False` 跳过 aux/bcf 引用跟踪与状态回写，适合“每次构建”的快速路径 |
| `caller_version` | 调用方（上层工具）注入自己的版本号；库不填自身版本，默认 `"unknown"` |
| `text_len_fn` | 自定义显示宽度测量（终端中文宽度等） |

`options` 是内部 `PipelineOptions`（`ignore_specs` / `language` / `summary_width` /
`summary_max_entries` / `show_hints` / `show_info` / `ref_translate_fn`），优先级固定为：
**显式参数 > `options` > 默认值**；它不是顶层公共 API。

返回值 `ParsedPipelineReport` 的关键字段：

| 字段 | 说明 |
| --- | --- |
| `pipeline` | `PipelineMeta`：`outcome`（`ok/fatal/no_output/truncated/unknown`）、`step_status`、`failed_steps`、`duration_ms`、`parse_failures`、`fls_file` 等 |
| `tool_results` | `list[ToolResultReport]`：每个工具的 `entries`、`stats`、`outcome`、`parse_exception` |
| `severity_counts` | `{tool: {level: count}}` |
| `references` | 引用增减计数（`tracked` / `total` / `added_count` / `removed_count` / `unchanged_count`），`include_references=False` 时为空骨架 |
| `config_ignored` | 被 ignore 规则抑制的条目与原始计数 |
| `report_write` | `ReportWriteResult`：`attempted` / `path` / `error` / `ok` |

集成方标准写法（以构建工具为例）：

```python
from pytexlogs import run_pipeline

report = run_pipeline(
    jobname="main",
    auxdir="Auxiliary",
    root_file="main.tex",
    print_terminal=False,     # 不注入 summary_renderer，core 不自行打印摘要
    show_hints=True,
    language="zh",
    summary_width=90,
    include_references=False, # 每次构建的快速路径
)

print(report.pipeline.outcome)
for tool in report.tool_results:
    for entry in tool.errors:
        print(tool.tool_name, entry.rule_id, entry.file, entry.line, entry.text)
```

## 4. 项目配置（0.6.6 起公开）

```python
load_config(explicit=None, *, no_config=False, cwd=None, lang="zh") -> Config
find_config_file(cwd=None) -> Path | None
config_fingerprint(path) -> tuple[str, int, int]
```

发现顺序与 CLI 一致：从 `cwd` 向上找 `pytexlogs.toml`（优先），其次 `pyproject.toml` 里的 `[tool.pytexlogs]`，遇到 `.git` 停止。`explicit` 指定文件时不做发现；`no_config=True` 直接返回空 `Config`。`lang` 只影响**错误/警告文案**语言，不改变配置内容。`find_config_file` 只定位、不解析校验，找不到返回 `None`。`config_fingerprint(path)` 是纯 stat 指纹 `(路径字符串, st_mtime_ns, st_size)`，`None` / 不存在 / stat 失败返回 `("", 0, 0)`；调用方用它做缓存失效，缓存表及其生命周期由调用方持有。

`Config` 字段：`path`、`lang`、`width`、`severity`、`fail_on`、`baseline`、`ignore`（`tuple[IgnoreSpec, ...]`）、`max_entries`、`max_warnings`、`max_rule`、`max_non_error`、`warnings`（未知键等提示）。归一出口：

- `cfg.ignore_specs`：`ignore` 的语义别名；
- `cfg.pipeline_kwargs()`：只产出 `run_pipeline` 消费的键（`ignore_specs` / `language` ← `lang` / `summary_width` ← `width` / `summary_max_entries` ← `max_entries`），未配置的键不写入，避免覆盖调用方显式参数；
- `cfg.unsupported_fields()`：配置里存在但 pipeline 不消费的字段（`severity` / `fail_on` / `baseline` / `max_warnings` / `max_rule` / `max_non_error` 等），归 CLI / 门禁层解读。

配置非法抛 `ConfigError`（`ValueError` 子类）；`max_entries` 与 `--max-entries` 同义，`0` 表示不限制。

解析/反序列化阶段的预期内失败（基线或报告结构非法等）抛 `ParseError`（`ValueError` 子类）；既有 `except ValueError` 调用方无需改动，类型错误仍为 `TypeError`。

```python
from pytexlogs import ConfigError, load_config, run_pipeline

try:
    cfg = load_config(lang="zh")
except ConfigError as exc:
    raise SystemExit(f"配置错误：{exc}")

report = run_pipeline(
    jobname="main",
    auxdir="Auxiliary",
    print_terminal=False,
    **cfg.pipeline_kwargs(),                # ignore_specs / language / summary_width / summary_max_entries
)
```

参数优先级固定为：**显式参数 > `options` > 默认值**；配置文件的忽略规则经 `cfg.pipeline_kwargs()` 折成 `ignore_specs` 传入。

## 5. 报告与基线比对

```python
write_report(report, path) -> Path | None      # 原子写；失败返回 None，不留临时文件
load_report(path) -> ParsedPipelineReport      # 旧版本/旧形状直接拒绝
run_persisted_report(..., *, write_report_file=None, preserve_on_unavailable=True,
                     report_path=None) -> ParsedPipelineReport
```

`run_persisted_report` 是编排型入口：先以不落盘方式跑 `run_pipeline`，再按日志可用性决定是否写报告。`write_report_file` 不为 `True` 时不写盘；日志可用时原子写盘，失败保留旧文件；日志不可用且 `preserve_on_unavailable=True` 时不落盘、磁盘旧报告原样保留，置 `False` 则按无条件语义写盘。其余参数与 `run_pipeline` 同名透传。底层 `run_pipeline`（纯解析）与 `write_report`（原子写）原语保持不变；`report.report_write.ok` 仍是唯一成功判据，库不主动删除任何报告文件。

报告 schema 版本见 `core.models.REPORT_SCHEMA_VERSION`（当前为 4）；默认报告文件名模板为
`core.models.REPORT_FILENAME_TEMPLATE`（`{jobname}.pytexlogs-report.json`）。`load_report` 只接受
`--write-report` 生成的完整报告（含 `tool_results` 与 `schema_version`）：

- 缺 `schema_version`、`schema_version` 非法，或低于当前版本 → 抛 `ParseError`；
- 顶层为 JSON 数组 / 标量、缺少 `tool_results` → 抛 `ParseError`；
- 高于当前版本只给警告，部分字段可能被忽略；
- `export --format json` 的列表形状（顶层只有 `results`）**不再兼容**，不能作为 baseline。

baseline 比对的思路：两侧都用 `load_report` 读回来，按 `rule_id` 匹配（缺失时回退 `(level, file, text)` 文本键）：

```python
from pytexlogs import load_report

def key(entry):
    return entry.rule_id or f"{entry.level}|{entry.file}|{entry.text.strip()}"

old = {(e.rule_id or e.text) for t in load_report("build/base.json").tool_results for e in t.entries}
new = {(e.rule_id or e.text) for t in load_report("build/now.json").tool_results for e in t.entries}
print("新增：", sorted(new - old))
```

### 报告条目视图与 issue 序列化

```python
# ToolResultReport / ParsedPipelineReport 上的标准视图（返回 LogEntry）
report.sorted_entries() -> list[LogEntry]
report.iter_sorted_entries() -> Iterable[tuple[ToolResultReport, LogEntry]]  # 排序且保留工具上下文
report.entries_by_level(level) -> list[LogEntry]
report.grouped_by_tool() -> list[ToolResultReport]      # 副本，改动不影响报告内部
report.parsed_logs(entries=None) -> list[ParsedLog]     # 按工具分组还原；传子集条目时按归属过滤
report.iter_entries() -> Iterable[tuple[ToolResultReport, LogEntry]]
report.severity_totals -> dict[str, int]                # 跨类别等级合计 + total；只读派生，不入 JSON

report_to_issues(obj, *, max_entries=None, min_level=None) -> list[dict]
```

- 视图只读、不复制条目；返回的列表是新列表，追加/筛选不会改坏报告内部状态。
- `report_to_issues` 只接受 `ParsedPipelineReport` / `ToolResultReport` / `ToolResult` / `ParsedLog` / `LogEntry` 或其列表；传入 dict / 字符串 / None 等其它类型抛 `TypeError`。处理顺序：先按 `min_level` 过滤 → 再按严重度/文件/行号排序 → 最后按 `max_entries` 截断。issue 视图固定 `level/file/line/text/rule_id`，正文单行归一，`rule_id` 为空省略该键。序列化器不重跑 hints 兜底，`rule_id` 应在报告构造阶段预填。
- 元数据派生访问器：`report.is_available` / `report.is_complete` 直通 `pipeline`；`pipeline.parse_failure_steps()` / `pipeline.parse_failures_text()`；`ParseFailure.short_text()`。
- `severity_totals` 跨类别统计全部等级条目数与 `total`，由条目实时派生；它是只读属性而非 dataclass 字段，`report_to_dict` / 写盘 JSON 不输出。键集合固定为全部 `LogLevel.value` 加 `total`，是跨类别的扁平合计，消费方无需再按 `severity_counts` 二次分桶；按类别分桶的 `severity_counts` 契约不变。
- `parsed_logs(entries=...)` 传子集时按条目所属工具归属过滤还原，不属于本报告的条目被跳过；`entries=None` 为全量现状。
- `ParsedPipelineReport` 是纯数据快照：同一报告可多次渲染、写盘或导出，不会反向触发 pipeline 重跑；进程内 memo 只缓存未改动日志的解析结果，不缓存报告本身。

## 6. 展示层复用

```python
render_summary(records, ..., language=None, max_entries=None, show_hints=False,
               hint_style="brief", show_footer=True, width=None, top_boxes=0, ...) -> RenderSummary
print_summary(records, *, console=None, policy=ColorPolicy.AUTO, sink="auto",
              stream=None, ...) -> RenderSummary
format_summary_plain(summary) -> str
format_summary_markup(summary) -> str
format_summary_ansi(summary, *, color=True, console=None) -> str
format_footer(has_errors=False, *, language=None) -> str
format_diagnostic_notice(report, *, language=None) -> list[str]
render_diagnostic_notice(report, *, language=None) -> list[RenderLine]
set_summary_language(lang, /, *, translate_fn=None) -> None
```

- 展示层分三层：`render_summary` 是纯渲染器（不打印、不碰控制台），产物是 `RenderSummary`；`print_summary` 只做渲染 + 选 sink 落地（`console` / `plain` / `logger` / `auto`）；`format_summary_plain/markup/ansi` 把摘要拼成字符串（纯文本 / rich markup / ANSI 转义色）。
- `render_summary` / `print_summary` 接受 `ParsedLog` / `ToolResultReport` / `ToolResult` / `LogEntry` 或上述列表；`max_entries=None/0` 全量，负数按全量兜底。
- 注入自己的 rich Console：`print_summary(records, console=my_console, sink="console", policy=ColorPolicy.NEVER)`；库不替换任何全局。`format_summary_ansi(..., console=my_console)` 传入已建 Console 时行直接落到该 console，颜色策略由它自己决定（库不再二次套用 `NO_COLOR` / `FORCE_COLOR` / TTY 探测），返回空串；不传时维持自建内存流路径。
- `format_diagnostic_notice` / `render_diagnostic_notice` 统一构造「日志不可用/不完整、解析失败步骤、构建结局」提示行；完整可用的报告返回空列表，可用 `language=` 单次覆盖中/英。
- `format_footer(language=...)` 只在本次调用内覆盖语言，返回前恢复上下文（含注入的 `translate_fn`），适合“摘要一种语言、页脚另一种语言”的集成场景。
- `set_summary_language` 影响**当前上下文**（线程/协程隔离），是 `format_footer()` 不带参数时的语言来源。

```python
from pytexlogs import format_footer, format_summary_plain, render_summary, set_summary_language

set_summary_language("en")
records = [tool.to_parsed_log(entries=tool.sorted_entries()) for tool in report.tool_results]
summary = render_summary(records, language="en", show_hints=True, max_entries=5, show_footer=False)
print(format_summary_plain(summary))
print(format_footer(has_errors=True, language="en"))
```

## 7. 导出（JSON）

```python
to_json(obj, *, min_level=None, include_hints=True, language=None, **json_kwargs) -> str
```

- `obj` 支持 `ParsedPipelineReport` / `ParsedLog` / `list[ToolResult]` / `list[ToolResultReport]` / `list[LogEntry]` / 单条 `LogEntry`。
- `include_hints=False` 省掉逐条建议计算，大日志导出明显更快。
- 可选 `language`：默认中文；`language="en"` 时 hint 的 `text` 用英文（英文缺失回退中文），`text`/`text_en` 双字段仍保留。

### 序列化两视图（`exporters/json.py`）

条目序列化只有一个出口 `entry_to_dict(entry, *, view="full" | "issue")`：

- `full`：`level` 投影为字符串；`file/line/text/error_pos_text` 用非空默认；`rule_id/line_end/page/context` 为 `None` 出 `null`；`metrics` 为 `None` 时省略该键。
- `issue`：`level/file/line/text` + 可选 `rule_id`（缺失省略），正文单行归一。`report_to_issues` 即按 `issue` 视图逐条产出列表；`report_to_dict`（完整报告快照）内部对条目统一走 `full` 视图。这两个函数属于 `exporters.json` 内部模块，不在顶层公共 `__all__` 中。

## 8. 建议与规则

```python
hint_for_entry(entry, *, jobname=None, root_file=None, language=None, tool_name=None) -> Hint | None
hint_for_text(text, *, jobname=None, root_file=None, language=None, tool_name=None) -> Hint | None
detect_missing_package(text) -> str | None
level_from_value(value) -> LogLevel
```

`Hint` 字段：`text` / `text_en`、`brief` / `brief_en`、`commands` / `commands_en`、`kind`、`rule_id`。`language="en"` 时优先英文，缺失回退中文。

`tool_name` 决定规则作用域：Biber 的 `WARN -` 不应命中 LaTeX 警告规则，传入 `tool_name` 可避免跨工具误匹配。

```python
from pytexlogs import hint_for_entry

for tool in report.tool_results:
    for entry in tool.errors + tool.warnings:
        hint = hint_for_entry(entry, jobname="main", tool_name=tool.tool_name, language="zh")
        if hint:
            print(entry.text[:60], "->", hint.brief or hint.text, hint.commands)
```

## 9. 项目状态

```python
ProjectStateStore(auxdir, jobname=None, *, filename=".pytexlogs-state.json", lock_timeout=...)
```

命名空间隔离 + 原子写 + 可选文件锁；`load()` 返回完整字典；只读入口 `get_namespace(name)` / `get_section(namespace, section)` 返回字典（缺失或类型异常为空字典）；写入入口 `update_namespace(name, **kwargs)` / `update_section(namespace, section, **kwargs)` / `replace_namespace` / `remove_namespace` 返回 `bool`（写成功与否）。`get_section` 是与 `update_section` 对称的只读直读入口，省掉两段链。

```python
from pytexlogs import ProjectStateStore

# 外部工具（如 pytexmk）只在自己的顶层命名空间键下读写，不碰 pytexlogs 段。
store = ProjectStateStore("Auxiliary", jobname="main")
build = store.get_section("pytexmk", "build")   # 缺失/类型异常返回空字典
build["fingerprint"] = "abc123"
store.update_section("pytexmk", "build", **build)
```

约定：状态文件按 `auxdir` 定位，同一 auxdir 下的多个 jobname 共享一份文件；schema 版本不符时 `load()` 返回空骨架并拒绝覆盖写盘，不要绕过它直接写 JSON。

## 10. 兼容与陷阱

- **0 就是全量**：`--max-entries 0`、`max_entries = 0`、`summary_max_entries=0`、`print_summary(max_entries=0)` 四处同义；负数在 CLI / 配置层报错，库层按全量兜底。
- **省略 vs 显式 None**：`run_pipeline` 的 `summary_max_entries` 省略时为 20，显式 `None` 为全量，靠内部哨兵区分，不能用 `0` 当“未指定”。
- **ignore 优先级**：`ignore_specs` > `ignore_patterns`；`Config.ignore` 由 CLI 适配层折成 `ignore_specs` 传入。
- **引用跟踪只跑一次**：`include_references=True` 会写引用状态；同一进程里先跑构建再跑 `-r`，构建那次应传 `False`，否则 diff 基线被提前消费。
- **解析缓存**：缓存键包含 `version` 与 `CACHE_SCHEMA`，升级版本或条目结构变化会自动失效，不会读到旧解析结果。
- **`rich` 是可选依赖**：没装时自动退回纯文本输出，不要假设 `rich` 一定存在。
- **自定义解析器**：`LogParserRegistry` / `LogParserSpec` / `load_entry_points` 是扩展入口，注册后 `parse_log_file(engine=...)` 就能识别。

## 11. 版本变化（集成方需要知道的）

| 版本 | 变化 |
| --- | --- |
| 0.6.5 | 顶层导出改为 PEP 562 惰性加载；`run_pipeline` 参数优先级固定为显式 > `options` > 默认值 |
| 0.6.6 | `Config` / `ConfigError` / `IgnoreSpec` / `load_config` 进入 `__all__`；`format_footer(language=...)`；`max_entries` 配置项（0 = 不限制）；`summary_max_entries=0` 与 CLI 同义 |
| 0.6.7 (breaking) | 单一 `LogEntry` 模型（移除旧报告层条目模型）；报告 schema 升至 4，旧版本/列表形状报告直接拒绝；砍 CSV/SARIF 导出、editor 跳转、`cache`/`doctor`/`completion`/`demo` 附属命令；控制台只走显式 `console=` 注入，无模块级全局；按 `base / config / core / parsers / display / exporters / cli` 分层重组；去调用方品牌耦合：状态文件改名 `.pytexlogs-state.json`，默认报告改名 `{jobname}.pytexlogs-report.json`，字段 `pytexmk_version` 更名 `caller_version`（调用方注入自己的版本，库不填自身版本），删除状态存储 `get_build` / `update_build` / `clear` 专用 helper（改用通用 `update_section` 与命名空间方法），删除 `run_pipeline(project_config=...)` 兼容通道 |

迁移提示：0.4/0.5 的 `tex_engine` / `tex_output` / `bibtex_output` 等旧位置参数已删除，统一用 `steps` + `captured_outputs`。

## 附：内部模块路径参考

公共名只走顶层 `__all__`；下列子模块路径仅供阅读源码与定向测试参考，不构成外部契约：

- `base/`：`errors.py`（`PyTeXLogsError` 基类）、`version.py`、`i18n.py`、`console.py`
- `config/`：`model.py`（`Config` / `IgnoreSpec` / `ConfigError`）、`schema.py`（纯校验）、`loader.py`（发现/加载）
- `core/`：`models.py`（条目/容器/元数据）、`hints.py`、`cache.py`（解析缓存，旧 `parse_cache.py`）、`refs.py`（引用跟踪，旧 `reftracker.py`）、`engine.py`、`report.py`（基线过滤/装配/去重键）、`budget.py`（预算评估）、`paths.py`（项目目录与 jobname 发现）、`fls.py`（FLS 索引）、`state.py`、`stats.py` 等
- `display/`：`model.py` / `renderer.py` / `sinks.py` / `printer.py` / `formatter.py` / `sections.py`（多 job 分组视图）
- `exporters/json.py`：唯一 JSON 出口（`full` / `issue` 两视图）
- `cli/`：`bootstrap.py`（引导/console）、`args.py`（解析器）、`views.py`（双语文案）、`main.py`（路由）、`_adapters.py`（argv/配置优先级/退出码判定）、`_pipeline.py`（收集→基线→ignore→severity 管线）、`_summary.py`（文本/JSON 渲染）、`commands/`（`check.py` / `summary.py` / `export.py` / `explain.py` / `diff.py`）
