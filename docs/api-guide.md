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

print(pytexlogs.__version__)          # 0.6.6
```

导入是惰性的（0.6.5 起）：`import pytexlogs` 只加载 `version`，其余名字在首次访问时导入并缓存，`from pytexlogs import X` 与 `pytexlogs.X` 语义相同。

## 1. 解析单个日志

```python
parse_log_file(path, *, engine=None, root_file=None) -> ParsedLog
parse_log_text(text, *, engine="pdflatex", root_file=None) -> ParsedLog
```

- `engine` 不写时按后缀猜（`.log`→pdflatex，`.blg`→bibtex，`.ilg`→makeindex 等）；遇到 XeLaTeX/LuaLaTeX 日志可显式写 `engine="xelatex"`。
- `root_file` 是主 `.tex` 路径，供建议文案里的 `<主文件>` 占位符替换。

`LogEntry` 字段（`ParsedLog.entries` 的元素）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `level` | `LogLevel` | `ERROR < WARNING < INFO < TYPESET < FONT < GRAPHIC < PAGE` |
| `file` / `line` | `str` / `int` | 定位；缺失时 `file=""`、`line=0` |
| `text` | `str` | 单条消息正文（已规范化） |
| `rule_id` | `str \| None` | 稳定规则 ID（`overfull_hbox` 等），文案会变、ID 不变 |
| `line_end` / `page` / `metrics` / `context` | 可选 | 表格/图表类条目的补充定位 |
| `error_pos_text` | `str` | `! Undefined control sequence.` 的实际命令片段 |

`ParsedLog` 还带 `tool_name`、`category`、`importance`、`stats`、`raw_text`，以及 `errors()` / `warnings()` / `info()` / `by_level()` 快捷方法。

```python
from pytexlogs import LogLevel, filter_severity, parse_log_file

parsed = parse_log_file("Auxiliary/main.log", root_file="main.tex")
for entry in filter_severity(parsed.entries, min_level=LogLevel.WARNING):
    print(f"{entry.level.value:10} {entry.file}:{entry.line} {entry.text}")
```

`filter_severity` 保留 `entry.level <= min_level` 的条目（按上表顺序，`ERROR` 最严重）；`aggregate_stats(obj, *, group_by="category")` 支持 `category` / `level` / `parser` 三种聚合。

## 2. 扫描整个辅助目录

```python
parse_auxdir(jobname, auxdir, steps=None, captured_outputs=None, *, root_file=None) -> list[ToolResult]
```

`steps` 不写时按目录里实际存在的日志自动规划；`captured_outputs` 用于传入没有落盘的子进程文本（如 `{"biber": stdout}`）。`ToolResult` 带 `tool_name`、`category`、`entries`、`stats`（`ToolResultStats`）。

## 3. 端到端 pipeline

```python
run_pipeline(
    jobname=None, auxdir=None, steps=None, captured_outputs=None,
    ignore_patterns=None, project_config=None, root_file=None,
    write_report_file=False, report_path=None, print_terminal=None,
    ref_tracker_translate_fn=None, pytexmk_version=None, text_len_fn=None,
    ignore_specs=None, *,
    options=None, language=None, summary_max_entries=..., summary_width=None,
    show_hints=None, show_info=None, step_status=None, include_references=True,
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
| `print_terminal` | `None`/`True` 打印摘要，`False` 只返回报告（集成方自己排版时用） |
| `language` | `"zh"` / `"en"`，影响摘要与建议文案 |
| `summary_max_entries` | 每组最多展示条数；**省略 = 20，显式 `None` 或 `0` = 全量** |
| `summary_width` | 版式宽度，默认 74 列 |
| `show_hints` / `show_info` | 是否追加建议行 / 提示级条目（默认都 `False`） |
| `write_report_file` / `report_path` | 写 JSON 报告；`report_path` 不写时用 `{jobname}.pytexmk-report.json` |
| `include_references` | `False` 跳过 aux/bcf 引用跟踪与状态回写，适合“每次构建”的快速路径 |
| `pytexmk_version` | 报告里记录的调用方版本，默认 `"unknown"` |
| `text_len_fn` | 自定义显示宽度测量（终端中文宽度等） |

`project_config` 仅为兼容旧调用保留，传入会触发 `DeprecationWarning`；新代码用 `load_config()` + 显式参数。

返回值 `ParsedPipelineReport` 的关键字段：

| 字段 | 说明 |
| --- | --- |
| `pipeline` | `PipelineMeta`：`outcome`（`ok/fatal/no_output/truncated/unknown`）、`step_status`、`failed_steps`、`duration_ms`、`parse_failures`、`fls_file` 等 |
| `tool_results` | `list[ToolResultReport]`：每个工具的 `entries`、`stats`、`outcome`、`parse_exception` |
| `severity_counts` | `{tool: {level: count}}` |
| `references` | 引用增减（`added` / `removed` / `top_cited`），`include_references=False` 时为空 |
| `config_ignored` | 被 ignore 规则抑制的条目与原始计数 |
| `report_write` | `ReportWriteResult`：`attempted` / `path` / `error` |
| `to_parsed_logs()` | 还原成 `list[ParsedLog]`，可直接交给展示层 |

集成方标准写法（以构建工具为例）：

```python
from pytexlogs import run_pipeline

report = run_pipeline(
    jobname="main",
    auxdir="Auxiliary",
    root_file="main.tex",
    print_terminal=False,     # 自己排版，避免与 CLI 摘要在终端重复
    show_hints=True,
    language="zh",
    summary_width=90,
    include_references=False, # 每次构建的快速路径
)

print(report.pipeline.outcome)
for tool in report.tool_results:
    for entry in tool.errors():
        print(tool.tool_name, entry.rule_id, entry.file, entry.line, entry.text)
```

## 4. 项目配置（0.6.6 起公开）

```python
load_config(explicit=None, *, no_config=False, cwd=None, lang="zh") -> Config
```

发现顺序与 CLI 一致：从 `cwd` 向上找 `pytexlogs.toml`（优先），其次 `pyproject.toml` 里的 `[tool.pytexlogs]`，遇到 `.git` 停止。`explicit` 指定文件时不做发现；`no_config=True` 直接返回空 `Config`。`lang` 只影响**错误/警告文案**语言，不改变配置内容。

`Config` 字段：`path`、`lang`、`width`、`severity`、`fail_on`、`baseline`、`ignore`（`tuple[IgnoreSpec, ...]`）、`max_entries`、`max_warnings`、`max_rule`、`max_non_error`、`warnings`（未知键等提示）。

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
    ignore_specs=cfg.ignore,                 # 与 CLI 同一套过滤
    language=cfg.lang or "zh",
    summary_width=cfg.width,
    summary_max_entries=cfg.max_entries,     # None/0 都是全量
)
```

参数优先级固定为：**显式参数 > `options` > `project_config` > 默认值**。`Config()` 的空 `ignore` 不会覆盖调用方显式传入的 `ignore_patterns`。

## 5. 报告与基线比对

```python
write_report(report, path) -> Path | None      # 原子写；失败返回 None，不留临时文件
load_report(path) -> ParsedPipelineReport      # 高 schema_version 只警告
```

基线比对的思路：两侧都用 `load_report` 读回来，按 `rule_id` 匹配（缺失时回退 `(level, file, text)` 文本键）：

```python
from pytexlogs import load_report

def key(entry):
    return entry.rule_id or f"{entry.level}|{entry.file}|{entry.text.strip()}"

old = {(e.rule_id or e.text) for t in load_report("build/base.json").tool_results for e in t.entries}
new = {(e.rule_id or e.text) for t in load_report("build/now.json").tool_results for e in t.entries}
print("新增：", sorted(new - old))
```

CLI 的 `--baseline` 额外兼容 `export --format json` 的列表形状（没有 `rule_id`，只能按文本比对），并向 stderr 提示；库层没有这层兼容，`load_report` 只接受完整报告。

## 6. 展示层复用

```python
render_summary(records, ..., language=None, max_entries=None, show_hints=False,
               hint_style="brief", show_footer=True, width=None, top_boxes=0, ...) -> RenderSummary
print_summary(records, *, console=None, policy=ColorPolicy.AUTO, sink="auto",
              stream=None, ...) -> RenderSummary
format_summary_plain(summary) -> str
format_summary_markup(summary) -> str
format_summary_ansi(summary, *, color=True) -> str
format_footer(has_errors=False, *, language=None) -> str
set_summary_language(lang, /, *, translate_fn=None) -> None
log_editor_jumps(entries, logger=None, level=logging.INFO) -> None
format_editor_jumps(entries) -> list[str]
```

- 展示层分三层：`render_summary` 是纯渲染器（不打印、不碰控制台），产物是 `RenderSummary`；`print_summary` 只做渲染 + 选 sink 落地（`console` / `plain` / `logger` / `auto`）；`format_summary_plain/markup/ansi` 把摘要拼成字符串（纯文本 / rich markup / ANSI 转义色）。
- `render_summary` / `print_summary` 接受 `ParsedLog` / `ToolResultReport` / `ToolResult` / `LogEntry` / `ReportEntry` 或上述列表；`max_entries=None/0` 全量，负数按全量兜底。
- 注入自己的 rich Console：`print_summary(records, console=my_console, sink="console", policy=ColorPolicy.NEVER)`；库不替换任何全局。
- `format_footer(language=...)` 只在本次调用内覆盖语言，返回前恢复上下文（含注入的 `translate_fn`），适合“摘要一种语言、页脚另一种语言”的集成场景。
- `set_summary_language` 影响**当前上下文**（线程/协程隔离），是 `format_footer()` 不带参数时的语言来源。

```python
from pytexlogs import format_footer, format_summary_plain, print_summary, set_summary_language

set_summary_language("en")
summary = print_summary(report.to_parsed_logs(), language="en", show_hints=True, max_entries=5)
print(format_summary_plain(summary))
print(format_footer(has_errors=True, language="en"))
```

## 7. 导出

```python
to_json(obj, *, min_level=None, include_hints=True, language=None, **json_kwargs) -> str
to_csv(obj, *, min_level=None, language=None, include_hints=True) -> str
to_sarif(obj, *, min_level=None, include_hints=True, language=None, rule_id_style="rule") -> dict
```

- `obj` 支持 `ParsedPipelineReport` / `ParsedLog` / `list[ToolResult]` / `list[LogEntry]` / 单条 `LogEntry`。
- `include_hints=False` 省掉逐条建议计算，大日志导出明显更快。
- `to_sarif(rule_id_style="level")` 保留 0.6.5 之前 `pytexlogs/{level}` 的旧 `ruleId`，供尚未迁移的消费者过渡；默认 `"rule"` 用稳定规则 ID，Code Scanning 才能按问题类型分组和豁免。
- CSV 以 `= + - @` 开头的文本会加 `'` 前缀，防止表格软件当公式执行。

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
    for entry in tool.errors() + tool.warnings():
        hint = hint_for_entry(entry, jobname="main", tool_name=tool.tool_name, language="zh")
        if hint:
            print(entry.text[:60], "->", hint.brief or hint.text, hint.commands)
```

## 9. 项目状态

```python
ProjectStateStore(auxdir, jobname=None, *, filename=".pytexmk_refcache.json", lock_timeout=...)
```

命名空间隔离 + 原子写 + 可选文件锁；`load()` 返回完整字典，`get_namespace(name)` / `update_namespace(name, **kwargs)` / `replace_namespace` / `remove_namespace` / `clear` 返回 `bool`（写成功与否）。

```python
from pytexlogs import ProjectStateStore

store = ProjectStateStore("Auxiliary", jobname="main")
build = store.get_namespace("mybuild").get("build", {})
store.update_namespace("mybuild", build={"fingerprint": "abc123"})
```

约定：状态文件按 `auxdir` 定位，同一 auxdir 下的多个 jobname 共享一份文件；schema 版本不符时 `load()` 返回空骨架并拒绝覆盖写盘，不要绕过它直接写 JSON。

## 10. 兼容与陷阱

- **0 就是全量**：`--max-entries 0`、`max_entries = 0`、`summary_max_entries=0`、`print_summary(max_entries=0)` 四处同义；负数在 CLI / 配置层报错，库层按全量兜底。
- **省略 vs 显式 None**：`run_pipeline` 的 `summary_max_entries` 省略时为 20，显式 `None` 为全量，靠内部哨兵区分，不能用 `0` 当“未指定”。
- **ignore 优先级**：`ignore_specs` > `ignore_patterns` > `project_config`（已弃用）> `Config.ignore`（仅当显式传入 `Config` 时）。
- **引用跟踪只跑一次**：`include_references=True` 会写引用状态；同一进程里先跑构建再跑 `-r`，构建那次应传 `False`，否则 diff 基线被提前消费。
- **解析缓存**：缓存键包含 `version` 与 `CACHE_SCHEMA`，升级版本或条目结构变化会自动失效，不会读到旧解析结果。
- **`rich` 是可选依赖**：没装时自动退回纯文本输出，不要假设 `rich` 一定存在。
- **自定义解析器**：`LogParserRegistry` / `LogParserSpec` / `load_entry_points` 是扩展入口，注册后 `parse_log_file(engine=...)` 就能识别。

## 11. 版本变化（集成方需要知道的）

| 版本 | 变化 |
| --- | --- |
| 0.6.5 | 顶层导出改为 PEP 562 惰性加载；`run_pipeline` 参数优先级固定为显式 > `options` > `project_config` |
| 0.6.6 | `Config` / `ConfigError` / `IgnoreSpec` / `load_config` 进入 `__all__`；`format_footer(language=...)`；`max_entries` 配置项（0 = 不限制）；`summary_max_entries=0` 与 CLI 同义 |
| Unreleased | `ParseError` 进入 `__all__`；`format_summary_ansi(summary, *, color=True)`；终端色板对齐 PyTeXMK 基础 ANSI 命名色（等级符号版式不变） |

迁移提示：0.4/0.5 的 `tex_engine` / `tex_output` / `bibtex_output` 等旧位置参数已删除，统一用 `steps` + `captured_outputs`；`write_report` 旧名保留为兼容别名。
