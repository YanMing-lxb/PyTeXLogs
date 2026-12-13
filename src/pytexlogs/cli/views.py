"""CLI 视图层：本地化文案表与结局标签等纯版式/文案输出。

不含命令调度、参数解析或领域收集；文案按 zh/en 双语，``--lang en`` 下不应再
冒出中文。
"""

from __future__ import annotations

#: CLI 面向用户的提示文案（中英双语；`--lang en` 下不应再冒出中文）。
_MSG: dict[str, dict[str, str]] = {
    "zh": {
        "explain_empty": "请给出一段日志文本，例如：pytexlogs explain 'Missing character'",
        "explain_none": "没有匹配到内置建议；可先用 `pytexlogs <log>` 查看条目上下文。",
        "no_results": "（无解析结果。请传入 .log / .blg 或 aux 目录）",
        "no_new_entries": "（没有新增条目：--baseline/--severity 过滤后为空）",
        "clean": "（解析完成：没有 error/warning）",
        "build_outcome": "（构建结局：{detail}）",
        "stdin_empty": "warning: stdin 为空，已跳过",
        "stdin_repeated": "错误：`-` 只能出现一次（stdin 只能读一遍）",
        "invalid_path": "warning: {path} 不是文件也不是目录，跳过",
        "cwd_fallback": "未提供有效输入，已回退扫描当前目录：{cwd}",
        "other_jobs": "warning: {dir} 中还有未解析的日志：{jobs}（可用 --jobname 指定其它 job）",
        "top_boxes_hint": "提示：--top-boxes 需要 --severity info 或 all；当前 severity 已滤掉排版提示，排行将为空",
        "missing_input_summary": "（缺失输入 {n} 个：{paths}）",
        "job_header": "任务 {job} · {auxdir} · 构建结局 {outcome}{fls}",
        "fls_missing": "（.fls 缺失：输入 {inputs} 个 / 输出 {outputs} 个；{fls}）",
        "parse_failures_header": "=== 解析失败 ===",
        "parse_failures_only": "存在解析失败，见上方解析失败列表",
        "baseline_missing": "基线报告不存在：{path}（先用 --write-report 导出一次 JSON 报告）",
        "baseline_invalid": "基线报告格式不可用：{path}（需要 --write-report 生成的完整报告，含 tool_results）",
        "report_write_failed": "报告写入失败：{msg}",
        "config_error": "配置错误：{msg}",
        "ignored_summary": "ignore 过滤：{n} 条",
        "ignored_detail": "规则 {index}: {count}",
        "ignored_wrap": "（{detail}）",
        "invalid_argument": "参数错误：{msg}",
        "max_entries_negative": "--max-entries 必须是非负整数（0 表示不限制）",
        "budget_warnings_negative": "--max-warnings 必须是非负整数",
        "budget_warnings": "WARNING {count} 条超过预算 {limit}",
        "budget_non_error_negative": "--max-non-error 必须是非负整数",
        "budget_non_error": "非 ERROR 条目 {count} 条超过预算 {limit}",
        "budget_rule": "规则 {rule} 命中 {count} 条，超过预算 {limit}",
        "budget_spec": "--max-rule 需要 RULE=N 形式，收到 {spec}",
        "budget_limit_int": "--max-rule {rule} 的上限必须是整数",
        "budget_limit_negative": "--max-rule {rule} 的上限必须是非负整数",
        "cli_error": "pytexlogs 执行失败：{type}: {msg}（设置 PYTEXLOGS_DEBUG=1 可查看堆栈）",
        "summary_title": "PyTeXLogs 摘要",
        "n_entries": "{n} 条",
        "n_errors": "{n} 个错误",
        "n_warnings": "{n} 个警告",
        "n_hints": "{n} 个提示",
        "by_category": "按类别",
        "by_parser": "按解析器",
        "colon": "：",
    },
    "en": {
        "explain_empty": "Provide a log snippet, e.g. pytexlogs explain 'Missing character'",
        "explain_none": "No built-in hint matched; run `pytexlogs <log>` to inspect entry context first.",
        "no_results": "(no parse result: pass a .log / .blg file or an aux directory)",
        "no_new_entries": "(no new entries: everything was filtered out by --baseline/--severity)",
        "clean": "(parse complete: no errors or warnings)",
        "build_outcome": "(build outcome: {detail})",
        "stdin_empty": "warning: empty stdin, skipped",
        "stdin_repeated": "error: `-` may appear only once (stdin can be read only once)",
        "invalid_path": "warning: {path} is neither a file nor a directory, skipped",
        "cwd_fallback": "no valid input given; falling back to the current directory: {cwd}",
        "other_jobs": "warning: {dir} has unparsed logs from other jobs: {jobs} (use --jobname to select another job)",
        "top_boxes_hint": "note: --top-boxes needs --severity info or all; the current severity filters out typesetting entries, so the ranking will be empty",
        "missing_input_summary": "(missing inputs: {n}; {paths})",
        "job_header": "Job {job} · {auxdir} · outcome {outcome}{fls}",
        "fls_missing": "(.fls missing: {inputs} inputs / {outputs} outputs; {fls})",
        "parse_failures_header": "=== Parse Failures ===",
        "parse_failures_only": "Parse failures occurred; see the parse failures list above",
        "baseline_missing": "Baseline report not found: {path} (export a JSON report with --write-report first)",
        "baseline_invalid": "Baseline report format is unsupported: {path} (needs the full report from --write-report with tool_results)",
        "report_write_failed": "failed to write report: {msg}",
        "config_error": "config error: {msg}",
        "ignored_summary": "ignored by config: {n} entries",
        "ignored_detail": "rule {index}: {count}",
        "ignored_wrap": " ({detail})",
        "invalid_argument": "invalid argument: {msg}",
        "max_entries_negative": "--max-entries must be a non-negative integer (0 = unlimited)",
        "budget_warnings_negative": "--max-warnings must be a non-negative integer",
        "budget_warnings": "{count} WARNING entries exceed the budget of {limit}",
        "budget_non_error_negative": "--max-non-error must be a non-negative integer",
        "budget_non_error": "{count} non-ERROR entries exceed the budget of {limit}",
        "budget_rule": "rule {rule} matched {count} entries, exceeding the budget of {limit}",
        "budget_spec": "--max-rule expects RULE=N, got {spec}",
        "budget_limit_int": "--max-rule {rule} limit must be an integer",
        "budget_limit_negative": "--max-rule {rule} limit must be a non-negative integer",
        "cli_error": "pytexlogs failed: {type}: {msg} (set PYTEXLOGS_DEBUG=1 for a traceback)",
        "summary_title": "PyTeXLogs",
        "n_entries": "{n} entries",
        "n_errors": "{n} errors",
        "n_warnings": "{n} warnings",
        "n_hints": "{n} hints",
        "by_category": "By category",
        "by_parser": "By parser",
        "colon": ": ",
    },
}


def _msg(key: str, lang: str | None = None, **fields: str) -> str:
    """取本地化提示文案；未知语言回退中文。"""
    table = _MSG.get((lang or "zh").lower(), _MSG["zh"])
    return table[key].format(**fields)


#: 构建结局的人话解释（仅异常结局需要展示；ok/unknown 不打扰用户）。
_BUILD_OUTCOME_LABELS: dict[str, dict[str, str]] = {
    "zh": {
        "fatal": "构建失败，出现致命错误，未完成输出",
        "truncated": "日志不完整，构建可能被中止（未看到 Transcript written）",
        "no_output": "未产出任何页面（No pages of output）",
    },
    "en": {
        "fatal": "build failed with a fatal error, no output produced",
        "truncated": "incomplete log, the build was probably aborted (no Transcript written)",
        "no_output": "no pages of output",
    },
}


def _outcome_label(outcome: str, lang: str | None) -> str:
    """把 outcome 转成可读文案；未知语言/未知结局返回空串。"""
    return _BUILD_OUTCOME_LABELS.get((lang or "zh").lower(), _BUILD_OUTCOME_LABELS["zh"]).get(outcome, "")
