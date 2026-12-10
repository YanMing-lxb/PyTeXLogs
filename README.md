# PyTeXLogs

PyTeXLogs v0.6.5 是 LaTeX/BibTeX/Biber/Minted/Asymptote/Makeindex 日志解析库。可嵌入任意 Python 工具链。

> v0.5.0 起新增：可执行建议（`hint_for_text` / `hint_for_entry`，缺宏包直接给
> `tlmgr install` / `miktex packages install` 命令）、日志类型嗅探
> （`sniff_bib_tool` / `sniff_index_tool` / `sniff_tex_engine` / `plan_default_steps`）、
> `pytexlogs explain` 子命令、SARIF 规则与指纹、`--baseline/--severity/--jobname`。
>
> 每条建议带稳定 `rule_id`（JSON `hints[].hint.rule_id`、SARIF
> `properties["pytexlogs/hint"].rule_id`）；43 条规则的触发条件、工具作用域与误报边界见
> [`docs/hints-reference.md`](docs/hints-reference.md)。0.6.4 起 `print_summary` 默认
> `hint_style="brief"`（一行说明），`"full"` 才展开完整步骤与 `$ 命令`；摘要末尾由
> `format_footer(...)` 统一给一条「下一步」。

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

## 应用价值 · 6 大场景

| 场景 | 目标用户 | 今日痛点 | PyTeXLogs 的解法 |
|---|---|---|---|
| **IDE / 编辑器集成** | VS Code LaTeX Workshop / Neovim 用户 | 错误解析散落在各插件的正则里，易漏、不一致 | `parse_log_file` + `format_editor_jumps` 直接产出 `file:line:message` |
| **CI 质量门禁** | 科研论文仓库 / 团队文档 | CI 日志长，错误沉底；无 Code Scanning 告警 | CLI 导出 SARIF → `github/codeql-action/upload-sarif` 可视化 |
| **本地 CLI 诊断** | 普通 LaTeX 作者 | `pdflatex` 输出几百行，错误在末尾 | `pytexlogs check main.log` 一行摘要 + Hint，退出码=1 |
| **工具链二次开发** | latexmk / tectonic / arara 封装者 | 已有工具不诊断，重写 11 套 parser 成本高 | `parse_auxdir` 一行拿全结果 + `aggregate_stats` 直方图 |
| **批量教学报表** | LaTeX 课程助教 | 批改几十个作业日志，人工统计耗时 | `pytexlogs export --format csv ./logs -o report.csv` 一键汇总 |
| **插件化扩展** | 自定义工具开发者 | 缺少 ChkTeX / lacheck 等专属 parser | Entry Point 机制：`[project.entry-points."pytexlogs.parsers"]` 自动注册 |

## 快速开始 · 3 段复制粘贴

### 3.1 解析单个日志并打印摘要

```python
from pytexlogs import parse_log_file, print_summary

parsed = parse_log_file("tests/fixtures/sample.log")
print(f"错误 {len(parsed.errors)} 条，警告 {len(parsed.warnings)} 条")
print_summary([parsed], use_logger=False, non_quiet=True)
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
```

版式默认 74 列；窄终端或嵌入宿主工具时可传 `width=`（CLI 用 `--width`）覆盖，
折行续行会与首行正文起始列对齐。PyTeXMK 可直接调用
`run_pipeline(..., summary_width=80)` 或 `print_summary(..., width=80)`。

### 3.2 CLI 一行使用

```bash
# 诊断单个 .log；有 ERROR 时退出码=1
pytexlogs check build/main.log

# 窄终端：摘要固定 60 列，折行续行悬挂对齐
pytexlogs check build/main.log --width 60

# 英文摘要
pytexlogs summary ./main.log --lang en

# 批量导出 SARIF，配合 GitHub Actions 上传告警
pytexlogs export --format sarif ./build -o out.sarif

# 生成 shell 补全（bash/zsh/fish/powershell）
pytexlogs --completion bash

# 递归扫描一个仓库里的多个子项目（只进入含 .log/.tex 的目录）
pytexlogs check ./projects --recursive

# 从 stdin 读日志（UTF-16 BOM / ANSI 颜色码都能处理）
cat build/main.log | pytexlogs check -

# 管理解析缓存与环境体检
pytexlogs cache info
pytexlogs cache clear --yes
pytexlogs doctor --json
```

命令职责已收窄：`check` / `summary` 负责诊断与展示，支持 `--open`、`--width`、
`--max-entries` 等终端选项；`export` 只保留导出相关的输入、格式、过滤与报告选项；
`explain` 只接受 `--lang`、`--root-file`、`--jobname`、`--tool` 和项目配置；
`cache` 只保留 `info` / `clear`，缓存超限由内部自动淘汰。`demo` 已从用户 CLI 移除，
库内 `run_demo()` 仍保留。

**项目配置（可选）**：在项目根目录放 `pytexlogs.toml`（或写入 `pyproject.toml` 的
`[tool.pytexlogs]`），CLI 会从当前目录向上查找；`--config PATH` 指定文件，
`--no-config` 关闭发现。优先级为「命令行显式 > 配置 > 默认值」。

```toml
# pytexlogs.toml
lang = "zh"
width = 90
severity = "warning"
fail_on = "error"
baseline = "build/report.json"   # 相对配置文件所在目录

# 每条规则的所有字段按 AND 匹配；file 支持 POSIX glob（含 **）
[[ignore]]
file = "chapters/*.tex"
text = "Underfull .*hbox"

[[ignore]]
rule = "undefined_control"       # 与 hints.py 的 rule_id 对应
```

`--show-ignored` 会把每条规则命中的条目数写到 stderr，stdout 的 JSON/CSV
保持纯净，可直接管道给下游。开发侧可用 `make bench-ignore`（或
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
```

退出码约定：

| 场景 | 退出码 |
|---|---|
| 无错误，或 `summary` 命令 | 0 |
| `check` 命中 `--fail-on` 指定的等级 | 1 |
| `check --fail-on-parse-error` 且存在 `parse_exception` | 1 |
| 参数错误、未知子命令、配置错误、baseline 文件损坏 | 2 |

参数错误（包括 `check --bad-flag`、`cache bad`、未知子命令）会向 **stderr** 打印错误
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
| 自动规划 steps | ✅（`steps=None` 时按产物 + `captured_outputs`） | ❌ 需显式传 `steps` |
| 引用变更跟踪 | ✅（读写 `.aux`/`.bcf`） | ❌ |
| ignore 规则 | ✅（`ignore_specs` / `ignore_patterns`） | ❌ 调用方自行过滤 |
| 终端摘要 | ✅（`print_terminal=False` 可关） | ❌ |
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
| 输出流 | `print_terminal=True` 时 stdout | stdout（`--output` 可落盘） |
| `width` | `None`（74 列） | `None`（74 列，`--width` 覆盖） |

库调用若希望和 CLI 一样看到 hints，显式传 `show_hints=True`；不想打印摘要时传
`print_terminal=False`。

## 公共 API 索引

按 `__all__` 六分组：

### 1. 顶层便捷 API（High-level entrypoints）

| 符号 | 用途 |
|---|---|
| `parse_log_file(path)` | 一行解析单个 .log / .blg / .ilg / .xlg 等文件（按后缀自动猜 parser）；`.bcf` 显式传入时由 Biber 提取 citekey 统计，不产生日志条目 |
| `parse_log_text(text, engine="pdflatex")` | 一行解析字符串（captured_outputs / subprocess.stdout 场景） |
| `parse_auxdir(jobname, auxdir, steps, captured_outputs)` | 一行扫描整个 LaTeX 辅助目录；`steps=None` 时自动并入 `captured_outputs` 的 key |
| `plan_default_steps(jobname, auxdir)` | 按实际产物规划解析步骤，并从 `.log` 头部识别 pdflatex/xelatex/lualatex |
| `sniff_tex_engine(log_path)` | 单独判断引擎类型，认不出返回 `None` |
| `filter_severity(entries, min_level=WARNING)` | 按严重度裁剪日志条目 |
| `aggregate_stats(obj, group_by="category\|level\|parser")` | 聚合统计 → 直方图/报表数据源；未知 `group_by` 抛 `ValueError` |
| `run_pipeline(...)` | 完整 pipeline：发现→解析→引用→ignore→汇总→摘要→报告一体化（推荐）；`options=PipelineOptions(...)` 或显式参数覆盖配置；`ignore_specs` 与 CLI `[[ignore]]` 同语义；`show_hints`/`show_info` 控制摘要；`write_report_file=True` 写报告 |
| `print_summary(results, ..., width=74)` | 终端友好的摘要打印；`show_info=True` 时含信息/排版/字体/图形/页面提示，`show_hints=True` 时含错误/警告汇总与可执行建议；`hint_style="brief"/"full"` 控制一行版或完整版；`show_footer=False` 可关闭统一页脚；`width` 可覆盖默认 74 列 |
| `format_footer(has_errors=False)` | 返回统一「下一步」页脚文案；`has_errors=True` 时提示先修 ERROR |
| `show_log_entries(entries, ..., width=74)` | 逐条日志条目可视化展示，支持 `ParsedLog` / `ToolResultReport` / `ReportEntry`；`width` 与 `print_summary` 一致 |
| `format_editor_jumps(entries)` | 生成 `file:line: message` 的编辑器跳转列表 |
| `log_editor_jumps(entries)` | 通过 logging 输出编辑器跳转列表 |
| `set_summary_language(lang, translate_fn=None)` | 设置**当前上下文**的摘要语言（zh/en）或自定义翻译函数；线程/协程之间互不影响 |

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
| `ParsedPipelineReport` | `run_pipeline` 返回值：汇总报告 + 元数据 |
| `ParsedLog` | 单个 parser 的单次解析结果 |
| `ToolResult` | 单个工具解析结果（Manager.run / parse_auxdir 返回） |
| `ToolResultReport` | 报告层单工具结果（JSON 兼容等级）；`ToolResultReport.from_parsed_log(parsed)` / `from_tool_result(result)` 是转换入口，`ToolResult.to_report()` 等价 |
| `ToolResultStats` | 单个 ToolResult 的统计计数器结构 |
| `LogEntry` | 单条日志条目：level / file / line / text / error_pos_text |
| `LogLevel` | 枚举：ERROR / WARNING / INFO / TYPESET / FONT / GRAPHIC / PAGE |
| `level_from_value(value)` | 把枚举或字符串等级归一化成 `LogLevel`（报告回读与展示层共用） |
| `BaseLogParser` | 所有自定义解析器的抽象基类 |
| `RefChangeTracker` | 参考文献引用变更跟踪器 |
| `load_report(path)` | 从 JSON 恢复 `ParsedPipelineReport` |
| `write_report(report, path)` | 把 `ParsedPipelineReport` 写入 JSON |
| `to_json(obj, include_hints=True, language=None)` | 结构化导出：JSON 字符串；顶层 `hints` 提供 file/line/tool/kind/text/text_en/commands/rule_id，`include_hints=False` 回到旧载荷。可选 `language`：默认中文；`language="en"` 时 hint 的 `text` 用英文（英文缺失回退中文），`text`/`text_en` 双字段仍保留 |
| `to_csv(obj, language=None, include_hints=True)` | 结构化导出：CSV 字符串（表头 `file,line,level,category,tool,text,hint,source_path`）。可选 `language`：默认中文；`language="en"` 时 `hint` 列用英文，表头不变；`include_hints=False` 可跳过逐行 hint 计算；以 `= + - @` 等开头的单元格会加 `'` 前缀防公式注入 |
| `to_sarif(obj, include_hints=True, language=None)` | 结构化导出：SARIF v2.1.0 最小子集 dict；`result.properties["pytexlogs/hint"]` 携带 hints。可选 `language`：默认中文；`language="en"` 时 hint 的 `text` 用英文，`text_en` 仍保留 |

### 4. 常量 / Hint 字典（面向人类）

| 符号 | 用途 |
|---|---|
| `CATEGORY_LABEL` | 8 大类别 → 中文标签 |
| `CATEGORY_ORDER` | 8 大类排序顺序 |
| `IMPORTANCE_LABEL` | importance high/medium/low → 中文 |
| `LATEX_LOG_HINTS` | pdflatex 常见错误 → 修复建议 |
| `BIBTEX_ERROR_HINTS` | bibtex 常见错误 → 修复建议 |
| `BIBER_WARNING_HINTS` | biber 常见警告 → 修复建议 |

### 5. 11 个内置 Parser 类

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
| `AsymptoteParser` | asymptote (Asymptote 绘图) | graphic |

### 6. 演示入口

| 符号 | 用途 |
|---|---|
| `run_demo()` | 内置演示：生成样本日志 + 解析 + 打印摘要 |

## 插件化 · Entry Point 扩展

第三方包可通过 `pyproject.toml` 声明 Entry Point，PyTeXLogs 启动时自动加载：

```toml
[project.entry-points."pytexlogs.parsers"]
mychktex = "my_latex_tools.chktex:MyChktexParser"
mylacheck = "my_latex_tools.lacheck:MyLacheckParser"
```

加载后 `LogParserRegistry().lookup("mychktex")` 即可查找到自定义 parser，`LogParserManager().run(steps=["mychktex"], captured_outputs=...)` 即可执行解析。完整示例见 `examples/custom_parser_entrypoint.py`。

## CI · SARIF 上传告警示例

```yaml
# .github/workflows/ci.yml
name: LaTeX CI

on: [push, pull_request]

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.15"
      - run: pip install uv && uv tool install --python 3.15 pytexlogs
      - name: 编译论文
        run: latexmk -pdf -outdir=build main.tex || true
      - name: 导出 SARIF
        run: pytexlogs export --format sarif ./build -o pytexlogs.sarif
      - name: 上传到 GitHub Code Scanning
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: pytexlogs.sarif
```

## 链接

- [CHANGELOG.md](./CHANGELOG.md) · 版本变更记录
- [代码修改手册](./docs/code-modification-playbook.md) · 公共 API、parser、状态存储与回归约定
- 许可证：**GPL-3.0-or-later**（与 [LICENSE](./LICENSE) 文件一致）
- PyPI：<https://pypi.org/project/pytexlogs/>
