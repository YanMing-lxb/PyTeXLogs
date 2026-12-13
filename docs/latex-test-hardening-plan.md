# LaTeX 解析器测试补强计划

> 基线日期：2026-12-14。对象：`src/pytexlogs/parsers/latex.py` 及其测试、夹具、CI 门禁。

## 1. 结论

**现有测试数量不算少，但还不能证明“所有可能发生的情况”都被覆盖。**

- LaTeX 专用测试文件 8 个、**47 个 test 函数**；如果把间接调用 LaTeX 解析器的 API、CLI、pipeline、hints 测试算进来，**145 个 test 函数**。
- 全量测试为 `1448 passed, 7 skipped`，行覆盖看似很高，但 `latex.py` 的分支覆盖只有 **89.37%**，仍有 **27 个 partial branch**。
- 真实 `.log` 夹具共 18 个：10 个来自 MiKTeX 26.5 + Windows；6 个来自 TeX Live 2022/dev/Debian + Linux（P1 新增，含 pdflatex normal/file-line/nonstop/no-output/fatal 与 xelatex missing-glyph）；1 个 `latex_real` 是 “MiKTeX 25.4 头部 + POSIX `/usr` 路径”的混合样本；1 个 `sample.log` 是 460 B 的 TeX Live 2024 最小样本。**仍没有 MacTeX 日志，也没有真实 macOS 构建日志。**
- 现有用例大多是“单行正则 + 单点断言”，能锁住历史修复，但不能系统覆盖引擎 × 发行版 × 交互模式 × 结构异常的组合。
- 本轮还发现一个真实缺陷：`LatexLogParser._normalize_log_text()` 使用 `.replace("\r", "")`，**CR-only 日志会被合并成一行**（例如两个 warning 变成一条）。这不是测试不足，而是归一化逻辑错误，应作为 P0 修复项。

因此目标不是追求“100% 行覆盖”，而是：

1. 把已知语义风险收敛到可维护的测试矩阵；
2. 对矩阵之外的输入验证“不崩溃、不串文件、不污染条目、统计自洽”；
3. 让 Windows / Linux / macOS 上的期望一致或有明确契约；
4. 用 CI 门禁阻止覆盖率与真实语料回退。

## 2. 当前基线

| 指标 | 当前值 | 说明 |
| --- | ---: | --- |
| 全量测试 | 1448 passed, 7 skipped | P1 后最近一次全量 |
| LaTeX 专用 test 函数 | 47 | `test_latex_*`、`test_round10_latex.py`、`test_latex_corpus_matrix.py` 等 |
| 触达 LaTeX 的 test 函数 | 145 | 含 API/CLI/pipeline/hints 间接测试 |
| `.log` 夹具 | 18 | 真实 MiKTeX 10 个 + 真实 TeX Live 6 个 |
| 真实 TeX Live 全量日志 | 6 | 2022/dev/Debian + Linux；P1 新增 |
| MacTeX / macOS 真实日志 | 0 | P5 采集或 macOS runner |
| `latex.py` 行覆盖 | 97%（571/589） | 18 行未覆盖 |
| `latex.py` 分支覆盖 | 89.37%（227/254） | 27 个 partial branch |
| CI | Windows 全量 + Linux smoke | 无 macOS；无 LaTeX 专属语料门禁 |

覆盖率命令：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q `
  --cov=pytexlogs.parsers.latex --cov-report=term-missing --cov-branch
```

## 3. 已确认的主要缺口

### 3.1 真实语料矩阵缺口（P0/P1）

| 维度 | P1 后现状 | 剩余风险 |
| --- | --- | --- |
| 发行版 | MiKTeX 26.5 10 个 + TeX Live 2022/dev/Debian 6 个 | 仍无 MacTeX；TeX Live 版本偏旧 |
| 引擎 | pdflatex / xelatex / lualatex 均有样本 | 缺 `latex`/`dvips`；TeX Live LuaLaTeX 因 `luaotfload-main` 缺失，暂不作为干净样本 |
| 操作系统 | Windows + Linux 真实路径 | macOS 的 `/Users`、大小写、换行未验证 |
| 交互模式 | `-file-line-error`、`nonstopmode` 已成矩阵 | `batchmode`、`-halt-on-error` 仍未覆盖 |
| 日志完整性 | 正常、fatal、no-output、缺字形均有真实样本与 golden | 截断日志仍以合成样本为主 |
| 夹具来源 | `latex_corpus/manifest.json` 记录引擎/发行版/平台/命令/SHA/脱敏；golden 快照已建立 | MiKTeX 旧夹具的精确编译参数未保留，manifest 已标注 |

### 3.2 结构/语义缺口（P0/P1）

| 类别 | 现有覆盖 | 缺口 |
| --- | --- | --- |
| 文件栈 | 嵌套、连续 `)`、`))`、URL 括号、含空格路径 | 79 列折行路径、EOF 处折行、路径后缀完整即停、非文件 `(` 不弹栈 |
| 页面标记 | `[1]`、`[]`、`[1{...pdftex.map}]`、`[iv]`、`(7)` | 标记紧跟 warning、标记与正文同行、连续标记、多页标记组合 |
| `!` 错误帧 | `!`、`l.N`、fatal、上下文 | `file.tex:12:` 的完整矩阵、`Runaway argument?` 多行、`Emergency stop`、无 `l.N`、连续多个错误帧 |
| 宏包/类警告 | Package/Class/Font/nag/biblatex 有零散用例 | 专用分支优先级、续行 `(foo)`、`PackageWarningNoLine`、Module 警告、`(re)run Biber` 续行 |
| 坏盒子 | overfull/underfull、paragraph、output active | 六类正则组合、`\vbox`/`\hbox` 全组合、单行号 vs `lines a--b`、罗马页号/空页号、多个盒子混排 |
| 缺字形 | 聚合、字体分离、单条保留、CJK hint | 超过 8 个 distinct glyph 的省略号分支、折行缓冲、缓冲被新条目打断、EOF 截断组合 |
| 编码/IO | BOM、CRLF | **CR-only 当前有真实 bug**；UTF-16、Latin-1/CP1252、GB18030、ANSI 颜色、NUL、无效字节、空日志、超长单行 |
| 生命周期 | 连续条目不二次 flush、截断 EOF flush | 同一 parser 多次 `parse`、切换 `root_file`、`parse_lines`、空输入、只有 `Transcript written` |
| 路径契约 | 有跨平台绝对路径测试 | `_get_current_file()` 使用 `os.path.normpath`，POSIX 子目录在 Windows 上会变成反斜杠；当前无契约测试 |

### 3.3 分支缺口（27 个 partial branch）

按性质分成三类，不能一律“造日志刷覆盖”：

| 位置 | 分支含义 | 性质 | 建议 |
| --- | --- | --- | --- |
| 153 | 折行片段行尾/行首有空白 | 语义 | 补折行路径含空格用例 |
| 206/208/212 | `_looks_like_entry_start` 的空行、`!`、`Missing character` | 私有 helper | 直接单测 |
| 251→260 / 258→260 | `_box_metrics` 正则未命中 | 异常输入 | 单测残缺 box 短语 |
| 254-255 | `float()` `ValueError` | 不可达 | 正则已保证数字；加 `no cover` 并写理由 |
| 289→293 | outcome detail 无匹配行 | 语义 | fatal/no_output 但无 detail 行 |
| 367→380 | 折行栈循环未进入 | 语义 | EOF、无续行、后缀完整即停 |
| 503/595/990 | 私有方法收到 `None` | 防御守卫 | 直接单测或证明不可达 |
| 631/641/660/773/788/803/817/832/848/862/878/910 | 无 current 时收尾/建条目 | 生命周期 | 以 stack/page/warning 作为首行 |
| 732→735 | 缺字形缓冲以 `!`/`?` 结尾但不闭合 | 语义 | 两行缺字形 + `?` 续行 |
| 1018→1020 | 坏盒子只有单行号 | 语义 | `at line 10` 而非 `lines 10--11` |
| 1088/1089 | 空前缀 | 私有 helper | 直接单测 |
| 1111→1120 | `(` 后不是文件路径 | 语义 | `(see ...` 不得入栈/弹栈 |

### 3.4 测试方法缺口

- **断言偏弱**：大量 `assert "xxx" in entry.text`，没有同时校验 `file`、`line`、`rule_id`、`metrics`、`outcome`；正则改对但归属错了仍可能通过。
- **缺少 golden snapshot**：没有对完整日志的 entries/stats/outcome 做 canonical JSON 快照，无法发现“文本没变但结构漂移”。
- **缺少属性/模糊测试**：没有对“重复解析一致、统计自洽、页面标记不成为条目、文件栈不串行”等不变量做批量验证。
- **缺少变异测试**：不知道断言能否杀死一个被改坏的条件分支；高覆盖率可能只是“执行过”。
- **缺少集成快照**：LaTeX 日志从 `parse_log_text` → `run_pipeline` → report/JSON/SARIF → `diff` → CLI 退出码，没有一条完整链路快照。

## 4. 目标与验收标准

### 4.1 目标

1. **真实语料矩阵**：TeX Live 2025、MiKTeX 26.5、MacTeX 2025 各至少一组；覆盖 pdflatex/xelatex/lualatex；每组至少含正常、fatal、no-output、截断中的两类。
2. **合成边界矩阵**：用声明式 manifest 覆盖折行、错误帧、警告优先级、坏盒子、缺字形、页面标记、编码、生命周期。
3. **分支收敛**：未文档化的 partial branch 归零；确有必要的 `no cover` 必须写明不可达理由。
4. **跨平台一致**：Windows/Linux/macOS 跑同一套语料；路径分隔符、换行、终端编码差异要么有契约测试，要么明确记录为平台相关。
5. **不变量兜底**：确定性模糊测试在 CI 跑固定种子；本地可扩大到 10k 条，不允许崩溃、非确定性或统计不自洽。

### 4.2 验收标准

- 15 个 P0/P1 矩阵用例全部落地（见第 6 节）。
- `latex.py` 行覆盖 ≥ 97%，分支覆盖 ≥ 95%，未文档化 partial branch = 0。
- 真实日志 manifest 覆盖：3 引擎 × 2 发行版（MiKTeX/TeX Live）+ 至少 1 个 MacTeX/macOS 样本。
- `tools/latex_fuzz_smoke.py` 在 CI 至少 1,000 条、本地至少 10,000 条通过。
- Windows + Linux + macOS CI 全绿；若 macOS runner 不可用，至少保留可本地执行的命令与 fixture。
- 所有真实日志含来源、引擎、发行版、编译参数、脱敏说明、SHA256。
- 新增/修改文档与代码行为一致，CHANGELOG 记录解析行为变化。

## 5. 分层实施方案

### P0：基线与真实缺陷（约 0.5 天）

1. 修复 `_normalize_log_text()`：
   - 现状：`replace("\r", "")` 会把 CR-only 日志的多行合并为一行。
   - 目标：统一为 `.replace("\r\n", "\n").replace("\r", "\n")`，并补 CR-only 回归测试。
2. 用 `tools/latex_test_audit.py` 固化当前基线，生成 JSON/Markdown 报告。
3. 用 `tools/latex_fuzz_smoke.py` 跑固定种子，确认当前解析器不崩溃、可重复。
4. 明确 `LogEntry.file` 的跨平台契约：是保留宿主分隔符，还是统一 `/`？建议对“日志内相对路径”统一 `/`，对 `C:\`/`/Users` 这类外部绝对路径保留原风格；先写契约测试再改实现。

### P1：真实语料与 golden 快照（约 1 天）

1. 建 `tests/fixtures/latex_corpus/`，子目录按 `texlive/`、`miktex/`、`mactex/` 分。
2. 每个夹具写 `manifest.json`：引擎、发行版、平台、编译命令、日志完整性、特性标签、期望 outcome/rules/min levels、SHA256、脱敏说明。
3. 采集方式：
   - TeX Live 2025：Linux/WSL + Windows 各一套，pdflatex/xelatex/lualatex；分别用默认、`-file-line-error`、`-interaction=nonstopmode`。
   - MiKTeX 26.5：补 nonstopmode、file-line-error、biber 失败链。
   - MacTeX 2025：GitHub macOS runner 或本地 macOS，至少 xelatex 字体/缺字形一套。
4. 新增 `tests/test_latex_corpus_matrix.py`：按 manifest 参数化，断言 `outcome`、`errors/warnings` 下限、关键 `rule_id`、`file`、`line`、`metrics`。
5. 新增 canonical golden JSON：对 entries 按原始顺序、字段裁剪后序列化；更新必须走显式 `--update-golden` 审阅。

### P2：语义边界矩阵（约 1 天）

新增 `tests/test_latex_semantic_matrix.py`，按第 6 节用例表补：

- 折行路径：79 列中间断、EOF 断、后缀完整即停、含空格路径。
- 错误帧：`file:line:`、`Runaway argument?`、`<argument>`、`See the ...`、`Emergency stop`、无 `l.N`、连续帧。
- 警告优先级：nag / biblatex `(re)run Biber` / Package / Class / Font / MakeIndex / hyphenation 的先后与续行。
- 坏盒子：overfull/underfull × hbox/vbox × paragraph/detected/output-active；`at line` 单行号与 `lines a--b`。
- 缺字形：>8 distinct glyphs 的省略号分支、折行、字体/文件分离、EOF 截断。
- 页面标记：`[1]`、`[]`、`[1{...}]`、`[iv]`、`(7)`、标记紧跟 warning、标记与正文同行。
- 编码/IO：CR-only（P0 修复后）、BOM、CRLF、UTF-16、Latin-1、GB18030、ANSI、NUL、空日志、超长单行。
- 生命周期：同一 parser 两次 `parse`、切换 `root_file`、`parse_lines`、空输入、只有 `Transcript written`。

### P3：分支收敛（约 0.5 天）

1. 对 3.3 表中“私有 helper”项直接写单元测试（`_join_wrapped_parts`、`_looks_like_entry_start`、`_flush_current`、`_parse_bad_box`、`_stack_prefix_ends_with_path`）。
2. 对“生命周期”项用最小日志：文件栈行/页面标记/专用 warning 作为首行，验证不建空条目、不残留 current。
3. 对“不可达”项（如 `float()` 的 `ValueError`）加 `# pragma: no cover`，注释说明正则已保证数字；不要用无意义日志硬刷。
4. 把覆盖率门槛写进脚本：`--min-line 97 --min-branch 95`，CI 可先 warn 后 block。

### P4：属性、模糊与变异（约 1 天）

1. 把 `tools/latex_fuzz_smoke.py` 的不变量抽成 pytest 可复用函数，新增 `tests/test_latex_properties.py`：
   - 重复解析 entries/stats 一致；
   - `errors_count`/`warnings_count` 与等级计数一致；
   - 坏盒子统计与 `rule_id` 一致；
   - 页面标记不成为独立条目；
   - BOM/CRLF/CR-only 归一化正确；
   - `build_outcome` 属于有限集合。
2. 固定种子矩阵：`20261214`、`1`、`42`、`999983`；每个 500 条，避免随机波动。
3. 变异测试只针对 `latex.py` 的关键条件（文件栈、页面标记、错误帧、坏盒子、缺字形），目标是 mutation score ≥ 80%；不把变异测试塞进每次 PR，放 nightly 或手动任务。
4. 差分测试：同一日志分别走 `parse` / `parse_file` / `parse_lines`，对 canonical 结果做等价断言。

### P5：集成与 CI（约 0.5 天）

1. `parse_log_text` → `run_pipeline` → report/JSON/SARIF → `diff` → CLI 的快照测试；覆盖 `fatal`、`truncated`、`no_output`、`--fail-on-no-output`。
2. CLI 退出码矩阵：`0/1/2`，stdout/stderr 分离，`--format json/sarif` 可解析。
3. CI：
   - Windows：全量 + LaTeX 覆盖率门槛 + 语料 manifest 校验。
   - Linux：全量 + 真实 POSIX 语料 + CRLF/CR-only 测试。
   - macOS：至少跑 LaTeX 语料与路径/编码测试；若 runner 成本高，放 nightly。
   - 所有平台跑 `tools/latex_test_audit.py --no-coverage` 与 `tools/latex_fuzz_smoke.py --cases 1000`。
4. 缓存策略：覆盖率 JSON、语料 SHA256 清单作为 artifact；失败时上传 diff。

## 6. 测试矩阵用例目录

| ID | 场景 | 输入来源 | 关键断言 |
| --- | --- | --- | --- |
| T1 | TeX Live pdflatex 嵌套文件 + 错误 + 坏盒子 | 真实全量日志 | `file` 归属、`line`、`rule_id`、`metrics`、`outcome=ok` |
| T2 | TeX Live xelatex 缺字形（含码位、折行、>8 glyph） | 真实 + 合成 | 聚合条数、distinct glyph 省略号、CJK hint、`file` |
| T3 | TeX Live lualatex fontspec 字体缺失 | 真实全量 | fatal 结局、错误文本、`error_pos_text`、不重复后缀 |
| T4 | MiKTeX pdflatex `-file-line-error` | 真实全量 | `file.tex:12:` 解析、`line=12`、错误帧不吞后续行 |
| T5 | MiKTeX nonstopmode 多错误 | 真实全量 | 多个 `!` 帧、`l.N`、`?` 提示行、统计准确 |
| T6 | MacTeX xelatex `/Users/...` 路径 | 真实全量 | POSIX 绝对路径不拼 auxdir、文件归属正确 |
| T7 | biblatex `(re)run Biber` + 缺 `.bbl` | 真实全量 | 专用 warning 优先于通用 Package、续行完整、`missing_bbl` |
| T8 | 坏盒子六类正则组合 | 合成参数化 | kind、magnitude/badness、page、line_end、rule_id |
| T9 | 页面标记变体与邻接 | 合成参数化 | 标记不入条目、不污染上一条 warning、不误弹栈 |
| T10 | 长路径 79 列折行 / EOF | 合成参数化 | 路径粘合、后缀完整即停、不把正文粘进路径 |
| T11 | 错误帧全变体 | 合成参数化 | `Runaway`/`<argument>`/`See the`/`Emergency`/无 `l.N`/连续帧 |
| T12 | 警告优先级与续行 | 合成参数化 | nag、Biber、Package、Class、Font、MakeIndex、hyphenation 顺序 |
| T13 | 编码/IO | 合成 + 字节夹具 | BOM/CRLF/CR-only/UTF-16/Latin-1/GB18030/ANSI/NUL/空/超长 |
| T14 | 生命周期 | 合成 | 两次 parse、root 切换、parse_lines、空输入、仅 `Transcript written` |
| T15 | pipeline/CLI | 真实 + 合成 | report/JSON/SARIF 快照、diff、退出码、stdout/stderr |

## 7. 配套脚本

### 7.1 `tools/latex_test_audit.py`

当前已交付并运行通过。功能：

- 统计 LaTeX 相关 test 函数与夹具；
- 按引擎/发行版/平台/特性输出矩阵；
- 可选运行 pytest + coverage，列出未覆盖行与 partial branch；
- 支持 `--min-line` / `--min-branch` 门禁。

```powershell
.\.venv\Scripts\python.exe tools\latex_test_audit.py `
  --json-out .latex-audit.json --markdown-out .latex-audit.md
```

P1 后运行结果：145 个触达 LaTeX 的 test 函数（其中 47 个在专用测试文件）、18 个 `.log` 夹具、行覆盖 97%、分支覆盖 89%、27 个 partial branch。

### 7.2 `tools/latex_fuzz_smoke.py`

当前已交付并通过 1,500 条固定种子。功能：

- 组合 pdfTeX/XeTeX/LuaTeX 头部、文件栈、页面标记、错误帧、坏盒子、缺字形、警告、结局行；
- 注入 CRLF/BOM/ANSI/删行/重复行；
- 检查解析不崩溃、重复解析一致、统计自洽、页面标记不成为条目、BOM/CRLF 归一化。

```powershell
.\.venv\Scripts\python.exe tools\latex_fuzz_smoke.py --cases 1500 --seed 20261214
```

P0 修复 CR-only 后，应把 CR-only 加入生成模式，并把它纳入 pytest 属性测试。

### 7.3 `tools/latex_corpus_gen.py`

当前已交付；生成 11 个合成语料与 `manifest.json`，并用当前解析器自检通过。

```powershell
.\.venv\Scripts\python.exe tools\latex_corpus_gen.py `
  --outdir .tmp-latex-corpus --check
```

覆盖：TeX Live 嵌套错误、xelatex 缺字形、lualatex fontspec、MiKTeX 截断/no-output、错误上下文、折行路径、页面标记、警告变体、file:line、BOM+CRLF。

注意：合成语料只用于稳定覆盖语义分支，**不能替代真实日志**；manifest 会标记 `synthetic`。

### 7.4 真实语料维护脚本（P1 已交付）

- `tools/latex_corpus_manifest.py`：维护 `tests/fixtures/latex_corpus/manifest.json` 的 SHA256、golden 快照与覆盖矩阵。
- 常用命令：
  ```powershell
  .\.venv\Scripts\python.exe tools\latex_corpus_manifest.py --update-sha
  .\.venv\Scripts\python.exe tools\latex_corpus_manifest.py --update-golden
  .\.venv\Scripts\python.exe tools\latex_corpus_manifest.py --check
  .\.venv\Scripts\python.exe tools\latex_corpus_manifest.py --matrix
  ```
- golden 只锁 error/warning 条目与稳定字段；`update-golden` 后必须人工审阅 diff。

### 7.5 后续可选脚本

- `tools/latex_mutation_probe.py`：仅对 `latex.py` 关键条件做 AST 变异，统计 killing test；放 nightly，不作为 PR 必需。

## 8. 实施顺序与工作量

| 阶段 | 内容 | 预计 |
| --- | --- | --- |
| P0 | CR-only 修复、基线、路径契约决策 | 0.5 天 |
| P1 | 真实语料 + manifest + golden | 1 天 |
| P2 | 语义边界矩阵 | 1 天 |
| P3 | 分支收敛 + 覆盖率门禁 | 0.5 天 |
| P4 | 属性/模糊/变异 | 1 天 |
| P5 | 集成快照 + 三平台 CI | 0.5 天 |

建议提交拆分：

1. `fix: normalize CR-only log line endings`
2. `test: add CR-only and encoding matrix`
3. `test: add synthetic LaTeX corpus manifest`
4. `test: add real TeX Live/MiKTeX/MacTeX corpus`
5. `test: cover parser branch guards`
6. `test: add pipeline/CLI snapshots`
7. `ci: add LaTeX corpus and cross-platform gates`
8. `docs: update testing guide and changelog`

## 9. 风险与非目标

- **不能证明“所有可能情况”**：日志格式随引擎、发行版、宏包、版本变化；本计划的目标是“已知矩阵 + 不变量兜底”，不是形式化完备证明。
- **合成语料过拟合**：合成日志按解析器期望编写，容易“自证正确”；必须保留真实语料作为独立证据。
- **golden 快照脆弱**：文案微调会导致大量 diff；只快照稳定字段，文案变更走显式更新。
- **`no cover` 滥用**：只允许可证明不可达的守卫；每个标注必须写理由，定期复核。
- **真实日志合规**：路径可能含用户名、项目名；入库前脱敏，记录来源与许可。
- **macOS runner 成本**：若 GitHub macOS 队列不可用，至少保留本地脚本与 fixture，CI 不阻塞主流程。

## 10. 本轮交付物

- 本计划：`docs/latex-test-hardening-plan.md`
- 审计脚本：`tools/latex_test_audit.py`
- 模糊脚本：`tools/latex_fuzz_smoke.py`
- 合成语料生成器：`tools/latex_corpus_gen.py`

计划阶段**未修改** `src/` 解析器与 `tests/` 现有测试；P0 与 P1 的执行记录见下两节，P2-P5 仍按计划执行。

## 11. P0 执行记录（2026-12-14）

- ✅ `LatexLogParser._normalize_log_text()`：单独 `\r` 由删除改为转 `\n`。
- ✅ `GlossariesParser` 同一归一化缺陷一并修复，避免两个 parser 行为分叉。
- ✅ 新增 `parse_log_text`、`parse_file` 与 Glossaries 文件读取三条 CR-only 回归。
- ✅ `tools/latex_fuzz_smoke.py` 增加 CR-only 生成模式；5,000 条固定种子通过。
- ⏳ P1（真实 TeX Live/MiKTeX/MacTeX 语料）在 P0 时尚未开始。

## 12. P1 执行记录（2026-12-14）

- ✅ 新增 `tests/fixtures/latex_corpus/texlive/`：6 个 TeX Live 2022/dev/Debian + Linux 真实日志，覆盖 pdflatex normal、`-file-line-error`、`-interaction=nonstopmode`、no-output、fatal，以及 xelatex 缺字形。
- ✅ 新增 `tests/fixtures/latex_corpus/manifest.json`：11 个 case（6 TeX Live + 5 个既有 MiKTeX），记录引擎、发行版、版本、平台、来源、编译命令、完整性、特性、脱敏、SHA256 与期望统计。
- ✅ 新增 `tests/fixtures/latex_corpus/golden/*.json`：只快照 error/warning 条目，文件路径统一为 `/` 便于跨平台比较；`info` 文案不进入 golden。
- ✅ 新增 `tests/test_latex_corpus_matrix.py`：12 个测试（11 个参数化 case + 1 个覆盖维度守卫），断言 stats、关键条目、hint rule、SHA256 与 golden。
- ✅ 新增 `tools/latex_corpus_manifest.py`：`--update-sha`、`--update-golden`、`--check`、`--matrix`。
- ✅ 全量 `1448 passed, 7 skipped`；`tools/latex_corpus_manifest.py --check` 11/11 OK。
- ⚠️ 未完成：干净 TeX Live LuaLaTeX 样本（当前 TeX Live 2022 缺 `luaotfload-main`，LuaLaTeX 只由 MiKTeX 覆盖）；MacTeX/macOS 样本；截断日志仍以合成样本为主。

