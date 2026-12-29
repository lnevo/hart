from __future__ import annotations

import re
from collections.abc import Sequence

import shell_parse
from shell_parse import SimpleCommand

SEARCHES = {"grep", "log", "show", "diff"}
LOOKUPS = {"merge-base", "rev-parse", "ls-files", "status"}
PLAIN = {"cd", "echo", "true", "cat", "ls", "stat", "head", "tail", "grep", "wc", "cut", "tr"}
FILTERS = {"sort": re.compile(r"-[bdfgnruV]+"), "uniq": re.compile(r"-[cdiu]+")}
LONG = frozenset(
    "--abbrev-commit --abbrev-ref --after --after-context --all --all-match --and --author --basic-regexp --before"
    " --before-context --branches --break --cached --check --color --column --context --count --date --decorate"
    " --diff-filter --exit-code --extended-regexp --files-with-matches --files-without-match --find-renames"
    " --first-parent --fixed-strings --follow --format --function-context --graph --grep --heading --ignore-all-space"
    " --ignore-case --invert-match --is-ancestor --line-number --max-count --max-depth --merges --name-only"
    " --name-status --no-color --no-decorate --no-ext-diff --no-index --no-merges --no-patch --no-renames"
    " --no-textconv --not --numstat --oneline --only-matching --or --patch --perl-regexp --pickaxe-all"
    " --pickaxe-regex --pretty --quiet --remotes --reverse --short --shortstat --show-function --show-toplevel"
    " --since --staged --stat --summary --unified --until --untracked --verify --word-diff --word-regexp".split()
)
SHORT_GREP = re.compile(r"-[nEiwlLchHoqvFGPpWarzI0-9]*(?:[efmABC].*)?", re.S)
SHORT_LOG = re.compile(r"-(?:\d+|[pzuswbRMCiEFcm]+|[nUSGLMC].*)", re.S)
EXPANDS = re.compile(r"\$(?![|)]|\Z)|`")
MAY_BE_OPTION = ("{", "*", "?", "[")
QUIET = re.compile(r"\d*>&\d|(?:\d*|&)>>?/dev/null")
QUIET_APART = re.compile(r"(?:\d*|&)>>?")
SED_ADDRESS = r"(?:\d+|/(?:[^/\\\n\[$`]|\\[^/\n])*/)"
SED_PRINT = re.compile(rf"{SED_ADDRESS}(?:,{SED_ADDRESS})?p(?:;{SED_ADDRESS}(?:,{SED_ADDRESS})?p)*")
SED_OPTIONS = {"-n", "-E", "-r"}
TOOL_NAMES = {"PAGER", "LESS", "LESSOPEN", "LESSCLOSE", "LV", "EDITOR", "VISUAL", "SHELL", "TMPDIR", "ENV"}
FUNCTION = re.compile(r"(?<![\w-])function(?![\w-])")


def _without_quiet(words: Sequence[str]) -> list[str] | None:
    kept = []
    for word, after in zip(words, [*words[1:], ""]):
        if QUIET.fullmatch(word) or (QUIET_APART.fullmatch(word) and after == "/dev/null"):
            continue
        if ">" in word:
            return None
        kept.append(word)
    return kept


def _options_end(args: Sequence[str]) -> int:
    ends = (i for i, w in enumerate(args) if w == "--" and i and not args[i - 1].startswith("-"))
    return next(ends, len(args))


def _git_reads(args: list[str], names_flag: bool) -> bool:
    while args and args[0] in ("-C", "--no-pager"):
        drop = 2 if args[0] == "-C" else 1
        if names_flag and any(EXPANDS.search(w) for w in args[:drop]):
            return False
        args = args[drop:]
    if not args or args[0] not in (SEARCHES if names_flag else SEARCHES | LOOKUPS):
        return False
    sub, rest = args[0], args[1:]
    if names_flag and sub != "grep" and any(".hart_operating" in w for w in rest):
        return False
    short = SHORT_GREP if sub == "grep" else SHORT_LOG
    for word in rest:
        if word.startswith("--"):
            if word != "--" and word.split("=", 1)[0] not in LONG:
                return False
        elif word.startswith("-") and not short.fullmatch(word):
            return False
    before = rest[: _options_end(rest)]
    unseen = names_flag and any(EXPANDS.search(w) for w in before)
    return not unseen and not any(w.startswith(MAY_BE_OPTION) for w in before)


def _sed_reads(args: list[str]) -> bool:
    while args and args[0] in SED_OPTIONS:
        args = args[1:]
    if not args or not SED_PRINT.fullmatch(args[0]):
        return False
    return not any(EXPANDS.search(w) or w.startswith(("-", *MAY_BE_OPTION)) for w in args[1:])


def _inert_name(name: str) -> bool:
    return "_" not in name and name not in shell_parse.SHELL_SET | TOOL_NAMES


def reads(cmd: SimpleCommand, names_flag: bool) -> bool:
    """True when `cmd` only prints: its program is named without a path and every option is on a list here."""
    if cmd.from_input or cmd.elsewhere:
        return False
    if not cmd.words:
        return all(_inert_name(n) for n in (*cmd.assigned, *([cmd.loop_name] if cmd.loop_name else [])))
    words = _without_quiet(cmd.words)
    if cmd.assigned or not words:
        return False
    name, args = words[0], words[1:]
    if name == "git":
        return _git_reads(args, names_flag)
    if name == "sed":
        return _sed_reads(args)
    if name in FILTERS:
        return all(FILTERS[name].fullmatch(w) for w in args)
    return name in PLAIN


def line_reads(command: str, found: Sequence[SimpleCommand], names: re.Pattern[str]) -> bool:
    """True when every command of the line only prints, so text that names the flag reaches no program that acts."""
    if FUNCTION.search(command):
        return False
    return all(reads(c, any(names.search(w) for w in c.words)) for c in found)
