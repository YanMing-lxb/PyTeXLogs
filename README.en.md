# PyTeXLogs

**A LaTeX toolchain log parser library** · zero hard dependencies · embeddable in any Python toolchain · ships with both a CLI and a public API

PyTeXLogs v0.6.5 parses logs from LaTeX (pdflatex / xelatex / lualatex), BibTeX, Biber,
Makeindex / xindy, Glossaries, Nomencl, PythonTeX, Minted, and Asymptote, and produces
structured entries, actionable hints, and JSON / CSV / SARIF reports.

## Table of Contents

- [Installation](#installation)
- [Value Proposition · 6 Use Cases](#value-proposition--6-use-cases)
- [Quick Start](#quick-start--3-copy-paste-snippets)
  - [3.1 Parse a Single Log and Print Summary](#31-parse-a-single-log-and-print-summary)
  - [3.2 CLI One-Liners](#32-cli-one-liners)
  - [3.3 Exit Codes, Baseline, and Argument Errors](#33-exit-codes-baseline-and-argument-errors)
  - [3.4 Entry Point: Custom ChkTeX Parser](#34-entry-point-custom-chktex-parser)
- [Library Entrypoints: `run_pipeline` vs `LogParserManager.run`](#library-entrypoints-run_pipeline-vs-logparsermanagerrun)
- [Library vs CLI Summary Defaults](#library-vs-cli-summary-defaults)
- [Public API Index](#public-api-index)
- [Plugin System · Entry Point Extension](#plugin-system--entry-point-extension)
- [CI · SARIF Upload Example](#ci--sarif-upload-example)
- [Links](#links)

## Installation

```bash
# Recommended: add to project via uv
uv add pytexlogs

# Or via pip
pip install pytexlogs

# Optional enhancement: rich for pretty terminal tables
uv add pytexlogs[rich]

# CLI only: install as a global tool
uv tool install --python 3.15 pytexlogs
```

## Value Proposition · 6 Use Cases

| Scenario | Target Users | Pain Point Today | PyTeXLogs Solution |
|---|---|---|---|
| **IDE / Editor Integration** | VS Code LaTeX Workshop / Neovim users | Error parsing is scattered across each plugin's regex — error-prone and inconsistent | `parse_log_file` + `format_editor_jumps` produces `file:line:message` directly |
| **CI Quality Gate** | Research paper repos / team docs | CI logs are long, errors sink to the bottom; no Code Scanning alerts | CLI export SARIF → `github/codeql-action/upload-sarif` for visualization |
| **Local CLI Diagnostics** | Ordinary LaTeX authors | `pdflatex` output is hundreds of lines, errors are at the very end | `pytexlogs check main.log` — one-line summary + hints, exit code = 1 |
| **Toolchain Secondary Dev** | latexmk / tectonic / arara wrapper authors | Existing tools don't diagnose; rewriting 10 parsers is costly | `parse_auxdir` one-liner gets all results + `aggregate_stats` for histograms |
| **Batch Teaching Reports** | LaTeX course TAs | Grading dozens of homework logs, manual stats are time-consuming | `pytexlogs export --format csv ./logs -o report.csv` batch summary |
| **Plugin Extension** | Custom tool developers | Missing ChkTeX / lacheck specific parsers | Entry Point mechanism: `[project.entry-points."pytexlogs.parsers"]` auto-register |

## Quick Start · 3 Copy-Paste Snippets

### 3.1 Parse a Single Log and Print Summary

```python
from pytexlogs import format_summary_plain, parse_log_file, print_summary, set_summary_language

set_summary_language("en")
parsed = parse_log_file("tests/fixtures/sample.log")
print(f"Errors: {len(parsed.errors)}, Warnings: {len(parsed.warnings)}")
summary = print_summary([parsed], use_logger=False, non_quiet=True)
print(format_summary_plain(summary))
```

Output:

```
Errors: 3, Warnings: 0
=========================== Error Summary · 3 ============================
+-- [Compilation] · 3 ----------------------------------------------------
    [E] article.cls:5 --> Undefined control sequence.
    [E] article.cls:5 --> Emergency stop.
    [E] article.cls:1 --> ==> Fatal error occurred, no output PDF file
                          produced!
```

The layout defaults to 74 columns. Pass `width=` (CLI: `--width N`) for narrow
terminals or embedding hosts; wrapped lines keep a hanging indent aligned with the
entry text. PyTeXMK can call `run_pipeline(..., summary_width=80)` or
`print_summary(..., width=80)`.

### 3.2 CLI One-Liners

```bash
# Diagnose a single .log; exit code = 1 when ERRORs are present
pytexlogs check build/main.log

# Narrow terminal: fixed 60-column summary with hanging-indent wraps
pytexlogs check build/main.log --width 60

# English summary
pytexlogs summary ./main.log --lang en

# Force color (default auto: color only on a TTY; --output/JSON/CSV/SARIF are always plain text)
pytexlogs check build/main.log --color always

# export's text summary also supports --color; JSON/CSV/SARIF and --output stay plain text
pytexlogs export --format text --color always ./build

# Batch export SARIF, upload alerts via GitHub Actions
pytexlogs export --format sarif ./build -o out.sarif

# Generate shell completion (bash/zsh/fish/powershell)
pytexlogs --completion bash

# Recursively scan a repo for multiple sub-projects (only dirs with .log/.tex)
pytexlogs check ./projects --recursive

# Expand bad-box numeric ranking in the summary; collapse error-frame context
pytexlogs check build/main.log --severity all --top-boxes 5 --min-box-pt 5 --context

# Build without PDF / truncated log also counts as failure
pytexlogs check build/main.log --fail-on-no-output

# Missing input path, or missing INPUT/OUTPUT recorded in .fls, also returns 1 (warn-only by default)
pytexlogs check ./projects --recursive --fail-on-missing-input --fail-on-fls-missing

# CI budgets: 0 warnings, at most 20 non-ERROR entries, at most 3 overfull boxes
pytexlogs check build/main.log --max-warnings 0 --max-non-error 20 --max-rule overfull_hbox=3

# Compare two full JSON reports (--lang picks zh/en summary)
pytexlogs diff build/last-report.json build/current-report.json --fail-on-regression --lang en

# Read log from stdin (UTF-16 BOM / ANSI color codes are handled)
cat build/main.log | pytexlogs check -

# Manage the parse cache and inspect the environment
pytexlogs cache info
pytexlogs cache clear --yes
pytexlogs doctor --json
```

Command scopes are explicit: `check` / `summary` own diagnosis and terminal presentation
(`--open`, `--width`, `--max-entries`, `--top-boxes`, `--context`, ...); `export` keeps
input, format, filtering, and report options; `--sarif-rule-style rule|level` controls the
SARIF `ruleId` (default `rule`) and the text summary supports `--color` (JSON/CSV/SARIF and
`--output` are always plain text). `explain` only accepts `--lang`, `--root-file`,
`--jobname`, `--tool`, and project config; `cache` exposes only `info` / `clear`, while
automatic pruning stays internal. `demo` is no longer a user-facing CLI command;
`run_demo()` remains available in the library.

**Project config (optional)**: place `pytexlogs.toml` at the project root (or write a
`[tool.pytexlogs]` section in `pyproject.toml`); the CLI discovers it upward from the
current directory. `--config PATH` points at a file explicitly, `--no-config` disables
discovery. Precedence: explicit CLI flags > config > defaults.

```toml
# pytexlogs.toml
lang = "zh"
width = 90
severity = "warning"
fail_on = "error"
baseline = "build/report.json"   # relative to the config file directory
max_warnings = 0                 # fail when WARNING exceeds 0 (counted after ignore)
max_non_error = 20               # budget for all non-ERROR entries (WARNING/Info, ...)
[max_rule]                       # per-rule budget, repeatable
overfull_hbox = 3

# All fields of a rule match with AND; file supports POSIX globs (** included);
# optional fields: rule (rule ID) / file (path glob) / text (regex) / tool (source tool)
[[ignore]]
file = "chapters/*.tex"
text = "Underfull .*hbox"

[[ignore]]
rule = "undefined_control"       # corresponds to the rule_id in hints.py

[[ignore]]
tool = "biber"
text = "Case mismatch"
```

`--show-ignored` writes the per-rule hit counts to stderr, keeping stdout's JSON/CSV
clean for downstream pipes. On the dev side, `make bench-ignore` (or
`uv run python tools/bench_ignore.py`) reproduces the file/text prefilter, rule match,
and repeated-text cache benchmarks.

### 3.3 Exit Codes, Baseline, and Argument Errors

`check` returns 1 only when **ERROR entries** exist by default; `--severity` changes the
display/export filter but not the exit code. Add `--fail-on-parse-error` to also fail on
parser exceptions.

```bash
# Write a reusable baseline (full ParsedPipelineReport, not --output's current format)
pytexlogs check build/main.log --write-report build/last-report.json

# Show only entries new/changed relative to the baseline
pytexlogs check build/main.log --baseline build/last-report.json

# Parser exception also returns 1 (still 0 by default)
pytexlogs check build/main.log --fail-on-parse-error

# Warnings also fail
pytexlogs check build/main.log --fail-on warning

# Abnormal build outcome (fatal / no_output / truncated) also fails
pytexlogs check build/main.log --fail-on-no-output

# Missing input path / missing files recorded in .fls: warn-only by default, return 1 only when enabled
pytexlogs check missing.log --fail-on-missing-input
pytexlogs check build --fail-on-fls-missing
```

When a recursive scan covers ≥2 jobs, the summary is grouped by `jobname` / `auxdir`,
each group showing one line "Job … · outcome … · fls=…"; single-job output keeps the
legacy layout.

`diff` reuses the full `--write-report` report and aggregates by "rule + file", so wording
or line-number changes do not split one issue into "fixed + new"; when rule IDs drift,
normalized text is used as a fallback match:

```bash
pytexlogs diff build/old-report.json build/new-report.json
pytexlogs diff build/old-report.json build/new-report.json --format json
pytexlogs diff build/old-report.json build/new-report.json --fail-on-regression  # new ERROR / outcome regression / new failed step → 1
```

Library equivalent:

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

For build-time diagnostics only, without reference tracking:

```python
report = run_pipeline(jobname="main", auxdir="build", include_references=False)
```

### PyTeXMK Migration Notes (0.6.5)

When adapting PyTeXMK, prefer the public fields below; stop reading private
`custom_fields` keys and stop hand-rebuilding `LogEntry`:

| Legacy usage | New usage |
|---|---|
| `report.custom_fields["_report_path"]` | `report.report_write.path` |
| `report.custom_fields["_report_write_error"]` | `report.report_write.error` |
| Hand-written `parsed_logs()` / `LogEntry(...)` | `report.to_parsed_logs()` or `tool.to_parsed_log(entries=...)` |
| `log_readable()` | `report.pipeline.log_available` |
| `_log_looks_truncated()` | `report.pipeline.outcome` / `outcome_detail` |
| Checking `parse_exception` one by one | `report.pipeline.diagnostics_complete` / `parse_failures` |

`hint_for_entry` now prefers the entry's own `rule_id`; when converting, PyTeXMK should
keep `ReportEntry.rule_id` instead of re-inferring it from text.

When reading older reports, `log_available` / `diagnostics_complete` are `None` (unknown);
the new pipeline sets them explicitly to `True` / `False`. To test "definitely unavailable",
use `is False` — do not treat unknown as failure via truthiness.

Exit code contract:

| Scenario | Exit code |
|---|---|
| No error, or the `summary` command | 0 |
| `check` hits the level selected by `--fail-on` | 1 |
| `check --fail-on-parse-error` with a `parse_exception` | 1 |
| `check --fail-on-no-output` with outcome fatal/no_output/truncated | 1 |
| `check --fail-on-missing-input` with a nonexistent input path | 1 |
| `check --fail-on-fls-missing` with missing .fls INPUT/OUTPUT | 1 |
| `check --max-warnings` / `--max-non-error` / `--max-rule` over budget | 1 |
| `diff --fail-on-regression` with new ERROR, outcome regression, or new failed step | 1 |
| Argument error, unknown subcommand, config error, corrupted baseline file | 2 |

Argument errors (including `check --bad-flag`, `cache bad`, unknown subcommands) print the
error and the full help for that level to **stderr**, leaving stdout empty; `--help` still
goes to stdout with exit code 0.

### 3.4 Entry Point: Custom ChkTeX Parser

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

# Simulate entry-point loading (real usage is declared in pyproject.toml)
registry = LogParserRegistry()
registry.register("mychktex", MyChktexParser)
mgr = LogParserManager(registry)
results = mgr.run("demo", ".", steps=["mychktex"],
                  captured_outputs={"mychktex": "Warning: Cmd terminated with space.\n"})
print(f"Custom parser produced {len(results[0].warnings)} lint warnings")
```

## Library Entrypoints: `run_pipeline` vs `LogParserManager.run`

| Capability | `run_pipeline(...)` | `manager.run(...)` / `run_reports(...)` |
|---|---|---|
| Use case | Full application/CLI diagnostic flow | Custom orchestration, parse results only |
| Auto step planning | ✅ (`steps=None` uses artifacts + `captured_outputs`) | ❌ pass `steps` explicitly |
| Reference tracking | ✅ (reads/writes `.aux`/`.bcf`) | ❌ |
| Ignore rules | ✅ (`ignore_specs` / `ignore_patterns`) | ❌ filter yourself |
| Terminal summary | ✅ (`print_terminal=False` to disable) | ❌ |
| Report file | ✅ (`write_report_file=True`) | ❌ |
| Return value | `ParsedPipelineReport` | `list[ToolResult]` / `list[ToolResultReport]` |

Use `run_pipeline` for "directory to summary/report in one call"; use
`LogParserManager` when you already manage steps and only need parse results, then
`run_reports()` to convert them into report models.

## Library vs CLI Summary Defaults

| Option | `run_pipeline` default | CLI `check`/`summary` default |
|---|---|---|
| `show_hints` | `False` | `True` (`--no-hints` disables) |
| `show_info` | `False` | `True` at `--severity info` and above |
| `summary_max_entries` | `20` | `10` (`--max-entries` overrides) |
| Stream | stdout when `print_terminal=True` | stdout (`--output` writes to file) |
| `width` | `None` (74 columns) | `None` (74 columns, `--width` overrides) |

Pass `show_hints=True` for CLI-like hints in library calls; pass
`print_terminal=False` to suppress the summary.

## Public API Index

All symbols below are exported from the top-level package `__all__` and can be imported
with `from pytexlogs import ...`:

### 1. High-level Entrypoints

| Symbol | Purpose |
|---|---|
| `__version__` | Package version string (e.g. `"0.6.5"`) |
| `parse_log_file(path)` | One-liner to parse a single .log / .blg / .ilg / .xlg etc. (auto-detects parser by extension); an explicit `.bcf` is read by Biber for citekey statistics only and yields no log entries |
| `parse_log_text(text, engine="pdflatex")` | One-liner to parse a text string (captured_outputs / subprocess.stdout scenarios) |
| `parse_auxdir(jobname, auxdir, steps, captured_outputs)` | One-liner to scan an entire LaTeX auxiliary directory; `steps=None` appends missing `captured_outputs` keys |
| `plan_default_steps(jobname, auxdir)` | Plan parse steps from actual artifacts; detect pdflatex/xelatex/lualatex from the `.log` header |
| `sniff_tex_engine(path)` | Determine the engine type alone; returns `None` when unrecognized |
| `sniff_bib_tool(path)` | Decide whether a `.blg` was written by BibTeX or Biber (same-name `.bcf` as fallback) |
| `sniff_index_tool(path)` | Decide whether an `.ilg` was written by makeindex or xindy |
| `filter_severity(entries, min_level=WARNING)` | Filter log entries by severity |
| `aggregate_stats(obj, group_by="category\|level\|parser")` | Aggregated statistics → histogram / report data source; unknown `group_by` raises `ValueError` |
| `run_pipeline(...)` | Full pipeline: discover → parse → references → ignore → aggregate → summarize → report (recommended); explicit arguments override project config; `ignore_specs` matches CLI `[[ignore]]`; `show_hints`/`show_info` control the summary; `write_report_file=True` writes a report; `include_references=False` skips reference tracking and state write-back |
| `hint_for_text(text, ...)` | Produce a `Hint` for a log text line; `None` when no match. Optional `jobname` / `root_file` / `language` / `tool_name` replace command templates and isolate tool scope |
| `hint_for_entry(entry, ...)` | Produce a `Hint` for a `LogEntry` / `ReportEntry`-like entry; prefers the entry's own `rule_id` |
| `detect_missing_package(text)` | Identify the missing package/class name from log text; `None` when not recognized |
| `Hint` | One actionable suggestion: `text` / `text_en` / `commands` / `commands_en` / `kind` / `rule_id` / `brief` / `brief_en` |
| `render_summary(records, ..., width=74)` | Pure renderer: grouping, wrapping, truncation and color markup are computed into a `RenderSummary`; it never prints or touches a console. Plain/markup lines can be asserted directly |
| `print_summary(records, *, console=None, policy=AUTO, sink="auto", stream=None, ...)` | Calls `render_summary` and dispatches to a sink (`console` / `plain` / `logger` / `auto`); returns the `RenderSummary`. `show_info=True` includes info/typesetting/font/graphics/page groups, and `show_hints=True` adds error/warning hints; `hint_style="brief"/"full"` controls the one-line or full version; `show_footer=False` removes the unified footer; `width` overrides the 74-column default |
| `format_summary_plain(summary)` / `format_summary_markup(summary)` / `format_summary_ansi(summary, *, color=True)` | Join all summary lines into plain text / a rich markup source string / an ANSI-colored string; falls back to plain text when `color=False` or rich is unavailable |
| `ColorPolicy` / `build_default_console(policy, *, width=None, file=None)` | Color policy enum (`AUTO` / `ALWAYS` / `NEVER`); builds a Console sink on demand from policy + env + TTY, falling back to plain text when rich is missing; no module-global cache |
| `ParseError` | Expected parse/deserialization failure (invalid baseline/report shape); a `ValueError` subclass, so existing `except ValueError` callers keep working; programming errors remain `TypeError` |
| `format_footer(has_errors=False)` | Return the unified "next step" footer text; `has_errors=True` prompts to fix ERRORs first |
| `format_editor_jumps(entries)` | Generate an editor jump list as `file:line: message` |
| `log_editor_jumps(entries)` | Output the editor jump list via logging |
| `set_summary_language(lang, translate_fn=None)` | Set the summary language for the current context (zh/en) or a custom translation function; isolated across threads/tasks |

### 2. Parser Manager / Custom Registration (Extension API)

| Symbol | Purpose |
|---|---|
| `LogParserManager` | Manager that dispatches multiple parsers by step/suffix |
| `LogParserRegistry` | Parser registry: 10 built-in specs + Entry Point auto-loading |
| `LogParserSpec` | Single parser spec structure |
| `load_entry_points()` | Manually trigger `pytexlogs.parsers` Entry Point loading |

### 3. Structured Data Types & Report API

| Symbol | Purpose |
|---|---|
| `ParsedPipelineReport` | `run_pipeline` return value: aggregated report + metadata; `report_write` exposes the write result; `to_parsed_logs()` restores tool results losslessly |
| `ParsedLog` | Single parser result for one parse |
| `ToolResult` | Single tool parse result (returned by Manager.run / parse_auxdir) |
| `ToolResultReport` | Report-layer tool result (JSON-friendly levels); `ToolResultReport.from_parsed_log(parsed)` / `from_tool_result(result)` are the conversion entries, `ToolResult.to_report()` is equivalent; `to_parsed_log(entries=...)` restores losslessly; multi-job results carry `jobname` / `auxdir` / `outcome` / `fls_file` |
| `PipelineMeta` | Pipeline metadata: `outcome` / `outcome_detail` / `step_status` / `failed_steps` / `fls_file` / `fls_missing_*` / `log_available` / `diagnostics_complete` / `parse_failures` / `references_tracked` |
| `ToolResultStats` | Counter structure for a single ToolResult |
| `LogEntry` | Single log entry: level / file / line / text / error_pos_text; optional rule_id / line_end / page / metrics / context (bad-box metrics and error-frame context) |
| `ReportEntry` | Report-layer entry; `to_log_entry()` restores a `LogEntry` losslessly |
| `ReportWriteResult` | Report write result: `attempted` / `path` / `error` / `ok` |
| `ParseFailure` | One step's parse/read failure: `step` / `error_type` / `message` / `log_file` |
| `LogLevel` | Enum: ERROR / WARNING / INFO / TYPESET / FONT / GRAPHIC / PAGE |
| `level_from_value(value)` | Normalize an enum or string level into `LogLevel` (shared by report loading and display) |
| `BaseLogParser` | Abstract base class for all custom parsers |
| `RefChangeTracker` | Reference citation change tracker |
| `load_report(path)` | Restore `ParsedPipelineReport` from JSON |
| `write_report(report, path)` | Write `ParsedPipelineReport` to JSON |
| `to_json(obj, include_hints=True, language=None)` | Structured export: JSON string; top-level `hints` carries file/line/tool/kind/text/text_en/commands/rule_id; `include_hints=False` keeps the old payload. Optional `language`: Chinese by default; `language="en"` renders the hint `text` in English (falls back to Chinese when missing), while both `text`/`text_en` fields are kept |
| `to_csv(obj, language=None, include_hints=True)` | Structured export: CSV string (header `file,line,level,category,tool,text,hint,source_path,rule_id`). Optional `language`: Chinese by default; `language="en"` renders the `hint` column in English, header unchanged; `include_hints=False` skips per-row hint computation; cells starting with `= + - @` get a `'` prefix to prevent spreadsheet formula injection |
| `to_sarif(obj, include_hints=True, language=None, rule_id_style="rule")` | Structured export: SARIF v2.1.0 minimal subset dict; hints live in `result.properties["pytexlogs/hint"]`. `rule_id_style="rule"` (default) uses the stable rule ID as `ruleId`; `"level"` restores the legacy severity-aggregated behavior. Optional `language`: Chinese by default; `language="en"` renders the hint `text` in English, `text_en` is still kept |
| `filter_by_level(obj, min_level=None)` | Filter a report/result/entry collection by minimum severity, before export |

### 4. Constants / Hint Dictionaries (Human-facing)

| Symbol | Purpose |
|---|---|
| `CATEGORY_LABEL` | 8 categories → Chinese labels |
| `CATEGORY_ORDER` | 8 categories sorted order |
| `IMPORTANCE_LABEL` | importance high/medium/low → Chinese |
| `LATEX_LOG_HINTS` | Common pdflatex errors → fix suggestions |
| `BIBTEX_ERROR_HINTS` | Common bibtex errors → fix suggestions |
| `BIBER_WARNING_HINTS` | Common biber warnings → fix suggestions |

### 5. 10 Built-in Parser Classes

| Class Name | Corresponding Tool | category |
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
| `AsymptoteParser` | asymptote (Asymptote graphics) | graphics |

### 6. Project State Store

| Symbol | Purpose |
|---|---|
| `ProjectStateStore` | Facade for reading/writing the project state file: namespace isolation + atomic write + optional file lock; multiple tools share one file and each writes only its own top-level key |
| `PROJECT_STATE_FILENAME` | State file name constant (`.pytexmk_refcache.json`) |
| `SCHEMA_VERSION` | Current state file schema version |

### 7. Demo Entrypoint

| Symbol | Purpose |
|---|---|
| `run_demo()` | Built-in demo: generate a sample log + parse + print summary |

## Plugin System · Entry Point Extension

Third-party packages can declare Entry Points via `pyproject.toml`, loaded automatically by
PyTeXLogs on startup:

```toml
[project.entry-points."pytexlogs.parsers"]
mychktex = "my_latex_tools.chktex:MyChktexParser"
mylacheck = "my_latex_tools.lacheck:MyLacheckParser"
```

Once loaded, `LogParserRegistry().lookup("mychktex")` finds the custom parser, and
`LogParserManager().run(steps=["mychktex"], captured_outputs=...)` executes the parsing.

## CI · SARIF Upload Example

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
      - name: Compile paper
        run: latexmk -pdf -outdir=build main.tex || true
      - name: Export SARIF
        run: pytexlogs export --format sarif ./build -o pytexlogs.sarif
      - name: Upload to GitHub Code Scanning
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: pytexlogs.sarif
```

## Links

- [CHANGELOG.md](./CHANGELOG.md) · Release notes
- [Hints reference](./docs/hints-reference.md) · Trigger conditions, tool scope, and false-positive boundaries of the 43 rules
- [Code modification playbook](./docs/code-modification-playbook.md) · Public API, parser, state-store, and regression conventions
- License: **GPL-3.0-or-later** (consistent with the [LICENSE](./LICENSE) file)
- PyPI: <https://pypi.org/project/pytexlogs/>
