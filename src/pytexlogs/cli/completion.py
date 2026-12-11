"""Shell 补全脚本生成器。

选项与子命令清单都从 argparse 解析器自动提取，避免 CLI 新增参数/子命令后
补全脚本漂移。只补名字，不猜文件或项目名。
"""

import argparse

__all__ = ["render_completion", "option_strings", "subcommand_options"]


def option_strings(parser: argparse.ArgumentParser) -> list[str]:
    """提取解析器支持的全部选项字符串（短选项 + 长选项），保持声明顺序。"""
    result: list[str] = []
    for action in parser._actions:  # noqa: SLF001 - argparse 没有公开的 actions 接口
        for opt in action.option_strings:
            if opt not in result:
                result.append(opt)
    return result


def subcommand_options(parser: argparse.ArgumentParser) -> dict[str, list[str]]:
    """子命令名 → 该子命令自己的选项字符串；非子命令解析器返回空 dict。"""
    for action in parser._actions:  # noqa: SLF001 - 同上
        if isinstance(action, argparse._SubParsersAction):
            return {name: option_strings(sub) for name, sub in action.choices.items()}
    return {}


def _merged(global_opts: list[str], per_command: list[str]) -> list[str]:
    """全局选项在前、子命令选项在后，去重保序。"""
    result = list(global_opts)
    for opt in per_command:
        if opt not in result:
            result.append(opt)
    return result


def render_completion(shell: str, parser: argparse.ArgumentParser, prog: str = "pytexlogs") -> str:
    """生成指定 shell 的补全脚本；补选项名与子命令名。"""
    global_opts = option_strings(parser)
    commands = subcommand_options(parser)
    options = " ".join(global_opts)
    func = f"_{prog}"

    if shell == "bash":
        case_lines = [
            '        "{}") opts="{}" ;;'.format(name, " ".join(_merged(global_opts, opts)))
            for name, opts in commands.items()
        ]
        cases = "\n".join(case_lines)
        command_words = " ".join(commands)
        return f"""# {prog} bash completion
{func}() {{
    local cur prev sub opts
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"
    sub="${{COMP_WORDS[1]}}"
    if [[ $COMP_CWORD -eq 1 && "$cur" != -* ]]; then
        COMPREPLY=( $(compgen -W "{command_words}" -- "$cur") )
        return 0
    fi
    opts="{options}"
    case "$sub" in
{cases}
    esac
    if [[ "$cur" == -* ]]; then
        COMPREPLY=( $(compgen -W "$opts" -- "$cur") )
    fi
}}
complete -o default -F {func} {prog}
"""

    if shell == "zsh":
        # zsh 的按子命令分支需要 _arguments 状态机，这里保持单层：全局选项 +
        # 子命令名一起 compadd，仍是可用的超集，不会给出错误候选。
        all_opts = _merged(global_opts, [opt for opts in commands.values() for opt in opts])
        words = " ".join([*commands, *all_opts])
        return f"""#compdef {prog}
# {prog} zsh completion
{func}() {{
    local -a cands
    cands=({words})
    compadd -- $cands
}}
compdef {func} {prog}
"""

    if shell == "fish":
        lines = [
            f"# {prog} fish completion",
            *(f"complete -c {prog} -f -n '__fish_use_subcommand' -a '{name}'" for name in commands),
            *(f"complete -c {prog} -l {opt[2:]}" for opt in global_opts if opt.startswith("--")),
            *(
                f"complete -c {prog} -n '__fish_seen_subcommand_from {name}' -l {opt[2:]}"
                for name, opts in commands.items()
                for opt in opts
                if opt.startswith("--") and opt not in global_opts
            ),
        ]
        return "\n".join(lines) + "\n"

    if shell == "powershell":
        quoted = ",".join(f"'{opt}'" for opt in _merged(global_opts, []))
        quoted_cmds = ",".join(f"'{name}'" for name in commands)
        return f"""# {prog} powershell completion
Register-ArgumentCompleter -Native -CommandName '{prog}' -ScriptBlock {{
    param($wordToComplete, $commandAst, $cursorPosition)
    $options = @({quoted})
    $commands = @({quoted_cmds})
    $words = $commandAst.ToString().Split(' ')
    $cands = if ($words.Count -le 2) {{ $options + $commands }} else {{ $options }}
    $cands | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
    }}
}}
"""

    raise ValueError(f"unsupported shell: {shell}")
