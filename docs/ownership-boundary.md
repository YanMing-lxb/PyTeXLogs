# 职责边界与测试契约分析（pytexlogs / pytexmk）

> 配套 [`refactor-plan.md`](./refactor-plan.md)。结论基于重构前 0.6.6 时期代码（`1242 passed / 7 skipped`）逐项核对。
> 目的：划清哪些能力属于库（pytexlogs）、哪些属于上层应用；解释"测试与 monkeypatch 契约"到底绑住了什么，
> 以及后续按新边界拆分时测试应当怎么改——**测试可以重写，不构成保留旧布局的理由**。
>
> **后续状态（0.6.7）**：§2 描述的 `cli/main.py` 上帝模块与私有 helper 已在 0.6.7 的分层重组中拆分/归位，
> 该节作为当时的边界分析存档；§4 的测试耦合清单同样是重构前实测，0.6.7 已把 CLI 测试切到入口 /
> `core` seam，下列私有符号 import 与 `sys.modules` 补丁已不存在。§3 列出的上层应用本地重复 helper
> 仍属调用方 follow-up，尚未删除。0.6.7 起库侧不再认识调用方包名，状态存储只暴露通用命名空间方法；
> §6 所述拆分已完成。

## 1. 判定原则

| 层 | 归属 | 只回答的问题 | 依赖方向 |
| --- | --- | --- | --- |
| `core/` | pytexlogs 库 | 这条日志是什么等级、什么规则、统计多少、是否被忽略、基线里有没有、结局/FLS 事实如何 | 不 import `cli/`，不打印，不读 argv |
| `display/` | pytexlogs 库 | 把领域结果渲染成纯数据行 / sink；可选 rich 降级纯文本 | 只读 core 模型，不做门禁决策 |
| `config/` | pytexlogs 库 | 配置发现、schema 校验、归一为 `Config` | 纯函数，不打印 |
| `cli/` | pytexlogs 的**参考命令行** | 参数解析、输入适配、编排调用、退出码、终端文案组装 | 调 core/display；是薄边界 |
| pytexmk | 应用 | 跑哪些工具、编几轮、复用/交付；自己 CLI 的 flags；是否放行 CI；Markdown/面板版式；业务文案；watch；产物 hash 基线 | 只调 pytexlogs 公共 API，不碰库私有模块 |

一条硬判据：**同一段逻辑如果脱离命令行、被另一个程序（MK 或别的调用方）复用也成立，它就属于 core；只有绑住 argv、终端退出码或某套版式的部分才留在 cli/。**

## 2. 重构前 `cli/main.py` 函数归类（0.6.6 存档）

`main.py` 当时约 1023 行，20 个函数/类。按上面的判据分三类：

### 2.1 属于领域，应提升到 `core/`（现在被困在 CLI 里）

| 现状函数 | 建议落点 | 理由 |
| --- | --- | --- |
| `_entry_key` | `core/report.py` | 基线去重键是领域规则（rule 键 + 归一文本键），与 argv 无关 |
| `_filter_against_baseline` | `core/report.py` | 读基线、过滤新增条目、重算统计；纯领域流程，`load_baseline_report` 已在 core |
| `_budget_violations` | `core/budget.py`（新） | 纯函数：报告 + 限额 → 违规记录列表；**只评估超没超，不决定退出码**。文案留在 display/cli |
| `_collect_fls_missing` | `core/fls.py` | FLS 缺失收集是事实聚合，`fls.py` 已有 inspect/find 入口 |
| `_report_from_results` | `core/report.py`（或 engine） | 把结果列表装配成 `ParsedPipelineReport` 的领域装配；jobname/root 推导可拆纯函数 |
| `_find_tex_in_dir` / `_find_jobname_from_logs` / `_iter_project_dirs` / `_other_job_logs` | `core/paths.py`（io 层） | 目录发现、jobname 推导、同目录其它 job 识别，是文件系统事实；扫描本身不打印，提示文案再交回 cli |
| `_aggregate_stats` | 删包装，直接调 `core.stats.aggregate_stats` | 底层已在 core，CLI 这层只是转发 |
| `_job_sections` | `display/` 视图分组 | 按 jobname 分组是展示编排，不是 CLI 调度 |

### 2.2 属于 CLI 边界，留在 `cli/`

| 现状函数/代码段 | 性质 |
| --- | --- |
| `main` 调度、`_subparser_for`、`args.py` 的解析与 argv 归一 | 参数解析与命令路由 |
| `_explicit_flags` / `_explicit_config_flags` / `_mentions_option` / `apply_config` | argv 与配置的优先级判定（CLI 专属） |
| `_collect_from_paths` | 输入适配层：stdin 读取、文件/目录分发、缺失路径收集、即时警告；内部调 core 收集器后应瘦身为薄适配 |
| 退出码决策：`_has_errors` / `_has_warnings`、各 `fail_on_*` 分支、budget 退出、输出文件写入、color/console 构造、header/tail 文案组装、`_print_ignored` | 应用边界：把领域结论翻译成进程退出码与终端文本 |

### 2.3 灰色地带：阈值与门禁配置

`max_warnings` / `max_rule` / `max_non_error` / `fail_on` 当前三段都在：

- **schema 校验**（`config/schema.py`）：留库，通用非负整数/枚举校验；
- **阈值评估**（应进 `core/budget.py`）：留库纯函数，产出违规记录；
- **是否据此返回 1**：归调用方——pytexlogs 自己的 CLI 可以这么做，MK 也可以按自己的门禁策略决定，库不替调用方下放行结论。

## 3. 还留在 pytexmk、本应来自 pytexlogs 的重复实现

MK `core/reporting/diagnostics.py` 里仍有一批本地 helper，库侧已有对应公共入口，属于后续 MK follow-up 删除项：

| MK 本地实现 | 应改用的 logs 入口 |
| --- | --- |
| `_severity` / `_level_name` | `level_from_value` + `LogLevel.severity` / `core/level_meta.py` |
| `_iter_entries`（遍历+排序） | `report.iter_entries()` / `sorted_entries()` |
| `_entry_hint` 包装 | `hint_for_entry`（现在只是透传 jobname/root/tool/lang） |
| `parsed_logs`（按 `id(tool)` 分组 + 转换） | `ToolResultReport.to_parsed_log(entries=...)` + 报告视图分组 |
| `_entry_issue`（单行归一、rule_id 回退） | `report_to_issues` / 条目 issue 序列化视图 |
| `_apply_pipeline_meta` | `PipelineMeta` 派生访问器（`is_available` / `is_complete` / `parse_failures_text` 等） |
| 配置发现 / 指纹缓存 | `find_config_file` / `load_config` |

**MK 应保留**：`LogSummary` 视图结构、放行/失败决策、Markdown 表格与面板版式、编译编排循环、watch、产物 hash 基线。这些是应用策略，不是日志解析领域知识。

## 4. "破坏测试与 monkeypatch 契约"具体指什么（重构前实测）

上一轮 P4 没有把 CLI 按命令拆成独立模块，给出的理由是"会破坏测试与 monkeypatch 契约"。这里的"契约"**不是外部用户契约，而是仓库自测对当前内部布局的耦合**。实测分三层：

### 4.1 直接 import 私有下划线符号（测试把内部函数当公共 API 用）

| 测试文件 | 直接取用的私有符号 |
| --- | --- |
| `test_check_budgets.py` | `_budget_violations` |
| `test_cli_stats_round7.py` | `_aggregate_stats` |
| `test_cli_report_pipeline.py` | `_collect_from_paths` |
| `test_project_config.py` | `apply_config` |
| `test_round11_ux.py` | `_other_job_logs`、`_subparser_for` |
| `test_round13_review_fixes.py` | `_explicit_config_flags`、`_mentions_option` |
| `test_rule_ids.py` | `_entry_key`、`_filter_against_baseline` |

### 4.2 在模块属性上打补丁（monkeypatch 挂死在 `pytexlogs.cli.main`）

| 测试文件 | 补丁点 |
| --- | --- |
| `test_065_contracts.py` | `sys.modules["pytexlogs.cli.main"]._collect_from_paths = fake` |
| `test_round10_cli.py` | `_cli_main_module._collect_from_paths = fake` |
| `test_cli_fastpath.py` | `main_module.build_parser = boom / counted` |
| `test_summary_layout.py` / `test_065_contracts.py` | `display.printer.print_summary` / `render_summary` |

### 4.3 耦合点拆解

1. **模块路径耦合**：测试写死 `pytexlogs.cli.main`。函数一旦挪到 `core/budget.py` 或 `cli/commands/check.py`，import 路径立即失效。
2. **私有名字耦合**：下划线函数被测试当成稳定入口；改名、删转发包装就 break。
3. **补丁点耦合**：monkeypatch 依赖"目标就是 main 模块的属性"；模块拆分后补丁挂不到新模块上。

### 4.4 为什么这不是必须遵守的契约

- 这些是仓库自己的单元测试，不是 MK 或第三方 `import` 的公开 API；下划线前缀本来就承诺"实现细节，可随时调整"。
- 真正对外的契约只有 §3 表里那些库公共入口，以及 MK duck-type 读取的报告字段；它们不受 CLI 内部布局影响。
- 被旧测试绑住，等于让"当前文件怎么摆"锁死了未来的分层。这是**测试债**，不是设计约束。测试应当描述行为（输入什么、退出码/输出/领域结果是什么），而不是描述函数住在哪个文件、叫什么下划线名字。

## 5. 按新边界重写测试的原则

1. **领域函数在新家单测**：baseline 匹配、budget 评估、FLS 收集、paths 发现，直接调 core 函数，构造 fixture 报告，断言返回的过滤结果/违规记录/缺失清单，**不经过 CLI**。
2. **CLI 测试只走入口**：调 `main(argv=...)` 或 `build_parser()`；需要替身时打在 core seam 上（如 `core.engine.run_pipeline`、`core.report.load_baseline_report`），而不是 main 的私有 helper。
3. **退出码/文案测试**：喂 fixture 报告、stub core 层，断言 return code 与 stdout/stderr 文本；不 import 任何 `_` 开头符号。
4. **渲染测试**：继续挂 `display.printer` 的公共函数名（`render_summary` / `print_summary`），这是稳定出口；模块内部重组不影响。
5. **删掉只测私有细节的用例**：前缀归一、内部分组键这类断言，转到对应 core 单测覆盖；CLI 层只保留端到端行为断言。
6. **拆分命令模块时测试同步改 import**：允许一次性改测试，不为旧布局保留兼容转发层。

## 6. 建议的后续落地顺序（follow-up）

1. **领域提升**：baseline 匹配、budget、FLS、paths 进 core；`main.py` 只留输入适配与调度。
2. **CLI 拆分**：`bootstrap.py` 解析 → `commands/check.py` / `summary.py` / `export.py` / `explain.py`；文案归 `views.py`；`main.py` 仅做路由。
3. **测试改造**：先补齐 core 单测，再把 CLI 测试切到入口 seam，最后清理旧的私有符号 import 与模块补丁。
4. **MK follow-up**：删 §3 表内本地重复 helper，改调 logs 公共入口；console 经 `print_summary(console=...)` 显式注入，库内不保留全局 setter。

> 上述提升、CLI 拆分与测试改造已在 0.6.7 完成（`core/budget.py` / `core/paths.py` / `core/fls.py`、
> `cli/commands/*`、`tests/` 改为走入口与 core seam）；遗留的只有 §3 所列 MK 本地重复 helper
> 的调用方 follow-up，库侧不再为它保留专用入口。
