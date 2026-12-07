"""The code an interpreter runs, for subagent_guard.py: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:  # why: loaded by path from the tests
    sys.path.insert(0, HERE)
import shell_parse  # noqa: E402
import subagent_allow  # noqa: E402
from shell_parse import SimpleCommand  # noqa: E402

INTERPRETER_VALUES = {
    "python": frozenset({"-W", "-X"}),
    "node": frozenset({"-r", "--require", "--import"}),
    "perl": frozenset({"-I"}),
    "ruby": frozenset({"-I", "-r", "-E", "-C"}),
}
INTERPRETER_ATTACHED = {"python": "WX", "node": "r", "perl": "IMmilx0CdD", "ruby": "IrECxi0TWKF"}
INTERPRETER_CODE_LETTERS = {"python": "cmVh", "node": "ceph", "perl": "eEVh", "ruby": "eh"}
INTERPRETER_CODE = {"--eval", "--print", "--version", "--help", "--test", "--check"}
PYTHON = re.compile(r"python[\d.]*")
UNSEEN_CODE = re.compile("[$`" + shell_parse.QUOTED_DOLLAR + shell_parse.ANSI_C + "]")


def gives_code(word: str, letters: str, attached: str) -> bool:
    for letter in word[1:]:
        if letter in letters:
            return True
        if letter in attached:
            return False
    return False


def script_index(program: str, args: list[str]) -> int | None:
    name = program.rstrip("0123456789.")
    values = INTERPRETER_VALUES.get(name, frozenset())
    letters, attached = INTERPRETER_CODE_LETTERS.get(name, ""), INTERPRETER_ATTACHED.get(name, "")
    i = 0
    while i < len(args):
        word = args[i]
        if word in shell_parse.STDIN_PATHS:
            return None
        if not word.startswith("-"):
            return i
        if word in INTERPRETER_CODE or (not word.startswith("--") and gives_code(word, letters, attached)):
            return -1
        i += 2 if word in values else 1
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


def plain_python(program: str, cmd: SimpleCommand, python_env: bool = False) -> bool:
    if python_env or cmd.assigned or cmd.from_input or cmd.input_unseen or not PYTHON.fullmatch(program):
        return False
    ops, here, _ = shell_parse.operands(list(cmd.words[1:]))
    found = subagent_allow.python_code(ops, cmd.stdin, here)
    if found is None:
        return False
    code, from_stdin = found
    # why: the shell expands $ and backticks in a -c word or an unquoted heredoc, so the code Python runs is unseen
    seen = cmd.stdin_literal if from_stdin else not UNSEEN_CODE.search(code)
    return seen and subagent_allow.plain_python(code.translate(shell_parse.UNMARK))
