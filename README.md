# PyTeXLogs

**LaTeX 工具链日志解析库** · 零硬依赖 · 可嵌入任意 Python 工具链 · 同时提供 CLI 与公共 API

PyTeXLogs v0.6.7 解析 LaTeX（pdflatex / xelatex / lualatex）、BibTeX、Biber、
Makeindex / xindy、Glossaries、Nomencl、PythonTeX、Minted、Asymptote 等工具的日志，
产出结构化条目、可执行建议与 JSON 报告。

## 目录

- [安装](#安装)
- [应用价值](#应用价值)
- [快速开始](#快速开始--3-段复制粘贴)
  - [3.1 解析单个日志并打印摘要](#31-解析单个日志并打印摘要)
  - [3.2 CLI 一行使用](#32-cli-一行使用)
  - [3.3 退出码、baseline 与参数错误](#33-退出码baseline-与参数错误)
  - [3.4 Entry Point 自定义 ChkTeX parser](#34-entry-point-自定义-chktex-parser)
- [库级入口对照](#库级入口对照run_pipeline-vs-logparsermanagerrun)
- [库级 vs CLI 摘要默认值](#库级-vs-cli-摘要默认值)
- [公共 API 索引](#公共-api-索引)
- [插件化 · Entry Point 扩展](#插件化--entry-point-扩展)
- [包内分层](#包内分层)
- [链接](#链接)

## 安装

```bash
# 推荐：uv 项目内添加
uv add pytexlogs

# 或 pip
pip install pytexlogs

# 可选增强：rich 美化终端表格
uv add pytexlogs[rich]

# 仅 CLI：作为全局工具安装
uv tool install --python 3.15 pytexlogs
```

## 应用价值

| 场景 | 目标用户 | 今日痛点 | PyTeXLogs 的解法 |
|---|---|---|---|
| **本地 CLI 诊断** | 普通 LaTeX 作者 | `pdflatex` 输出几百行，错误在末尾 | `pytexlogs check main.log` 一行摘要 + Hint，退出码=1 |
| **工具链二次开发** | latexmk / tectonic / arara 封装者 | 已有工具不诊断，重写 10 套 parser 成本高 | `parse_auxdir` 一行拿全结果，`run_pipeline` 一体化到报告 |
| **CI 质量门禁** | 科研论文仓库 / 团队文档 | CI 日志长，错误沉底 | `check --max-warnings` / `--max-non-error` / `--max-rule` 预算门禁，`diff` 盯回归 |
| **递归批量诊断** | 多子项目仓库 | 手工逐目录跑编译日志 | `check --recursive` 只进入含 `.log/.tex` 的目录，多 job 分组汇总 |
| **插件化扩展** | 自定义工具开发者 | 缺少 ChkTeX / lacheck 等专属 parser | Entry Point 机制：`[project.entry-points."pytexlogs.parsers"]` 自动注册 |
| **构建工具集成** | 构建器 / 编辑器宿主 | 需要结构化条目而不是终端文本 | 库级 API 直接返回 `ParsedPipelineReport` / `LogEntry`，可自行排版 |

## 快速开始 · 3 段复制粘贴

### 3.1 解析单个日志并打印摘要

```python
from pytexlogs import format_summary_plain, parse_log_file, render_summary

parsed = parse_log_file("tests/fixtures/sample.log")
print(f"错误 {len(parsed.errors)} 条，警告 {len(parsed.warnings)} 条")
print(format_summary_plain(render_summary([parsed])))
```

输出：

```
错误 3 条，警告 0 条
============================== 错误汇总 · 3 ==============================
+-- [一般编译] · 3 -------------------------------------------------------
    [E] article.cls:5 --> Undefined control sequence.
    [E] article.cls:5 --> Emergency stop.
    [E] article.cls:1 --> ==> Fatal error occurred, no output PDF file
                          produced!

--------------------------------------------------------------------------
下一步：先修上面的 ERROR（按 file:line 定位）再重跑；只剩排版/字体警告且
        PDF 正常时可继续。
```

版式默认固定 74 列；窄终端或嵌入宿主工具时可传 `width=`（CLI 用 `--width`）覆盖，
折行续行会与首行正文起始列对齐。缩进统一为 0/4/8 三档：分组标题与分隔线在 0 列，
条目/参考文献键/统计行在 4 列，`↳` hint 与 `$` 命令在 8 列；页脚是独立块，
由一条分隔线加 `下一步：` 引出。嵌入的上层工具可注入 `summary_renderer` 并传
`run_pipeline(..., summary_width=80)`，或直接调用 `print_summary(..., width=80)`。

### 3.2 CLI 一行使用

```bash
# 诊断单个 .log；有 ERROR 时退出码=1
pytexlogs check build/main.log

# 窄终端：摘要固定 60 列，折行续行悬挂对齐
pytexlogs check build/main.log --width 60

# 英文摘要
pytexlogs summary ./main.log --lang en

# 强制彩色（默认 auto：只在 TTY 上色；--output/JSON 始终纯文本）
pytexlogs check build/main.log --color always

# export 的 text 摘要也支持 --color；JSON 与 --output 仍为纯文本
pytexlogs export --format text --color always ./build

# 导出 JSON（机器格式需 --format json）
pytexlogs export --format json ./build -o out.json

# 递归扫描一个仓库里的多个子项目（只进入含 .log/.tex 的目录）
pytexlogs check ./projects --recursive

# 摘要里展开坏盒子数值排行，并折叠错误帧上下文
pytexlogs check build/main.log --severity all --top-boxes 5 --min-box-pt 5 --context

# 构建未产出 PDF / 日志被截断也算失败
pytexlogs check build/main.log --fail-on-no-output

# 输入路径写错、或 .fls 记录的 INPUT/OUTPUT 已缺失时也返回 1（默认只警告/报告）
pytexlogs check ./projects --recursive --fail-on-missing-input --fail-on-fls-missing

# CI 预算：警告不超过 0 条、非 ERROR 条目不超过 20 条、overfull 不超过 3 条
pytexlogs check build/main.log --max-warnings 0 --max-non-error 20 --max-rule overfull_hbox=3

# 比较两次完整的 JSON 报告（--lang 控制中文/英文摘要）
pytexlogs diff build/last-report.json build/current-report.json --fail-on-regression --lang en

# 从 stdin 读日志（UTF-16 BOM / ANSI 颜色码都能处理）
cat build/main.log | pytexlogs check -

# 查询单条日志文本对应的可执行建议
pytexlogs explain "Undefined control sequence." --tool latex
```

命令职责：`check` / `summary` 负责诊断与展示（`summary` 不返回 error 退出码），
支持 `--width`、`--max-entries`、`--top-boxes`、`--context` 等终端选项；`export`
保留输入、格式（`text` / `json`）、过滤与报告选项，text 摘要支持 `--color`，
JSON 与 `--output` 始终纯文本；`explain` 只接受 `--lang`、`--root-file`、
`--jobname`、`--tool` 和项目配置；`diff` 比较两份 `--write-report` 生成的完整报告。

**项目配置（可选）**：在项目根目录放 `pytexlogs.toml`（或写入 `pyproject.toml` 的
`[tool.pytexlogs]`），CLI 会从当前目录向上查找；`--config PATH` 指定文件，
`--no-config` 关闭发现。优先级为「命令行显式 > 配置 > 默认值」。

```toml
# pytexlogs.toml
lang = "zh"
width = 90
severity = "warning"
fail_on = "error"
baseline = "build/report.json"   # 相对配置文件所在目录；须为 --write-report 生成的完整报告
max_warnings = 0                 # WARNING 超过 0 条即失败（ignore 之后计数）
max_non_error = 20               # 所有非 ERROR 条目（WARNING/Info 等）预算
max_entries = 10                 # 摘要里每类最多展示的条目数；0 表示不限制（--max-entries 覆盖）
[max_rule]                       # 指定规则预算，可重复多条
overfull_hbox = 3

# 每条规则的所有字段按 AND 匹配；file 支持 POSIX glob（含 **）；
# 可选字段：rule（规则 ID）/ file（路径 glob）/ text（正则）/ tool（来源工具）
[[ignore]]
file = "chapters/*.tex"
text = "Underfull .*hbox"

[[ignore]]
rule = "undefined_control"       # 与 core.hints 的 rule_id 对应

[[ignore]]
tool = "biber"
text = "Case mismatch"
```

`--show-ignored` 会把每条规则命中的条目数写到 stderr，stdout 的 JSON
保持纯净，可直接管道给下游。开发侧可用 `just bench-ignore`（或
`uv run python tools/bench_ignore.py`）复现 file/text 预筛、rule 匹配与重复文本缓存的基准。

### 3.3 退出码、baseline 与参数错误

`check` 默认只在**有 ERROR 条目**时返回 1；`--severity` 只控制展示/导出范围，不改变退出码。
需要把解析器异常也当失败时加 `--fail-on-parse-error`。

```bash
# 生成可复用 baseline（完整 ParsedPipelineReport，而不是 --output 的当前格式）
pytexlogs check build/main.log --write-report build/last-report.json

# 下一次只输出相对 baseline 新增/变化的条目
pytexlogs check build/main.log --baseline build/last-report.json

# 解析器抛异常也返回 1（默认仍返回 0）
pytexlogs check build/main.log --fail-on-parse-error

# 警告也算失败
pytexlogs check build/main.log --fail-on warning

# 构建结局异常（fatal / no_output / truncated）也算失败
pytexlogs check build/main.log --fail-on-no-output

# 输入路径不存在 / .fls 记录的文件已缺失，默认只警告；显式打开后才返回 1
pytexlogs check missing.log --fail-on-missing-input
pytexlogs check build --fail-on-fls-missing
```

> 旧版报告与 `export --format json` 的列表形状**不再回读**：baseline / `load_report`
> 只接受 `--write-report` 生成的完整报告（含 `tool_results` 与 `schema_version`），
> 版本过旧或形状不符直接抛 `ParseError`。需要 baseline 时请用当前版本重新生成。

递归扫描 ≥2 个 job 时，摘要按 `jobname` / `auxdir` 分组，每组显示一行
“任务 … · 构建结局 … · fls=…”；单 job 输出保持旧版式不变。

`diff` 复用 `--write-report` 的完整报告，按「规则 + 文件」聚合，文案或行号变化不会
把同一个问题拆成“已修复 + 新增”；规则 ID 漂移时再用归一化文本兜底匹配：

```bash
pytexlogs diff build/old-report.json build/new-report.json
pytexlogs diff build/old-report.json build/new-report.json --format json
pytexlogs diff build/old-report.json build/new-report.json --fail-on-regression  # 新增 ERROR / 结局退化 / 新增 failed step 返回 1
```

库级等价写法：

```python
from pytexlogs import run_pipeline

report = run_pipeline(
    jobname="main",
    auxdir="build",
    write_report_file=True,
    report_path="build/last-report.json",
)
print(report.pipeline.log_available, report.pipeline.diagnostics_complete)
print(report.report_write.ok, report.report_write.path)
print(report.pipeline.parse_failures)
```

只做构建期诊断、不需要引用跟踪时：

```python
report = run_pipeline(jobname="main", auxdir="build", include_references=False)
```

不指定 `report_path` 时，默认报告名为 `{jobname}.pytexlogs-report.json`。
调用方通过 `report.report_write.path` 动态读取路径，不依赖文件名；独立使用时
可用 `report_path=` 改成任意名字，例如 `build/main.pytexlogs-report.json`。

### 上层调用方迁移要点

适配时优先改用下面这组公开字段，不再读取 `custom_fields` 私有键：

| 旧用法 | 新用法 |
|---|---|
| `report.custom_fields["_report_path"]` | `report.report_write.path` |
| `report.custom_fields["_report_write_error"]` | `report.report_write.error` |
| `log_readable()` | `report.pipeline.log_available` |
| `_log_looks_truncated()` | `report.pipeline.outcome` / `outcome_detail` |
| 逐个检查 `parse_exception` | `report.pipeline.diagnostics_complete` / `parse_failures` |

`hint_for_entry` 优先采用条目自带的 `rule_id`；转换时保留条目 `rule_id`，
不要重新按文本推断。

退出码约定：

| 场景 | 退出码 |
|---|---|
| 无错误，或 `summary` 命令 | 0 |
| `check` 命中 `--fail-on` 指定的等级 | 1 |
| `check --fail-on-parse-error` 且存在 `parse_exception` | 1 |
| `check --fail-on-no-output` 且构建结局为 fatal/no_output/truncated | 1 |
| `check --fail-on-missing-input` 且输入路径不存在 | 1 |
| `check --fail-on-fls-missing` 且 `.fls` 记录的 INPUT/OUTPUT 缺失 | 1 |
| `check --max-warnings` / `--max-non-error` / `--max-rule` 超出预算 | 1 |
| `diff --fail-on-regression` 且新增 ERROR、结局退化或新增 failed step | 1 |
| 参数错误、未知子命令、配置错误、baseline 文件损坏 | 2 |

参数错误（包括 `check --bad-flag`、未知子命令）会向 **stderr** 打印错误
和**出错层级的完整 help**，stdout 保持为空；`--help` 仍是 stdout + 退出码 0。

### 3.4 Entry Point 自定义 ChkTeX parser

```python
from pytexlogs import (
    BaseLogParser, LogEntry, LogLevel, ParsedLog,
    LogParserRegistry, LogParserManager,
)

class MyChktexParser(BaseLogParser):
    category = "lint"
    importance = "medium"

    def parse(self, log_text: str, root_file=None):
        entries = []
        for i, line in enumerate(log_text.splitlines(), 1):
            if "Cmd terminated with space" in line:
                entries.append(LogEntry(LogLevel.WARNING, root_file or "main.tex", i, line))
        return ParsedLog(entries=entries, raw_text=log_text,
                         category=self.category, importance=self.importance)

# 模拟 entry point 加载效果（真实场景写在 pyproject.toml 中）
registry = LogParserRegistry()
registry.register("mychktex", MyChktexParser)
mgr = LogParserManager(registry)
results = mgr.run("demo", ".", steps=["mychktex"],
                  captured_outputs={"mychktex": "Warning: Cmd terminated with space.\n"})
print(f"自定义 parser 产出 {len(results[0].warnings)} 条 lint 警告")
```

## 库级入口对照：`run_pipeline` vs `LogParserManager.run`

| 能力 | `run_pipeline(...)` | `manager.run(...)` / `run_reports(...)` |
|---|---|---|
| 适用场景 | 应用/CLI 的完整诊断流程 | 自定义调度、只想要解析结果 |
| 自动规划 steps | ✅（`steps=None` 时按产物 + `captured_outputs`） | ✅（`steps=None` 时同样走默认规划并并入 `captured_outputs`） |
| 引用变更跟踪 | ✅（读写 `.aux`/`.bcf`） | ❌ |
| ignore 规则 | ✅（`ignore_specs` / `ignore_patterns`） | ❌ 调用方自行过滤 |
| 终端摘要 | ✅（注入 `summary_renderer`；`print_terminal=False` 可关） | ❌ |
| 报告文件 | ✅（`write_report_file=True`） | ❌ |
| 返回值 | `ParsedPipelineReport` | `list[ToolResult]` / `list[ToolResultReport]` |

需要“一条命令从目录到摘要/报告”时用 `run_pipeline`；已经自己管理步骤、只想要
单步解析结果时用 `LogParserManager`，再用 `run_reports()` 转成报告模型。

## 库级 vs CLI 摘要默认值

| 选项 | `run_pipeline` 默认 | CLI `check`/`summary` 默认 |
|---|---|---|
| `show_hints` | `False` | `True`（`--no-hints` 关闭） |
| `show_info` | `False` | `--severity info` 及以上时 `True` |
| `summary_max_entries` | `20` | `10`（`--max-entries` 覆盖） |
| 输出流 | 注入 `summary_renderer` 且 `print_terminal` 非 `False` 时由回调写 stdout（不注入则无摘要） | stdout（`--output` 可落盘） |
| `width` | `None`（74 列） | `None`（74 列，`--width` 覆盖） |

库调用若希望和 CLI 一样看到 hints，显式传 `show_hints=True`；不想打印摘要时传
`print_terminal=False`。

## 公共 API 索引

下列符号均由顶层包 `__all__` 导出，可直接 `from pytexlogs import ...`：

> **分层边界**：`PipelineOptions`、`_ParseStageResult`、`_run_pipeline_impl` 及各模块
> 下划线前缀的私有函数 / sink 内部构造均为内部实现，不进顶层公共 API；跨版本稳定的
> 调用入口以本表为准。注入的 `console` 颜色策略由调用方自己的 console 决定，库内不再
> 为它套用 `NO_COLOR` / `FORCE_COLOR` / TTY 探测。

### 1. 顶层便捷 API（High-level entrypoints）

| 符号 | 用途 |
|---|---|
| `__version__` | 包版本号字符串（如 `"0.6.7"`） |
| `parse_log_file(path)` | 一行解析单个 .log / .blg / .ilg / .xlg 等文件（按后缀选 parser；`.blg` 额外看头部在 bibtex/biber、`.ilg` 在 makeindex/xindy 间嗅探）；`.bcf` 显式传入时由 Biber 提取 citekey 统计，不产生日志条目 |
| `parse_log_text(text, *, engine="pdflatex")` | 一行解析字符串（captured_outputs / subprocess.stdout 场景） |
| `parse_auxdir(jobname, auxdir, steps=None, captured_outputs=None, *, root_file=None)` | 一行扫描整个 LaTeX 辅助目录；`steps=None` 时自动规划并并入 `captured_outputs` 的 key |
| `plan_default_steps(jobname, auxdir)` | 按实际产物规划解析步骤，并从 `.log` 头部识别 pdflatex/xelatex/lualatex |
| `sniff_tex_engine(log_path)` | 单独判断引擎类型，认不出返回 `None` |
| `sniff_bib_tool(path)` | 判断 `.blg` 来自 BibTeX 还是 Biber（辅以同名 `.bcf` 兜底） |
| `sniff_index_tool(path)` | 判断 `.ilg` 来自 makeindex 还是 xindy |
| `filter_severity(entries, *, min_level=WARNING)` | 按严重度裁剪日志条目 |
| `run_pipeline(...)` | 完整 pipeline：发现→解析→引用→ignore→汇总→摘要→报告一体化（推荐）；显式参数覆盖 `options`（项目配置需调用方 `load_config()` 后经 `pipeline_kwargs()` 传入）；`ignore_specs` 与 CLI `[[ignore]]` 同语义；`show_hints`/`show_info` 控制摘要；`write_report_file=True` 写报告；`include_references=False` 跳过引用跟踪和状态回写 |
| `run_persisted_report(..., *, write_report_file=None, preserve_on_unavailable=True, report_path=None)` | 编排型入口：先不落盘解析，再按日志可用性决定是否写报告；不可用且保留旧报告时不落盘、旧文件原样保留，可用时原子写盘、失败留旧文件。其余参数与 `run_pipeline` 同名透传；`report_write.ok` 仍是唯一成功判据 |
| `hint_for_text(text, ...)` | 按一条日志文本给出 `Hint`；无匹配返回 `None`。可传 `jobname` / `root_file` / `language` / `tool_name` 替换命令模板与隔离工具作用域 |
| `hint_for_entry(entry, ...)` | 对 `LogEntry` 给出 `Hint`；优先采用条目自带的 `rule_id` |
| `detect_missing_package(text)` | 从日志文本中识别缺失的宏包/文档类名；识别不到返回 `None` |
| `Hint` | 一条可执行建议：`text` / `text_en` / `commands` / `commands_en` / `kind` / `rule_id` / `brief` / `brief_en` |
| `render_summary(records, ..., width=None)` | 纯渲染器：分组、折行、截断、配色标记全部算成 `RenderSummary`，不打印、不碰控制台；`width=None` 解析为默认 74 列；可直接逐行断言 `plain` / `markup` |
| `print_summary(records, *, console=None, policy=AUTO, sink="auto", stream=None, ...)` | 调 `render_summary` 后选 sink 落地（`console` / `plain` / `logger` / `auto`），返回 `RenderSummary`；`show_info=True` 时含信息级与排版等弱提示，`show_hints=True` 时含错误/警告汇总与可执行建议；`hint_style="brief"/"full"` 控制一行版或完整版；`show_footer=False` 可关闭统一页脚；`width` 可覆盖默认 74 列 |
| `format_summary_plain(summary)` / `format_summary_markup(summary)` / `format_summary_ansi(summary, *, color=True, console=None)` | 把 `RenderSummary` 全部行拼接成纯文本 / rich markup 源串 / 带 ANSI 转义色的字符串；`color=False` 或 rich 不可用时退回纯文本；注入 `console` 时行直接交由该 console 输出，颜色策略由调用方 console 决定（库不再套用 `NO_COLOR`/`FORCE_COLOR`/TTY 探测），此时返回空串 |
| `ColorPolicy` / `build_default_console(policy, *, width=None, file=None)` | 颜色策略枚举（`AUTO` / `ALWAYS` / `NEVER`）；按策略 + 环境变量 + TTY 当场创建 Console sink，rich 缺失回退纯文本；不缓存全局 |
| `format_footer(has_errors=False, *, language=None)` | 返回统一「下一步」页脚文案；`has_errors=True` 时提示先修 ERROR；`language="zh"/"en"` 仅本次调用临时覆盖语言（不污染上下文），`None` 沿用当前上下文 |
| `format_diagnostic_notice(report, *, language=None)` / `render_diagnostic_notice(report, *, language=None)` | 日志不可用/不完整、解析失败步骤、构建结局提示的同源构造：前者返回字符串列表，后者返回 `list[RenderLine]`；可用时返回空列表 |
| `set_summary_language(lang, /, *, translate_fn=None)` | 设置**当前上下文**的摘要语言（zh/en）或自定义翻译函数；线程/协程之间互不影响 |
| `load_config(explicit=None, *, no_config=False, cwd=None, lang="zh")` | 发现并加载 `pytexlogs.toml` / `[tool.pytexlogs]`，返回 `Config`（`ignore` 为 `IgnoreSpec` 元组，可直接传 `run_pipeline(ignore_specs=...)`）；配置非法抛 `ConfigError`；`lang` 只影响错误/警告文案语言。`Config` 另提供 `ignore_specs`（`ignore` 别名）、`pipeline_kwargs()`（映射 `ignore/lang/width/max_entries`，未配置键不写入）与 `unsupported_fields()` |
| `find_config_file(cwd=None)` | 按父目录链发现配置文件（遇 `.git` 停止，排除无 `[tool.pytexlogs]` 的 `pyproject.toml`）；未找到返回 `None` |
| `config_fingerprint(path)` | 纯 stat 缓存指纹 `(路径字符串, st_mtime_ns, st_size)`；`None`/不存在/stat 失败返回 `("", 0, 0)`；缓存表与失效生命周期由调用方持有 |
| `ParseError` | 解析/反序列化阶段的预期内失败（基线/报告结构非法等）；`ValueError` 子类，既有 `except ValueError` 调用方无需改动；编程错误仍为 `TypeError` |

### 2. 解析器管理器 / 自定义注册（Extension API）

| 符号 | 用途 |
|---|---|
| `LogParserManager` | 按 step/suffix 调度多个解析器的管理器 |
| `LogParserRegistry` | 解析器注册表：默认 10 个解析器规格 + Entry Point 自动加载 |
| `LogParserSpec` | 单条解析器规格结构 |
| `load_entry_points()` | 手动触发 `pytexlogs.parsers` Entry Point 加载 |

### 3. 结构化数据类型 & 报告 API

| 符号 | 用途 |
|---|---|
| `ParsedPipelineReport` | `run_pipeline` 返回值：汇总报告 + 元数据；`report_write` 公开报告写盘结果；`grouped_by_tool()` / `iter_entries()`（产出 `(ToolResultReport, LogEntry)`）/ `sorted_entries()` / `entries_by_level(level)` 提供标准条目视图；`is_available` / `is_complete` 直通元数据 |
| `ParsedLog` | 单个 parser 的单次解析结果 |
| `ToolResult` | 单个工具解析结果（Manager.run / parse_auxdir 返回） |
| `ToolResultReport` | 报告层单工具结果；条目同为 `LogEntry`（`LogLevel` 枚举，仅在 JSON 序列化时投影为字符串）；由管线内部经私有 `_from_parsed_log` / `_from_tool_result` 折叠构造（不再提供公共 `from_*` 转换入口）；`to_parsed_log(entries=...)` 可无损还原；`entries_by_level(level)` / `sorted_entries()` 提供标准条目视图；多 job 时带 `jobname` / `auxdir` / `outcome` / `fls_file` |
| `PipelineMeta` | 流水线元数据：`outcome` / `outcome_detail` / `step_status` / `failed_steps` / `fls_file` / `fls_missing_*` / `log_available` / `diagnostics_complete` / `parse_failures` / `references_tracked`；派生访问器 `is_available` / `is_complete` / `parse_failure_steps()` / `parse_failures_text()` |
| `ToolResultStats` | 单个 ToolResult 的统计计数器结构 |
| `LogEntry` | 单条日志条目：level / file / line / text / error_pos_text；可选 rule_id / line_end / page / metrics / context（坏盒子数值与错误帧上下文） |
| `ReportWriteResult` | 报告写盘结果：`attempted` / `path` / `error` / `ok` |
| `ParseFailure` | 单个步骤的解析/读取失败：`step` / `error_type` / `message` / `log_file`；`short_text()` 给出 `step: message` 的紧凑文本 |
| `report_to_issues(obj, *, max_entries=None, min_level=None)` | 把 `ParsedPipelineReport` / `ToolResultReport` / `ToolResult` / `ParsedLog` / `LogEntry` 或列表序列化成 issue 定位视图列表；排序后截断，`min_level` 复用严重度口径 |
| `LogLevel` | 枚举：ERROR / WARNING / INFO / TYPESET / FONT / GRAPHIC / PAGE |
| `level_from_value(value)` | 把枚举或字符串等级归一化成 `LogLevel`（报告回读与展示层共用） |
| `BaseLogParser` | 所有自定义解析器的抽象基类 |
| `RefChangeTracker` | 参考文献引用变更跟踪器 |
| `load_report(path)` | 从 JSON 恢复 `ParsedPipelineReport`（旧版本/旧形状直接拒绝） |
| `write_report(report, path)` | 把 `ParsedPipelineReport` 写入 JSON |
| `to_json(obj, *, min_level=None, include_hints=True, language=None)` | 结构化导出：JSON 字符串；顶层 `hints` 提供 file/line/tool/kind/text/text_en/commands/rule_id，`include_hints=False` 回到旧载荷；`min_level` 过滤低于阈值的条目。可选 `language`：默认中文；`language="en"` 时 hint 的 `text` 用英文（英文缺失回退中文），`text`/`text_en` 双字段仍保留 |

### 4. 常量 / Hint 字典（面向人类）

| 符号 | 用途 |
|---|---|
| `Config` / `ConfigError` / `IgnoreSpec` | 项目配置数据类与配置异常；`IgnoreSpec` 为单条 ignore 规则（rule/file/text/tool） |
| `CATEGORY_LABEL` | 8 大类别 → 中文标签 |
| `CATEGORY_ORDER` | 8 大类排序顺序 |
| `IMPORTANCE_LABEL` | importance high/medium/low → 中文 |
| `LEVEL_ORDER` | 等级严重度顺序（ERROR → WARNING → INFO → TYPESET → FONT → GRAPHIC → PAGE），与 `LogLevel` 枚举一致 |
| `LEVEL_NAME` / `LEVEL_LABEL` | 等级 → 规范名 / 短标签（如 `error → 错误`）；`LEVEL_DISPLAY` 为各等级的完整 `LevelMeta`（标题、符号、标题色、logger 等级、可选主题键） |
| `LATEX_LOG_HINTS` | pdflatex 常见错误 → 修复建议 |
| `BIBTEX_ERROR_HINTS` | bibtex 常见错误 → 修复建议 |
| `BIBER_WARNING_HINTS` | biber 常见警告 → 修复建议 |

### 5. 10 个内置 Parser 类

| 类名 | 对应工具 | category |
|---|---|---|
| `LatexLogParser` | pdflatex / xelatex / lualatex | compile |
| `BibtexParser` | bibtex | bibliography |
| `BiberParser` | biber | bibliography |
| `MakeindexParser` | makeindex | index |
| `XindyParser` | xindy | index |
| `GlossariesParser` | makeglossaries | glossary |
| `NomenclParser` | nomencl | glossary |
| `PythontexParser` | pythontex | code |
| `MintedParser` | minted (Pygments) | code |
| `AsymptoteParser` | asymptote (Asymptote 绘图) | graphics |

### 6. 项目状态存储

| 符号 | 用途 |
|---|---|
| `ProjectStateStore` | 项目状态文件读写门面：命名空间隔离 + 原子写 + 可选文件锁；多工具共享同一状态文件、各写自己的顶层键 |
| `PROJECT_STATE_FILENAME` | 状态文件名常量（`.pytexlogs-state.json`） |
| `SCHEMA_VERSION` | 当前状态文件 schema 版本号 |

## 插件化 · Entry Point 扩展

第三方包可通过 `pyproject.toml` 声明 Entry Point，PyTeXLogs 启动时自动加载：

```toml
[project.entry-points."pytexlogs.parsers"]
mychktex = "my_latex_tools.chktex:MyChktexParser"
mylacheck = "my_latex_tools.lacheck:MyLacheckParser"
```

加载后 `LogParserRegistry().lookup("mychktex")` 即可查找到自定义 parser，
`LogParserManager().run(steps=["mychktex"], captured_outputs=...)` 即可执行解析。

## 包内分层

源码按 `base / config / core / parsers / display / exporters / cli` 分层：

| 包 | 职责 |
|---|---|
| `base/` | 横切基础设施：`errors.py`（携带退出码的业务异常基类）、`version.py`、`i18n.py`（语言上下文）、`console.py`（可选 rich console 构造）；纯类型层，不依赖 rich / 终端 |
| `config/` | 配置三段：`model.py`（`Config` / `IgnoreSpec` / `ConfigError` 数据类）、`schema.py`（纯校验，只收集错误不打印）、`loader.py`（发现/加载） |
| `core/` | 领域层：条目/容器/元数据模型、hints、统计、ignore、注册表、manager、engine、缓存、报告、引用跟踪、状态存储、日志类型嗅探 |
| `parsers/` | 10 个内置 parser 与抽象基类 |
| `display/` | 渲染模型 / 纯渲染器 / sink / 文案翻译 / 诊断 notice；控制台由调用方注入，或由 sink 按策略当场创建，模块内不保留全局 |
| `exporters/` | 唯一 JSON 出口 `json.py`（`full` / `issue` 两视图） |
| `cli/` | 薄引导 + 命令分发 + 视图层 |

## 颜色与已知限制

- 弱提示等级（排版 / 字体 / 图形 / 页面）统一用 `dim` 灰，仅靠 `[T]/[F]/[G]/[P]` 符号区分；在传统控制台或浅/深背景切换下对比度有限，需要更强区分度时由集成方注入自己的 themed Console。
- `LevelMeta.theme_key`（仅 `error`/`warning`/`info` 有值）是给外部 rich Theme 用的样式键名；库自身的 markup 始终保留内置色名作为回退，不依赖外部主题是否定义该键。
- 注入 Console 后，该行的颜色策略完全由该 Console 决定；库不再为注入的 Console 套用 `NO_COLOR` / `FORCE_COLOR` / TTY 探测。
- 未安装 `rich` 时自动退回纯文本，JSON 与 `--output` 始终零 ANSI。

## 链接

- [CHANGELOG.md](./CHANGELOG.md) · 版本变更记录
- [API 调用指引](./docs/api-guide.md) · 把 pytexlogs 当库用：解析、pipeline、配置、基线、展示与导出
- [规则参考手册](./docs/hints-reference.md) · 43 条规则的触发条件、工具作用域与误报边界
- [代码修改手册](./docs/code-modification-playbook.md) · 公共 API、parser、状态存储与回归约定
- 重构方案：[`docs/refactor-plan.md`](./docs/refactor-plan.md)
- 许可证：**GPL-3.0-or-later**（与 [LICENSE](./LICENSE) 文件一致）
- PyPI：<https://pypi.org/project/pytexlogs/>
