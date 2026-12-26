"""subagent_guard.py's interpreter options: where an interpreter's script stands, so `python3 <host script>` counts."""

from __future__ import annotations

import re

import shell_parse

INTERPRETER_VALUES = {
    "python": frozenset({"-W", "-X", "--check-hash-based-pycs"}),
    "node": frozenset({"-r", "--require", "--import"}),
    "perl": frozenset({"-I"}),
    "ruby": frozenset({"-I", "-r", "-E", "-C"}),
}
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
    name = program.removeprefix("hart-").rstrip("0123456789.")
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
