# PyTeXLogs

**A LaTeX toolchain log parser library** · zero hard dependencies · embeddable in any Python toolchain · ships with both a CLI and a public API

PyTeXLogs v0.6.7 parses logs from LaTeX (pdflatex / xelatex / lualatex), BibTeX, Biber,
Makeindex / xindy, Glossaries, Nomencl, PythonTeX, Minted, and Asymptote, and produces
structured entries, actionable hints, and JSON reports.

## Table of Contents

- [Installation](#installation)
- [Value Proposition](#value-proposition)
- [Quick Start](#quick-start--3-copy-paste-snippets)
  - [3.1 Parse a Single Log and Print Summary](#31-parse-a-single-log-and-print-summary)
  - [3.2 CLI One-Liners](#32-cli-one-liners)
  - [3.3 Exit Codes, Baseline, and Argument Errors](#33-exit-codes-baseline-and-argument-errors)
  - [3.4 Entry Point: Custom ChkTeX Parser](#34-entry-point-custom-chktex-parser)
- [Library Entrypoints: `run_pipeline` vs `LogParserManager.run`](#library-entrypoints-run_pipeline-vs-logparsermanagerrun)
- [Library vs CLI Summary Defaults](#library-vs-cli-summary-defaults)
- [Public API Index](#public-api-index)
- [Plugin System · Entry Point Extension](#plugin-system--entry-point-extension)
- [Package Layout](#package-layout)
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

## Value Proposition

| Scenario | Target Users | Pain Point Today | PyTeXLogs Solution |
|---|---|---|---|
| **Local CLI Diagnostics** | Ordinary LaTeX authors | `pdflatex` output is hundreds of lines, errors are at the very end | `pytexlogs check main.log` — one-line summary + hints, exit code = 1 |
| **Toolchain Secondary Dev** | latexmk / tectonic / arara wrapper authors | Existing tools don't diagnose; rewriting 10 parsers is costly | `parse_auxdir` one-liner gets all results; `run_pipeline` goes end to end to a report |
| **CI Quality Gate** | Research paper repos / team docs | CI logs are long, errors sink to the bottom | `--max-warnings` / `--max-non-error` / `--max-rule` budgets; `diff` watches regressions |
| **Recursive Batch Diagnostics** | Multi-sub-project repos | Compile logs are checked directory by directory by hand | `check --recursive` enters only dirs with `.log/.tex`; multi-job grouped summary |
| **Plugin Extension** | Custom tool developers | Missing ChkTeX / lacheck specific parsers | Entry Point mechanism: `[project.entry-points."pytexlogs.parsers"]` auto-register |
| **Build-tool Integration** | Build tools / editor hosts | Need structured entries, not terminal text | The library API returns `ParsedPipelineReport` / `LogEntry` for custom rendering |

## Quick Start · 3 Copy-Paste Snippets

### 3.1 Parse a Single Log and Print Summary

```python
from pytexlogs import format_summary_plain, parse_log_file, render_summary

parsed = parse_log_file("tests/fixtures/sample.log")
print(f"Errors: {len(parsed.errors)}, Warnings: {len(parsed.warnings)}")
print(format_summary_plain(render_summary([parsed], language="en")))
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

--------------------------------------------------------------------------
Next step: Fix the ERROR above first (locate via file:line) and rerun; if
           only typesetting/font warnings remain and the PDF is fine, you
           can continue.
```

The layout defaults to 74 columns. Pass `width=` (CLI: `--width N`) for narrow
terminals or embedding hosts; wrapped lines keep a hanging indent aligned with the
entry text. The embedding host can inject a `summary_renderer` and pass
`run_pipeline(..., summary_width=80)`, or call `print_summary(..., width=80)` directly.

### 3.2 CLI One-Liners

```bash
# Diagnose a single .log; exit code = 1 when ERRORs are present
pytexlogs check build/main.log

# Narrow terminal: fixed 60-column summary with hanging-indent wraps
pytexlogs check build/main.log --width 60

# English summary
pytexlogs summary ./main.log --lang en

# Force color (default auto: color only on a TTY; --output/JSON are always plain text)
pytexlogs check build/main.log --color always

# export's text summary also supports --color; JSON and --output stay plain text
pytexlogs export --format text --color always ./build

# Export JSON (machine format needs --format json)
pytexlogs export --format json ./build -o out.json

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

# Look up the actionable hint for a single log text
pytexlogs explain "Undefined control sequence." --tool latex
```

Command scopes: `check` / `summary` own diagnosis and terminal presentation
(`summary` never returns an error exit code), with `--width`, `--max-entries`,
`--top-boxes`, `--context`, and other terminal options; `export` keeps input,
format (`text` / `json`), filtering, and report options, and the text summary
supports `--color` while JSON and `--output` are always plain text; `explain` only
accepts `--lang`, `--root-file`, `--jobname`, `--tool`, and project config;
`diff` compares two full reports produced by `--write-report`.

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
baseline = "build/report.json"   # relative to the config file directory; must be a full --write-report report
max_warnings = 0                 # fail when WARNING exceeds 0 (counted after ignore)
max_non_error = 20               # budget for all non-ERROR entries (WARNING/Info, ...)
max_entries = 10                 # entries per group in the summary; 0 = unlimited (--max-entries overrides)
[max_rule]                       # per-rule budget, repeatable
overfull_hbox = 3

# All fields of a rule match with AND; file supports POSIX globs (** included);
# optional fields: rule (rule ID) / file (path glob) / text (regex) / tool (source tool)
[[ignore]]
file = "chapters/*.tex"
text = "Underfull .*hbox"

[[ignore]]
rule = "undefined_control"       # corresponds to the rule_id in core.hints

[[ignore]]
tool = "biber"
text = "Case mismatch"
```

`--show-ignored` writes the per-rule hit counts to stderr, keeping stdout's JSON
clean for downstream pipes. On the dev side, `make bench-ignore` (or
`uv run python tools/bench_ignore.py`) reproduces the file/text prefilter, rule
match, and repeated-text cache benchmarks.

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

> Older reports and the list-shaped `export --format json` output are **no longer
> read back**: a baseline / `load_report` only accepts a full report produced by
> `--write-report` (with `tool_results` and `schema_version`). An outdated version or
> a mismatched shape raises `ParseError`. Regenerate baselines with the current version.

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

### Caller Migration Notes

When adapting the upper-layer caller, prefer the public fields below; stop reading
private `custom_fields` keys:

| Legacy usage | New usage |
|---|---|
| `report.custom_fields["_report_path"]` | `report.report_write.path` |
| `report.custom_fields["_report_write_error"]` | `report.report_write.error` |
| `log_readable()` | `report.pipeline.log_available` |
| `_log_looks_truncated()` | `report.pipeline.outcome` / `outcome_detail` |
| Checking `parse_exception` one by one | `report.pipeline.diagnostics_complete` / `parse_failures` |

`hint_for_entry` prefers the entry's own `rule_id`; keep the entry's `rule_id`
instead of re-inferring it from text.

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

Argument errors (including `check --bad-flag`, unknown subcommands) print the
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
| Auto step planning | ✅ (`steps=None` uses artifacts + `captured_outputs`) | ✅ (`steps=None` also plans defaults and merges `captured_outputs`) |
| Reference tracking | ✅ (reads/writes `.aux`/`.bcf`) | ❌ |
| Ignore rules | ✅ (`ignore_specs` / `ignore_patterns`) | ❌ filter yourself |
| Terminal summary | ✅ (inject `summary_renderer`; `print_terminal=False` to disable) | ❌ |
| Report file | ✅ (`write_report_file=True` to enable) | ❌ |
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
| Stream | When a `summary_renderer` is injected and `print_terminal` is not `False`, the callback writes to stdout (no renderer = no summary) | stdout (`--output` writes to file) |
| `width` | `None` (74 columns) | `None` (74 columns, `--width` overrides) |

Pass `show_hints=True` for CLI-like hints in library calls; pass
`print_terminal=False` to suppress the summary.

## Public API Index

All symbols below are exported from the top-level package `__all__` and can be imported
with `from pytexlogs import ...`:

> **Layering boundary**: `PipelineOptions`, `_ParseStageResult`, `_run_pipeline_impl`,
> module-private functions (underscore-prefixed) and internal sink construction are internal
> implementation, not top-level public API. Cross-version stable entrypoints are those in
> this index. When a `console` is injected, its color policy is decided by that console; the
> library does not re-apply `NO_COLOR` / `FORCE_COLOR` / TTY detection for it.

### 1. High-level Entrypoints

| Symbol | Purpose |
|---|---|
| `__version__` | Package version string (e.g. `"0.6.7"`) |
| `parse_log_file(path)` | One-liner to parse a single .log / .blg / .ilg / .xlg etc. (selects the parser by extension; `.blg` additionally sniffs the header between bibtex/biber and `.ilg` between makeindex/xindy); an explicit `.bcf` is read by Biber for citekey statistics only and yields no log entries |
| `parse_log_text(text, *, engine="pdflatex")` | One-liner to parse a text string (captured_outputs / subprocess.stdout scenarios) |
| `parse_auxdir(jobname, auxdir, steps=None, captured_outputs=None, *, root_file=None)` | One-liner to scan an entire LaTeX auxiliary directory; `steps=None` plans defaults and merges missing `captured_outputs` keys |
| `plan_default_steps(jobname, auxdir)` | Plan parse steps from actual artifacts; detect pdflatex/xelatex/lualatex from the `.log` header |
| `sniff_tex_engine(path)` | Determine the engine type alone; returns `None` when unrecognized |
| `sniff_bib_tool(path)` | Decide whether a `.blg` was written by BibTeX or Biber (same-name `.bcf` as fallback) |
| `sniff_index_tool(path)` | Decide whether an `.ilg` was written by makeindex or xindy |
| `filter_severity(entries, *, min_level=WARNING)` | Filter log entries by severity |
| `run_pipeline(...)` | Full pipeline: discover → parse → references → ignore → aggregate → summarize → report (recommended); explicit arguments override `options` (project config must be loaded by the caller via `load_config()` + `pipeline_kwargs()`); `ignore_specs` matches CLI `[[ignore]]`; `show_hints`/`show_info` control the summary; `write_report_file=True` writes a report; `include_references=False` skips reference tracking and state write-back |
| `run_persisted_report(..., *, write_report_file=None, preserve_on_unavailable=True, report_path=None)` | Orchestration entry: parse without writing first, then persist a report only when the log is available; when unavailable and preserving, nothing is written and the old file stays intact; on success it writes atomically and keeps the old file on failure. Other arguments forward by the same names as `run_pipeline`; `report_write.ok` remains the sole success criterion |
| `hint_for_text(text, ...)` | Produce a `Hint` for a log text line; `None` when no match. Optional `jobname` / `root_file` / `language` / `tool_name` replace command templates and isolate tool scope |
| `hint_for_entry(entry, ...)` | Produce a `Hint` for a `LogEntry`; prefers the entry's own `rule_id` |
| `detect_missing_package(text)` | Identify the missing package/class name from log text; `None` when not recognized |
| `Hint` | One actionable suggestion: `text` / `text_en` / `commands` / `commands_en` / `kind` / `rule_id` / `brief` / `brief_en` |
| `render_summary(records, ..., width=None)` | Pure renderer: grouping, wrapping, truncation and color markup are computed into a `RenderSummary`; it never prints or touches a console; `width=None` resolves to the default 74 columns. Plain/markup lines can be asserted directly |
| `print_summary(records, *, console=None, policy=AUTO, sink="auto", stream=None, ...)` | Calls `render_summary` and dispatches to a sink (`console` / `plain` / `logger` / `auto`); returns the `RenderSummary`. `show_info=True` includes info/typesetting/font/graphics/page groups, and `show_hints=True` adds error/warning hints; `hint_style="brief"/"full"` controls the one-line or full version; `show_footer=False` removes the unified footer; `width` overrides the 74-column default |
| `format_summary_plain(summary)` / `format_summary_markup(summary)` / `format_summary_ansi(summary, *, color=True, console=None)` | Join all summary lines into plain text / a rich markup source string / an ANSI-colored string; falls back to plain text when `color=False` or rich is unavailable. When `console` is injected, lines are printed directly through that console and the color policy is decided by the caller's console (the library no longer applies `NO_COLOR`/`FORCE_COLOR`/TTY detection); an empty string is returned |
| `ColorPolicy` / `build_default_console(policy, *, width=None, file=None)` | Color policy enum (`AUTO` / `ALWAYS` / `NEVER`); builds a Console sink on demand from policy + env + TTY, falling back to plain text when rich is missing; no module-global cache |
| `format_footer(has_errors=False, *, language=None)` | Return the unified "next step" footer text; `has_errors=True` prompts to fix ERRORs first; `language="zh"/"en"` overrides the language for this call only (context not polluted), `None` keeps the current context |
| `format_diagnostic_notice(report, *, language=None)` / `render_diagnostic_notice(report, *, language=None)` | Shared construction of unavailable/incomplete-diagnostic, parse-failure-step and build-outcome notices: the former returns a list of strings, the latter a list of `RenderLine`; empty when diagnostics are available |
| `set_summary_language(lang, /, *, translate_fn=None)` | Set the summary language for the current context (zh/en) or a custom translation function; isolated across threads/tasks |
| `load_config(explicit=None, *, no_config=False, cwd=None, lang="zh")` | Discover and load `pytexlogs.toml` / `[tool.pytexlogs]`, returning a `Config` (`ignore` as an `IgnoreSpec` tuple, directly usable as `run_pipeline(ignore_specs=...)`); invalid config raises `ConfigError`; `lang` only affects error/warning message language. `Config` also exposes `ignore_specs`, `pipeline_kwargs()` (maps `ignore/lang/width/max_entries`; unset keys are omitted) and `unsupported_fields()` |
| `find_config_file(cwd=None)` | Discover the config file up the parent chain (stops at `.git`, excludes `pyproject.toml` without `[tool.pytexlogs]`); returns `None` when not found |
| `config_fingerprint(path)` | Pure-stat cache fingerprint `(path string, st_mtime_ns, st_size)`; `("", 0, 0)` for `None` / missing / stat failure; the cache table and its lifecycle are owned by the caller |
| `ParseError` | Expected parse/deserialization failure (invalid baseline/report shape); a `ValueError` subclass, so existing `except ValueError` callers keep working; programming errors remain `TypeError` |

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
| `ParsedPipelineReport` | `run_pipeline` return value: aggregated report + metadata; `report_write` exposes the write result; `grouped_by_tool()` / `iter_entries()` (yields `(ToolResultReport, LogEntry)`) / `sorted_entries()` / `entries_by_level(level)` provide standard entry views; `is_available` / `is_complete` delegate to metadata |
| `ParsedLog` | Single parser result for one parse |
| `ToolResult` | Single tool parse result (returned by Manager.run / parse_auxdir) |
| `ToolResultReport` | Report-layer tool result; entries use the same `LogEntry` model (`LogLevel` enums, projected to strings only for JSON); constructed internally by the pipeline via private `_from_parsed_log` / `_from_tool_result` folding (no public `from_*` conversion helpers); `to_parsed_log(entries=...)` restores losslessly; `entries_by_level(level)` / `sorted_entries()` provide standard entry views; multi-job results carry `jobname` / `auxdir` / `outcome` / `fls_file` |
| `PipelineMeta` | Pipeline metadata: `outcome` / `outcome_detail` / `step_status` / `failed_steps` / `fls_file` / `fls_missing_*` / `log_available` / `diagnostics_complete` / `parse_failures` / `references_tracked`; derived accessors `is_available` / `is_complete` / `parse_failure_steps()` / `parse_failures_text()` |
| `ToolResultStats` | Counter structure for a single ToolResult |
| `LogEntry` | Single log entry: level / file / line / text / error_pos_text; optional rule_id / line_end / page / metrics / context (bad-box metrics and error-frame context) |
| `ReportWriteResult` | Report write result: `attempted` / `path` / `error` / `ok` |
| `ParseFailure` | One step's parse/read failure: `step` / `error_type` / `message` / `log_file`; `short_text()` gives a compact `step: message` |
| `report_to_issues(obj, *, max_entries=None, min_level=None)` | Serialize a `ParsedPipelineReport` / `ToolResultReport` / `ToolResult` / `ParsedLog` / `LogEntry` or list into issue locator views; truncates after sorting, `min_level` reuses the severity filter |
| `LogLevel` | Enum: ERROR / WARNING / INFO / TYPESET / FONT / GRAPHIC / PAGE |
| `level_from_value(value)` | Normalize an enum or string level into `LogLevel` (shared by report loading and display) |
| `BaseLogParser` | Abstract base class for all custom parsers |
| `RefChangeTracker` | Reference citation change tracker |
| `load_report(path)` | Restore `ParsedPipelineReport` from JSON (older versions / old shapes are rejected) |
| `write_report(report, path)` | Write `ParsedPipelineReport` to JSON |
| `to_json(obj, *, min_level=None, include_hints=True, language=None)` | Structured export: JSON string; top-level `hints` carries file/line/tool/kind/text/text_en/commands/rule_id; `include_hints=False` keeps the old payload; `min_level` drops entries below the threshold. Optional `language`: Chinese by default; `language="en"` renders the hint `text` in English (falls back to Chinese when missing), while both `text`/`text_en` fields are kept |

### 4. Constants / Hint Dictionaries (Human-facing)

| Symbol | Purpose |
|---|---|
| `Config` / `ConfigError` / `IgnoreSpec` | Project config data classes and config exception; `IgnoreSpec` is a single ignore rule (rule/file/text/tool) |
| `CATEGORY_LABEL` | 8 categories → Chinese labels |
| `CATEGORY_ORDER` | 8 categories sorted order |
| `IMPORTANCE_LABEL` | importance high/medium/low → Chinese |
| `LEVEL_ORDER` | Severity order (ERROR → WARNING → INFO → TYPESET → FONT → GRAPHIC → PAGE), matching the `LogLevel` enum |
| `LEVEL_NAME` / `LEVEL_LABEL` | Level → canonical name / short label (e.g. `error → 错误`); `LEVEL_DISPLAY` holds the full per-level `LevelMeta` (title, symbol, title color, logger level, optional theme key) |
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
| `PROJECT_STATE_FILENAME` | State file name constant (`.pytexlogs-state.json`) |
| `SCHEMA_VERSION` | Current state file schema version |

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

## Package Layout

The source is layered as `base / config / core / parsers / display / exporters / cli`:

| Package | Responsibility |
|---|---|
| `base/` | Cross-cutting infrastructure: `errors.py` (business exception base carrying an exit code), `version.py`, `i18n.py` (language context), `console.py` (optional rich console construction); pure type layer, no rich/terminal dependency |
| `config/` | Three parts: `model.py` (`Config` / `IgnoreSpec` / `ConfigError` data classes), `schema.py` (pure validation, collects errors without printing), `loader.py` (discovery/loading) |
| `core/` | Domain layer: entry/container/metadata models, hints, stats, ignore, registry, manager, engine, cache, report, reference tracking, state store, log-type sniffing |
| `parsers/` | 10 built-in parsers and the abstract base class |
| `display/` | Render model / pure renderer / sinks / wording translation / diagnostic notices; the console is injected by the caller or created on demand by the sink; no module-level global is kept |
| `exporters/` | The single JSON exit `json.py` (`full` / `issue` views) |
| `cli/` | Thin bootstrap + command dispatch + view layer |

## Colors and Known Limitations

- The weak prompt levels (typesetting / font / graphics / page) share the `dim` gray and are told apart only by the `[T]/[F]/[G]/[P]` symbols; contrast is limited on legacy consoles or when switching light/dark backgrounds. Integrators needing stronger separation should inject their own themed Console.
- `LevelMeta.theme_key` (set only for `error`/`warning`/`info`) is a style key name for an external rich Theme; the library's own markup always keeps builtin color names as a fallback and does not require the external theme to define the key.
- Once a Console is injected, its color policy is decided entirely by that Console; the library no longer applies `NO_COLOR` / `FORCE_COLOR` / TTY detection to an injected Console.
- Without `rich` installed, output falls back to plain text; JSON and `--output` are always ANSI-free.

## Links

- [CHANGELOG.md](./CHANGELOG.md) · Release notes
- [API guide](./docs/api-guide.md) · Using pytexlogs as a library: parsing, pipeline, config, baseline, display, and export
- [Hints reference](./docs/hints-reference.md) · Trigger conditions, tool scope, and false-positive boundaries of the 43 rules
- [Code modification playbook](./docs/code-modification-playbook.md) · Public API, parser, state-store, and regression conventions
- Refactor plan: [`docs/refactor-plan.md`](./docs/refactor-plan.md)
- License: **GPL-3.0-or-later** (consistent with the [LICENSE](./LICENSE) file)
- PyPI: <https://pypi.org/project/pytexlogs/>
