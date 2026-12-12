# R3 数据模型合并闸门 · 快照比对结论

> 范围：R3 闸门只做只读盘点与快照比对，**未改动** `core/models.py`、三个 exporter 与任何序列化出口。
> 基线（采集时刻）：`1253 passed, 7 skipped`；`ruff check` / `ruff format --check` 全绿；版本 `0.6.6`。
> 遍历 fixtures：`tests/fixtures/` 下全部 14 个 `.log` / `.blg`（含 `real_miktex/` 12 个真实 MiKTeX 日志）。

## 1. 闸门输入与方法

按规划 §5.2 的前置闸门逐项执行：

1. 导出 fixtures 全量 JSON / CSV / SARIF 快照（探针读取 `run_pipeline` 产物，不落仓库样本文件）；
2. 记录每个序列化字段名、层级、空值形态；
3. 比对两套模型之间是否存在「仅为枚举/字符串差异」的冗余字段；
4. 输出合并收益、兼容成本、必须保留的序列化形状与闸门结论。

## 2. 两套模型字段对照

| 字段 | `LogEntry`（运行时） | `ReportEntry`（JSON 安全） | 差异说明 |
| --- | --- | --- | --- |
| `level` | `LogLevel` 枚举 | `str = "info"` | **唯一类型差异**：枚举 ↔ 字符串；双向经 `level_from_value` / `.value` 转换 |
| `file` | `str`（非空，默认 `""`） | `str \| None = None` | 可空归一：`""` ↔ `None` |
| `line` | `int`（非空，默认 `0`） | `int \| None = None` | 可空归一：`0` ↔ `None`；非法值在 `from_log_entry` 归 `0` |
| `text` | `str` | `str = ""` | 一致 |
| `error_pos_text` | `str = ""` | `str \| None = None` | 可空归一：`""` ↔ `None` |
| `rule_id` | `str \| None = None` | `str \| None = None` | 一致 |
| `line_end` | `int \| None = None` | `int \| None = None` | 一致 |
| `page` | `int \| None = None` | `int \| None = None` | 一致 |
| `metrics` | `dict[str, Any] \| None = None` | `dict[str, Any] \| None = None` | 一致；转换时拷贝 dict |
| `context` | `str \| None = None` | `str \| None = None` | 一致 |

**判定**：两套模型字段集合**完全一一对应**，不存在一方独有、另一方缺失的字段，也没有仅为承载枚举/字符串差异而存在的冗余字段。唯一语义差异是 `level` 类型，以及 `file/line/error_pos_text` 的可空性归一化。

## 3. 双向转换点清单

### 3.1 条目级

| 位置 | 方向 | 说明 |
| --- | --- | --- |
| `ReportEntry.from_log_entry` | 运行时 → 报告 | 等级转字符串；`line` 非法归 `0`；空值归一；`metrics` 拷贝 |
| `ReportEntry.to_log_entry` | 报告 → 运行时 | `level_from_value` 还原枚举；`file` 缺省 `""`；`line` 缺省 `0`；`error_pos_text` 缺省 `""`；`metrics` 拷贝 |
| `json_exporter._report_entry_to_log_entry` | 报告 → 运行时 | 导出 CSV/SARIF/展示前折成枚举条目 |
| `engine._entry_to_report` | 运行时 → 报告 | 已是 `ReportEntry` 直接复用，否则走 `from_log_entry` |

### 3.2 容器级

| 位置 | 方向 | 说明 |
| --- | --- | --- |
| `ToolResultReport.from_parsed_log` | 运行时 → 报告 | 逐条 `from_log_entry` + `fill_report_rule_ids` + 重算 stats |
| `ToolResultReport.to_parsed_log` | 报告 → 运行时 | 逐条 `to_log_entry` 还原 `ParsedLog` |
| `ToolResult.to_report` | 运行时 → 报告 | 逐条 `from_log_entry` + 填充 rule_id + 重算 stats |
| `ToolResultReport.from_tool_result` | 运行时 → 报告 | 委托 `ToolResult.to_report()` |
| `ParsedPipelineReport.to_parsed_logs` | 报告 → 运行时 | `[tool.to_parsed_log() for tool in self.tool_results]` |
| `manager` / `renderer` / `cli.main` / `integration_demo` | 容器往返 | 分别调用 `to_report` / `to_parsed_log` / `to_parsed_logs` |

### 3.3 反序列化

| 位置 | 说明 |
| --- | --- |
| `core/report.dict_to_report` | JSON dict → `ParsedPipelineReport`；`entries/suppressed_entries` 还原为 `ReportEntry`；未知字段进 `custom_fields`；未知等级归 `info` 并留 warning |

### 3.4 类型标注现状

转换面唯一的 `Any` 是 `ToolResultReport.from_tool_result(result: Any)`；其余转换面已用具体类型。`metrics` 值本身仍是 `dict[str, Any]`（结构化数值，允许异构），不属于待收紧项。

## 4. 序列化快照

### 4.1 JSON 顶层键（完整报告路径，`ParsedPipelineReport`）

`__format__`, `auxdir`, `config_ignored`, `custom_fields`, `generated_at`, `hints`（`include_hints=False` 时省略）, `jobname`, `meta`, `pipeline`, `pytexlogs_version`, `pytexmk_version`, `references`, `report_schema`, `report_write`, `root_file`, `schema_version`, `severity_counts`, `tool_results`。

### 4.2 result 级键

`auxdir`, `category`, `entries`, `fls_file`, `importance`, `jobname`, `outcome`, `parse_exception`（可选）, `source_path`, `stats`, `tool_name`。

### 4.3 entry 级键与空值形态

条目键集合（10 个，全部 fixtures 恒定）：

```
context, error_pos_text, file, level, line, line_end, metrics, page, rule_id, text
```

实测空值形态**随输入路径分叉**，合并模型时必须逐条保留：

| 路径 | `rule_id` 空 | `metrics` 空 | `context` 空 | `error_pos_text` 空 | `line_end/page` 空 |
| --- | --- | --- | --- | --- | --- |
| 完整报告（`asdict`，全报告路径） | `null` | `null` | `null` | `null` | `null` |
| `ToolResult` 列表（`asdict`） | `null` | `null` | `null` | `""` | `null` |
| `ParsedLog`（`_log_entry_to_dict`） | `""` | `{}` | `""` | `""` | `null` |
| 单条 `LogEntry`（`_log_entry_to_dict`） | `""` | `{}` | `""` | `""` | `null` |
| `ToolResultReport` 列表（`_result_to_dict`） | `""` | `{}` | `""` | `""` | `null` |

> 注意：`line_end` / `page` 在所有路径都保留 `null`，不做空值归一；`metrics` 只在归一化路径从 `None` 变成 `{}`，完整报告路径仍为 `null`。这套分叉是既有外部契约的一部分。

### 4.4 CSV

固定 9 列，表头顺序：

```
file,line,level,category,tool,text,hint,source_path,rule_id
```

- `rule_id` 仅在末尾追加；前 8 列与旧版位置一致；
- 以 `= + - @ \t \r` 开头的单元格加单引号前缀防公式注入；
- `include_hints=False` 时 `hint` 列为空串；
- `metrics/context/line_end/page/error_pos_text` 不进 CSV。

### 4.5 SARIF（v2.1.0 子集）

result 键：`ruleId`, `level`, `message.text`, `locations[0].physicalLocation.artifactLocation.uri`, `region.startLine`（可选 `endLine`）, `partialFingerprints.pytexlogs/v1`；可选 `properties.pytexlogs/hint`。

rule 定义键：`id`, `name`, `shortDescription.text`, `defaultConfiguration.level`, `properties.tags`。

- `ruleId` 形态：`pytexlogs/{rule_id}`；`rule_id` 缺失时退化为 `pytexlogs/{level}`（`--sarif-rule-style=level` 走旧语义）；
- 指纹不含行号：`sha1(file_uri | 归一化文本)`；
- 非 error/warning 条目降级为 `note`。

### 4.6 fixtures 遍历一致性

14 个日志遍历后：entry 键集合**只有一种**（§4.3 的 10 键）；CSV 表头唯一；SARIF result/rule 键集合唯一。未发现按工具或日志类型分叉的隐藏字段。

## 5. 冗余字段判定

- 无冗余字段：两侧 10 个字段一一对应；
- 无「仅为枚举/字符串差异」而重复定义的字段；
- 可空性差异是投影策略（运行时非空默认值、报告层允许 `None`），不是额外信息承载；
- 结论：**字段层面合并没有去重收益**，潜在收益只在类型统一与映射代码收敛。

## 6. 合并收益（若未来重启）

1. 消除条目级双向映射代码（`from_log_entry` / `to_log_entry` / 导出层内部转换），降低两侧字段漂移风险；
2. 内部只保留一套条目规范，等级在比较/过滤/序列化时再投影为枚举或字符串；
3. 转换面 `Any`（`from_tool_result`）可一并收紧；
4. 空值归一化可集中到单一出口，消除 §4.3 的路径分叉（**前提**：先确认无外部消费方依赖现有分叉形状）。

## 7. 兼容成本与必须保留的序列化形状

### 7.1 必须原样保留

- JSON 条目 10 个键名与层级；§4.3 五条路径各自的空值形态；
- CSV 9 列表头、列顺序、公式注入前缀、`rule_id` 末尾追加位置；
- SARIF `ruleId` 前缀、指纹口径、`note` 降级、可选 `properties.pytexlogs/hint`；
- 顶层 `__format__` / `report_schema` / `meta` / `hints` 等键与可选省略规则；
- 反序列化契约：未知字段进 `custom_fields`、未知等级归 `info`、`REPORT_SCHEMA_VERSION = 3`；
- 公共 API：`LogEntry`、`ReportEntry` 均在顶层 `__all__` 公开导出；`to_log_entry` 是 PyTeXMK 等外部消费方构造运行时条目的入口，签名与语义不得破坏。

### 7.2 主要兼容成本

- **序列化空值分叉**：同一字段在不同输入路径下分别可能是 `null` / `""` / `{}`；统一模型若顺手归一，会改变既有 JSON 形状，需逐消费方确认；
- **外部调用方未盘点**：`to_log_entry` / `from_log_entry` / `to_report` 的外部（PyTeXMK）使用情况无法在本仓库内闭环核实；
- **多转换点耦合**：条目级 4 处、容器级 6 处、反序列化 1 处，任何一侧类型变更都要全链路同步；
- **等级双类型口径**：展示层/过滤层依赖枚举比较，报告层/序列化依赖字符串；合并后必须明确「内部存哪一种、在哪一层投影」。

## 8. 闸门结论

**闸门不通过。本轮维持两套模型，不动 `models.py` 与 exporter 序列化出口。**

理由：

1. 字段层无冗余，合并去重收益有限；
2. 序列化空值存在五条路径分叉，属既有外部契约，当前没有外部消费方盘点结论支撑统一；
3. 外部（PyTeXMK）调用面未闭环，`to_log_entry` 入口不可贸然改签名；
4. R3 属高风险合并，按规划闸门制前置条件尚未满足。

### 重启合并的前置条件（满足后再单开一轮）

1. 盘点外部消费方：列出 `LogEntry` / `ReportEntry` / `to_log_entry` / `from_log_entry` / `to_report` 的全部调用点与依赖的 JSON 形状；
2. 先引入单一序列化归一出口，把 §4.3 的路径分叉集中并登记为一次显式契约变更（或保持分叉到适配层）；
3. 明确内部条目存枚举还是字符串，等级投影只留在比较/过滤/序列化层；
4. 补往返回归：JSON → 报告模型 → 运行时模型 → JSON 字段逐一致；现有 exporter 快照测试零改动通过；ignore 规则、基线 diff、SARIF rule_id 路径回归全绿；
5. 转换面 `Any` 收紧为具体类型，随合并批次单独提交。

## 9. 附：观察项（本轮不改动）

- `models.py:304` 的 `except TypeError, ValueError:` 写法虽在当前解释器下可同时捕获两类异常，但与常规 `except (TypeError, ValueError):` 写法不一致，建议后续风格批次统一（不影响行为）；
- registry 扩展加载防御分支、latex 盒子/度量深分支、hints 散点覆盖仍是已知覆盖率缺口，与 R3 合并无关，单列后续批次。
