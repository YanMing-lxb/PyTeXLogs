# PyTeXLogs 整体重构方案（v1）

> 状态：**方案已在 0.6.7 执行完毕（P0–P5 落地）**；本版本一并去掉了调用方品牌耦合
> （状态文件名、报告默认名、`pytexmk_version` 字段、调用方专用状态 helper、`project_config` 兼容通道）。
> 下文为方案定稿时的原始记录，其中「待执行 / 待分阶段」表述以本条后续状态为准。
> 实际落地偏差：`aggregate_stats` 并未删除，仍由 CLI 摘要层使用；§2 绑定清单里的
> `pytexmk.build` 命名空间写法，在 0.6.7 起改为调用方经通用 `update_section` / 命名空间
> 方法自行读写，库不再提供 `get_build` / `update_build` 专用 helper。
> §5.2 计划删除的容器互转也未全删：`ToolResultReport._from_parsed_log` /
> `_from_tool_result` 作为私有折叠保留、公共 `to_parsed_log(entries=...)` 继续公开。
> §7 的“锁文件不动”同样有偏差：`uv.lock` 只清理了 registry 来源（第三方镜像 → 官方
> PyPI），依赖版本未变。
> 基线（重构前）：`1310 passed, 7 skipped`；`ruff check` / `ruff format --check` 全绿；版本 `0.6.6`。
> 唯一消费方：上层调用方工具。除配合调用方的能力外，其余约束均可改；挡路的副产品直接砍。
> 本方案取代旧 R3 闸门记录（已删除的 `r3-model-merge-gate.md`）的「不通过」结论——那份闸门是在
> "外部契约锁死、必须双模型兼容"的前提下写的；前提已不复存在。

## 0. 背景与已拍板裁决

R3 闸门记录了 `LogEntry`（运行时，枚举等级、非空默认）与 `ReportEntry`（JSON 安全，字符串等级、可空）
两套模型并存、4 份条目映射拷贝、5 条序列化空值分叉路径。当时判断"合并只省映射代码，代价是空值契约与
外部调用面失控"，结论不通过。

本轮立场转变：经核实，PyTeXMK 对 pytexlogs 的耦合面很薄（见 §2），**没有其他用户**。因此下列裁决
直接落实，不再保留兼容别名与旧形状：

1. **砍 SARIF 导出**：`to_sarif` / `sarif_exporter.py` / `--format sarif` 全删。
2. **砍 CSV 导出**：`to_csv` / `csv_exporter.py` / `--format csv` 全删。
3. **砍 references 重展示**：去掉 top-cited 列表、added/removed key 清单、key_counts、summary 文本；
   只保留变更计数与 `tracked` 标志。
4. **旧 baseline 不做兼容**：旧版报告/缓存直接放弃回读，重新生成；不写迁移层。
5. **附属命令全砍**：`doctor`、`cache info/clear`、`completion`、`run_demo`（集成演示）全删。
6. **借鉴 PyTeXMK 的分层与重构经验整体重构**（见 §4）。

## 1. 重构目标

- 单一内部条目模型贯穿解析 → 编排 → 报告 → 渲染，等级只在出口（JSON / issue 视图）投影成字符串；
  消除两套模型与 4 份映射拷贝。
- 序列化出口唯一化：空值策略固定、可预测，不再按 5 条输入路径分叉。
- 目录分层对齐 PyTeXMK：`base / config / core / parsers / display / exporters / cli`，
  横切基础设施、领域模型、命令边界各司其职。
- CLI 从 1202 行上帝模块拆成薄引导 + 按命令拆分的模块 + 独立视图层。
- 保留全部核心资产：parser 框架与 10 个内置 parser、hints 规则库、等级语义、rule_id、
  manager/engine/ignore/stats/config/cache、JSON 报告与 baseline diff、终端摘要渲染与 sink、
  ProjectStateStore、诊断 notice。

## 2. 真实消费面（PyTeXMK 绑定清单，重构不得破坏）

grep 核实 PyTeXMK 侧实际 import / 属性访问的 pytexlogs 入口：

| 入口 | 用途 |
| --- | --- |
| `run_pipeline` | 跑整轮解析，产出报告 |
| `load_report` / `write_report` | 报告读写 |
| `hint_for_entry` | 条目匹配建议 |
| `level_from_value` | 等级归一 |
| `load_config` / `ConfigError` | 配置发现与校验 |
| `ProjectStateStore` | `pytexmk.build` / `pytexlogs.refs` 命名空间读写 |
| `print_summary` / `format_footer` / `set_summary_language` | 终端摘要 |
| `print_summary(console=...)` | 注入 PyTeXMK 自己的 console（显式形参，不碰模块全局） |

报告读取全部走 duck-type `getattr`，未构造 pytexlogs 模型对象、未调双向转换方法。MK 读取的报告字段：
`tool_results[].entries[]` 的 `level/file/line/text/rule_id`；pipeline 元数据
`diagnostics_complete / references_tracked / outcome / outcome_detail / failed_steps / parse_failures /
fls_missing_inputs / fls_missing_outputs / log_file`。这些字段名与语义必须保留。

**MK 未使用**：`to_csv` / `to_sarif` / editor 跳转；不构造 `LogEntry` / `ReportEntry`，
不调 `to_log_entry` / `from_log_entry`。

## 3. 条目模型定稿（单一模型）

### 3.1 单一 `LogEntry`

保留现有 `LogEntry` 类名（限制改动面），删除 `ReportEntry`。`ParsedLog` / `ToolResult` /
`ToolResultReport` 三个容器统一持有同一个 `LogEntry`。

| 字段 | 类型（内部） | 默认 | 出口策略 | 去留依据 |
| --- | --- | --- | --- | --- |
| `level` | `LogLevel` | 必填 | 出口投影为 `.value` 字符串 | 核心 |
| `file` | `str` | `""` | 字符串，缺失为 `""` | 核心 |
| `line` | `int` | `0` | 数字，缺失为 `0` | 核心 |
| `text` | `str` | `""` | 字符串，单行归一 | 核心 |
| `error_pos_text` | `str` | `""` | 字符串，缺失为 `""` | hints 匹配在用，保留 |
| `rule_id` | `str \| None` | `None` | issue 视图省略键；全量报告为 `null` | baseline 聚合在用 |
| `line_end` | `int \| None` | `None` | `null` | 段落范围，展示消费弱，降级可选元数据 |
| `page` | `int \| None` | `None` | `null` | 展示消费弱，降级可选元数据 |
| `metrics` | `dict[str, Any] \| None` | `None` | 存在则拷贝为 dict，`None` 时省略键 | 坏盒子量级在用，保留 |
| `context` | `str \| None` | `None` | `null` | 错误帧在用，保留 |

### 3.2 等级与出口投影

- 内部一律 `LogLevel` 枚举；`level_from_value` 仅用于入口归一（字符串 → 枚举）。
- 唯一序列化点：`exporters/json.py` 内的 `entry_to_dict(entry, *, view="full" | "issue")`。
  - `full`：`level` 字符串；`file/line/text/error_pos_text` 非空默认；可空字段按上表出 `null`；
    `metrics` 为 `None` 时省略键。
  - `issue`：`level/file/line/text` + 可选 `rule_id`（缺失省略）。
- 不再存在第二份 dict 构造路径；`from_log_entry` / `to_log_entry` / 容器互转类方法全部删除。

### 3.3 引用报告精简

`ReferencesReport` 字段收敛为：

| 保留 | 删除 |
| --- | --- |
| `tracked: bool`、`mode: str`、`total: int`、`added_count: int`、`removed_count: int`、`unchanged_count: int` | `current_keys` / `added` / `removed` / `unchanged`（清单）、`key_counts`、`top_cited`、`summary`、`aux_file`、`bcf_file` |

渲染层只输出一行计数摘要（总数 / 新增 / 移除 / 未变动），不再画 key 清单块与 top-cited 榜。
tracker 内部仍可做 diff 以得到计数，但不把 key 清单带出库。

## 4. 借鉴 PyTeXMK 的目标分层

### 4.1 目录映射

| 目标包 | 职责（对齐 MK 同名层） | 迁自现状 |
| --- | --- | --- |
| `base/` | 横切基础设施：`errors.py`（携带退出码的业务异常，纯类型不依赖 rich/终端）、`version.py`、`i18n.py`（语言上下文，从 formatter 抽出纯语言层）、`console.py`（可选 rich console 构造） | `version.py`；从 `display/formatter.py`、`display/sinks.py` 上提 |
| `config/` | 配置三段拆：`loader.py`（发现/加载）、`schema.py`（纯校验不打印）、`model.py`（`Config` / `IgnoreSpec` 数据类） | 现 `config.py` 单文件拆分 |
| `core/` | 领域层，按限界上下文：`models.py`（条目/容器/元数据）、`level_meta.py`、`hints.py`、`stats.py`、`ignore.py`、`registry.py`、`manager.py`、`engine.py`、`cache.py`、`report.py`、`refs.py`、`state.py`、`logkind.py` | 现 `core/*`；`parse_cache.py` → `cache.py`；`reftracker.py` → `refs.py` |
| `parsers/` | 10 个内置 parser + 抽象基类 | 现状不动 |
| `display/` | 渲染模型 / 纯渲染器 / sink / 文案翻译 / 诊断 notice | 现 `display/*`，`printer.py` 保留薄封装，console 走显式 `console=` 形参 |
| `exporters/json.py` | 唯一 JSON 出口（full / issue 两视图） | 现 `json_exporter.py` 精简 |
| `cli/` | 薄引导 + 按命令模块 + 视图层 | 现 `cli/main.py` 拆分 |

### 4.2 从 MK 借用的约定

- **异常带退出码**：`PyTeXLogsError(code, message)` 业务异常；core 层抛错，CLI 边界统一收口，
  终端只打印一次。配置非法沿用现有 `ConfigError` / `ParseError` 语义。
- **值对象用 `frozen=True, slots=True`**：不可变配置/计划对象；条目与容器保持 `slots=True`。
- **输入描述与落点派生分离**：`run_pipeline` 的长参数收敛为 `PipelineOptions` 数据类（对标 MK
  `BuildPlan`），编排器只读自己那份选项，不再有模块级全局可配置状态。
- **包级 PEP 562 惰性转发**：`import pytexlogs` 不拉起 rich/argparse；`--version` 走快速路径；
  公共名三处登记（`__all__` / `_LAZY` / `TYPE_CHECKING`）规则不变。
- **纯校验不打印**：`config/schema.py` 只收集错误，文案与退出码归 CLI 边界。
- **纯派生不碰磁盘**：路径/落点计算为纯函数，磁盘读写留在 `core/report.py` / `core/state.py`。

### 4.3 保留的硬红线（不变）

- 必须能作为顶级包 `import pytexlogs`；禁止跳出子包的双点相对 import；禁止 import PyTeXMK 模块。
- `rich` 始终可选依赖；无 rich 时终端渲染降级纯文本。
- 不联网、不改系统环境变量、不提交；`uv.lock` 不重写。

## 5. 删除清单（逐项）

### 5.1 代码文件

| 删除 | 关联公共名 / 命令 |
| --- | --- |
| `exporters/csv_exporter.py` | `to_csv` |
| `exporters/sarif_exporter.py` | `to_sarif`、SARIF rule-style 参数 |
| `cli/cache_cli.py` | `cache info` / `cache clear` 子命令 |
| `cli/doctor.py` | `doctor` 子命令 |
| `cli/completion.py` | `completion` 子命令 |
| `integration_demo.py` | `run_demo` |
| editor 跳转链路 | `format_editor_jumps` / `log_editor_jumps`、`--editor`、打开文件参数与 `_open_entries` |

### 5.2 模型 / 字段

- `ReportEntry` 类与其 `from_log_entry` / `to_log_entry` / `to_issue` 方法；
  `ReportLevelLike` 字符串入口仅在 `level_from_value` 内保留归一用途。
- 容器互转方法：`ToolResultReport.to_parsed_log` / `from_parsed_log` / `from_tool_result`、
  `ToolResult.to_report`、`ParsedPipelineReport.to_parsed_logs`、`ParsedLog`→报告 转换点。
- references 重展示字段（§3.3）。
- `aggregate_stats`：面向直方图/CSV 报表的便捷聚合，MK 未用，随 CSV 一并砍；`filter_severity`、
  `parse_log_file` / `parse_log_text` / `parse_auxdir` 保留。

### 5.3 测试

- 同步删除/改写覆盖被砍出口的测试：`test_export_formats.py`（csv/sarif 部分）、`test_cli_cache_doctor.py`、
  `test_completion.py`、`test_exporters_lazy.py` 中被砍部分、editor 跳转用例、references top-cited 用例。
- 保留 parser/hints/engine/config/cache/report 往返/渲染/sink 的测试主体。

## 6. 分阶段实施与验收门

每阶段结束必须通过：`uv run ruff check src tests`、`uv run ruff format --check src tests`、
`uv run pytest tests -v`；阶段内不跨阶段混合改动。

### P0 冻结基线与方案落档

- 记录基线（已完成：1310 passed / 7 skipped）。
- 本方案入 `docs/refactor-plan.md`；更新 playbook 中被本方案覆盖的旧约定。
- 验收：文档齐；代码未动；基线保持绿色。

### P1 砍副产品（行为收敛，不动模型）

- 按 §5.1 / §5.3 删 CSV / SARIF / doctor / cache / completion / demo / editor 跳转；
  从 `__all__` / `_LAZY` / `TYPE_CHECKING` 三处同步除名。
- references 字段与渲染块按 §3.3 收敛；`aggregate_stats` 删除。
- 验收：CLI 仅剩 `check / summary / export(json) / explain / diff`；被砍名字 `AttributeError`；
  测试全绿；报告 JSON 中 references 只剩计数与 tracked。

### P2 单一模型合并（核心）

- 三容器统一持有 `LogEntry`；删 `ReportEntry` 与全部映射拷贝；等级内部只存枚举。
- `exporters/json.py` 落地唯一 `entry_to_dict`（full / issue）；`report_to_issues` 改走它。
- 验收：全仓 grep 无第二份条目 dict 构造；容器间不再互转；等级枚举在出口前不被序列化；测试全绿。

### P3 JSON 契约定型

- `REPORT_SCHEMA_VERSION` 升 4；空值策略按 §3.1 固定；`load_report` 对旧版本/形状直接报错并提示
  重新生成（不写迁移）；baseline diff 只读新格式。
- 补往返契约测试：写 → 读 → 字段形状断言；旧文件拒绝回读断言。
- 验收：JSON 快照形状单一；旧 baseline 触发明确错误；测试全绿。

### P4 分层重组（对齐 MK）

- 按 §4.1 拆 `config/`、上提 `base/`、`core/` 模块改名归位；`PipelineOptions` 数据类收敛
  `run_pipeline` 参数；CLI 拆 `bootstrap.py` + 命令模块 + `views.py`。
- MK 侧经 `print_summary(console=...)` 显式注入自己的 console，库内不保留模块级全局
  或 setter（MK 侧改动作为独立 follow-up）。
- 验收：包级惰性导出保持；`import pytexlogs` 不拉起 rich/argparse；目录分层落地；测试全绿。

### P5 文档与打包核对

- 更新 README / README.en / api-guide / CHANGELOG / hints-reference；删除 r3 闸门文档
  （其结论已被本方案取代；P2 完成后即可移除）。
- `make whl`；wheel 独立安装后验证 `import pytexlogs` 与 `pytexlogs --version` 不依赖 PyTeXMK，
  rich 仍为可选；`uv lock --locked` 校验锁文件一致。
- 验收：wheel 隔离环境可导入；锁文件未改；文档与代码一致。

## 7. 风险与护栏

- **等级枚举泄漏到 JSON**：P2 后评审序列化点，确认出口前 `level` 始终是枚举，字符串只在投影函数内出现。
- **渲染层回退到字符串等级**：renderer/sinks 统一走 `level_from_value` 与 `level_meta`，不各自建表。
- **rich 硬依赖回潮**：新增控制台构造必须走可选导入路径；无 rich 环境跑 CLI 降级测试。
- **锁文件被非锁定解析改写**：本轮不改依赖，锁文件不动；后续改依赖走 `uv lock`，不用非锁定 `uv sync`/`uv run` 自动重写。
- **MK 跟随改动**：§2 绑定清单是重构红线；P4 后在 MK 侧删重复实现、改公开 console 注入，单独提交。

## 8. 待确认的开放项（执行中按默认值落地）

- 类名沿用 `LogEntry`（默认，不改名 `Entry`），限制 147 处引用的改动面。
- `line_end` / `page` **两个字段都保留**（已拍板）：作为可选元数据随条目携带；`line_end` 供盒子排行行范围显示与后续区间定位/去重，`page` 供缺源码行号时的页号兜底；不新增展示出口。
- `export` 命令保留 `text`（终端摘要）与 `json` 两种输出；`diff --format json` 保留。
- editor 跳转列入删除（MK 未用；若后续需要可按公开 sink 能力重做）。
