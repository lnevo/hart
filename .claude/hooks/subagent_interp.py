"""subagent_guard.py's interpreter options: where an interpreter's script, module or code stands."""

from __future__ import annotations

import re

import shell_parse

Found = tuple[str, str]
EXPANDS = re.compile("[$" + shell_parse.QUOTED_DOLLAR + r"][A-Za-z_{(0-9@*#?!$=~^+-]|`")
SOURCES = {"source", "."}
INTERPRETER_VALUES = {
    "python": frozenset({"-W", "-X", "--check-hash-based-pycs"}),
    "node": frozenset({"-r", "--require", "--import"}),
    "perl": frozenset({"-I"}),
    "ruby": frozenset({"-I", "-r", "-E", "-C"}),
}
PYTHON_LONG_FLAGS = frozenset({"--", "--help", "--help-all", "--help-env", "--help-xoptions", "--version"})
# why: perl -lI lib $s runs $s (-l takes digits only, then -I takes lib); a regex is what a letter takes before its cluster goes on
CLUSTERS = {
    "python": {**dict.fromkeys("cmVh", "code"), **dict.fromkeys("WX", "next")},
    "node": {**dict.fromkeys("ceph", "code"), "r": "next"},
    "perl": {
        **dict.fromkeys("eEVh", "code"),
        "I": "next",
        **dict.fromkeys(["i", "M", "m", "x", "C", "F", "-", "tab"], "rest"),
        **{"l": "0[0-7]{0,3}|[0-7]{0,3}", "0": "x.+|[0-7]{0,3}", "d": "[:=].*|", "D": r"\w*", "space": r"\x20*-|.*"},
    },
    "ruby": {
        **dict.fromkeys("eh", "code"),
        **dict.fromkeys("IrECX", "next"),
        **dict.fromkeys("xiF-", "rest"),
        **{"0": "[0-7]{0,3}", "T": "[0-7]{0,2}", "W": ":.*|[0-7]?", "K": "."},
    },
}
INTERPRETER_CODE = {"--eval", "--print", "--version", "--help", "--test", "--check"}


def cluster(word: str, name: str) -> tuple[str, int]:
    spec, at = CLUSTERS.get(name, {}), 1
    while at < len(word) and not word.startswith("--"):
        letter = word[at] if not word[at].isspace() else "space" if word[at] == " " else "tab"
        how = spec.get(letter, "")
        if how == "code" or (how == "next" and at == len(word) - 1):
            return how, at
        if how in ("next", "rest"):
            break
        match = re.match(how, word[at + 1 :]) if how else None
        at += 1 + (len(match.group()) if match else 0)
    return "", 0


def script_index(program: str, args: list[str]) -> int | None:
    name = program.rstrip("0123456789.")
    values = INTERPRETER_VALUES.get(name, frozenset())
    i = 0
    while i < len(args):
        word = args[i]
        if word in shell_parse.STDIN_PATHS:
            return None
        if not word.startswith("-"):
            return i
        kind = cluster(word, name)[0]
        if word in INTERPRETER_CODE or kind == "code":
            return -1
        i += 2 if word in values or kind == "next" else 1
    return None


def reads_stdin(program: str, args: list[str]) -> bool:
    return script_index(program, shell_parse.operands(args)[0]) is None


def inline_code(args: list[str], stdin: str) -> str:
    code = [stdin, *shell_parse.operands(args)[1]]
    for i, word in enumerate(args):
        if word in INTERPRETER_CODE or re.fullmatch(r"-[A-Za-z]*[ceE]", word):
            code += args[i + 1 : i + 2]
        elif re.fullmatch(r"-[ceE].+", word):
            code.append(word[2:])
    return " ".join(code)


def expands(word: str) -> bool:
    return bool(EXPANDS.search(word)) or (shell_parse.ANSI_C in word and "\\" in word)


def plain(word: str) -> str:
    return word.replace(shell_parse.ANSI_C, "").translate(shell_parse.UNMARK)


def script_expansion(program: str, args: list[str]) -> Found | None:
    ops = shell_parse.operands(args)[0]
    script = 0 if program in SOURCES else script_index(program, [plain(w) for w in ops])
    if script is not None and script >= 0 and ops[script : script + 1] and expands(ops[script]):
        return "expansion-program", f"An expansion names the script {program} runs: {plain(ops[script])}."
    module = module_word(program, ops)
    if module and expands(module):
        return (
            "expansion-program",
            f"An expansion names the module {program} -m runs: {plain(module)}. Write the module out after -m;"
            " an expansion may stand in its arguments.",
        )
    return None


def module_word(program: str, ops: list[str]) -> str:
    if program.rstrip("0123456789.") != "python":
        return ""
    found = module_words(ops)
    return next((w for w in found if expands(w)), found[0] if found else "")


def module_words(ops: list[str]) -> list[str]:
    values, found, todo, seen = INTERPRETER_VALUES["python"], [], [0], set()
    while todo:
        i = todo.pop()
        if i in seen or i >= len(ops) or not plain(ops[i]).startswith("-"):
            continue
        seen.add(i)
        word = plain(ops[i])
        if word.startswith("--"):
            # why: an unlisted long option may or may not take the next word as its value, so both are scanned
            known = word in values or "=" in word or word in PYTHON_LONG_FLAGS
            todo += [i + 2] if word in values else [i + 1] if known else [i + 1, i + 2]
            continue
        kind, at = cluster(word, "python")
        if kind == "code" and word[at] == "m":
            # why: an attached module (-m$x) is in the same word; the whole word is checked for an expansion
            found += [ops[i]] if len(word) > at + 1 else ops[i + 1 : i + 2]
        elif kind != "code":
            todo.append(i + (2 if kind == "next" else 1))
    return found
