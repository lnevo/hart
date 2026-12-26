"""The names of a landing, for subagent_land.py: the words themselves, words joined from pieces, and shell words that
may become one of them (a glob, a brace list, a variable, a substitution)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from shell_parse import ASSIGNMENT, SETTERS, SimpleCommand

# why: highball is what a worktree from before the rename still calls make land
GOALS = ("land", "land-wait", "takeover", "housekeeping", "highball", "highball-wait")
# why: matched only on the text of a program the guard cannot read, never on a whole readable line
WORD = re.compile(
    r"\b(land|land_wait|takeover|housekeeping|highball)\b|--la(?:n|nd)?(?![\w-])"
    r"|gh\s+pr\s+merge|['\"]merge['\"]|/merges?\b|mergePullRequest|enablePullRequestAutoMerge"
)
# why: "la"+"nd", l""and, l\and, l[a]nd and l$@and all run as land
JOINED = (
    (re.compile(r"(['\"])\s*\+\s*(['\"])"), ""),
    (re.compile(r"\$(?:[@*]|\{\w*\})|['\"\\]"), ""),
    (re.compile(r"\[(\w)\]"), r"\1"),
)
SUBSTITUTION = re.compile(r"\$\(.*\)|`[^`]*`", re.S)
SIMPLE_ECHO = re.compile(r"(?:\$\(|`)\s*(?:echo|printf)\s+([\w\s./=:'\"-]*?)(?:\\n)?['\"]?\s*(?:\)|`)")
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
UNSEEN = re.compile(r"[$`]")
WILD = re.compile(r"\$\(.*\)|`[^`]*`|\$\{[^}]*\}|\$\w+|\$[@*#?!-]|\*|\?|\[[^\]]+\]|\{[^{}]*,[^{}]*\}", re.S)
MAX_READINGS = 32


def plain(text: str) -> str:
    for pattern, by in JOINED:
        text = pattern.sub(by, text)
    return text


def named(text: str) -> bool:
    return bool(WORD.search(text) or WORD.search(plain(text)))


def assigned(found: Iterable[SimpleCommand]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for cmd in found:
        sets = [w.split("=", 1) for w in cmd.words[1:] if ASSIGNMENT.fullmatch(w)] if cmd.words[:1] else []
        pairs = [*cmd.assigned.items(), *(sets if cmd.words[:1] and cmd.words[0] in SETTERS else [])]
        for name, value in pairs:
            out.setdefault(name, []).append(value)
        for name, values in cmd.loops.items():
            out.setdefault(name, []).extend(values)
    return out


def spoken(word: str) -> str:
    # why: $(echo test) and `printf land` print the words they show
    return SIMPLE_ECHO.sub(lambda m: re.sub(r"['\"]", "", m.group(1)).strip(), word)


def readings(word: str, values: Mapping[str, Sequence[str]]) -> list[str]:
    # why: what the word may read as, with each variable the line sets filled in; one it does not set stays
    out, todo = [], [spoken(word)]
    while todo and len(out) < MAX_READINGS:
        text = todo.pop()
        name = next((n for m in VARIABLE.finditer(text) if (n := m.group(1) or m.group(2)) in values), "")
        if not name:
            out.append(text)
            continue
        use = re.compile(rf"\$(?:\{{{name}\}}|{name}(?!\w))")
        # why: a value that names its own variable (X=$X:y) is filled in once
        kept = [use.sub("", v) for v in values[name][:MAX_READINGS]]
        todo += [spoken(use.sub(lambda _m, v=v: v, text)) for v in kept]
    return out


def literal(word: str) -> bool:
    return bool(re.search(r"\w", WILD.sub("", word)))


def pattern_of(word: str) -> str:
    out, at = "", 0
    for m in WILD.finditer(word):
        out += re.escape(word[at : m.start()])
        at, part = m.end(), m.group()
        if part == "?":
            out += "."
        elif part[0] == "[":
            out += (
                "[" + re.sub(r"^!", "^", part[1:-1]).replace("\\", "\\\\").replace("[", "\\[").replace("--", "-") + "]"
            )
        elif part[0] == "{":
            out += "(?:" + "|".join(re.escape(p) for p in part[1:-1].split(",")) + ")"
        else:
            out += ".*"
    return out + re.escape(word[at:])


def may_be(word: str, names: Iterable[str]) -> bool:
    """True when the shell may turn `word` into one of `names`. A word that is only a variable or a substitution says
    nothing about its value: False, and the caller decides on the text around it."""
    if not WILD.search(word):
        return word in names
    if not literal(word) and not re.search(r"[\[{]", WILD.sub(lambda m: m.group()[0], word)):
        return False
    try:
        shape = re.compile(pattern_of(word), re.S)
    except re.error:
        return True
    return any(shape.fullmatch(name) for name in names)
