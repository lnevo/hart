"""The names of a landing, for subagent_land.py: the words themselves, and shell words that may become one of them (a
glob, a brace list, a variable, a substitution)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from fnmatch import fnmatchcase
from itertools import islice

from shell_parse import ASSIGNMENT, SETTERS, SimpleCommand, apart, base

# why: highball is what a worktree from before the rename still calls make land
GOALS = ("land", "takeover", "housekeeping", "highball")
# why: matched only on the text of a program the guard cannot read, never on a whole readable line
WORD = re.compile(
    r"\b(land|land_wait|takeover|housekeeping|highball)\b|--la(?:n|nd)?(?![\w-])"
    r"|gh\s+pr\s+merge|['\"]merge['\"]|/merges?\b|mergePullRequest|enablePullRequestAutoMerge"
)
# why: "la"+"nd", l""and, l\and and l$@and all run as land
JOINED = re.compile(r"['\"]\s*\+\s*['\"]|['\"\\]|\$[@*]")
SIMPLE_ECHO = re.compile(r"(?:\$\(|`)\s*(?:echo|printf)\s+([\w\s./=:'\"-]*?)(?:\\n)?['\"]?\s*(?:\)|`)")
FINDS = r"(?:command -v|which|echo) [\w./~-]+"
LOOKUP = re.compile(rf"(?:\$\(|`)\s*((?:command -v|which) [\w./~-]+(?:\s*\|\|\s*{FINDS})*)\s*(?:\)|`)")
CLOCK = re.compile(r"\$\(date \+%s\)")
DEFAULT = re.compile(r"\$\{(\w+):-([\w./~@+-]+)\}")
READERS = {"read", "readarray", "mapfile", "getopts", "unset", "printf"}
READ_NAME = re.compile(r"(?:-\w*v)?([A-Za-z_]\w*)")
APPENDED = re.compile(r"([A-Za-z_]\w*)(?:\[.*?\])?\+=")
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
UNSEEN = re.compile(r"[$`]")
WILD = re.compile(r"\$\(.*\)|`[^`]*`|\$\{[^}]*\}|\$\w+|\$[@*#?!-]|\*|\?|\[[^\]]+\]|\{[^{}]*,[^{}]*\}", re.S)
MAX_READINGS = 32


def named(text: str) -> bool:
    return bool(WORD.search(text) or WORD.search(JOINED.sub("", text)))


def assigned(found: Iterable[SimpleCommand]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    lists: dict[str, set[tuple[str, ...]]] = {}
    loops: list[str] = []
    unknown: set[str] = set()
    for cmd in (c for c in found if not apart(c)):
        head, words = cmd.words[0] if cmd.words else "", cmd.words[1:]
        sets = [w.split("=", 1) for w in words if ASSIGNMENT.fullmatch(w)] if head in SETTERS else []
        for name, value in [*cmd.assigned.items(), *sets]:
            out.setdefault(name, []).append(value)
        for name, values in cmd.loops.items():
            lists.setdefault(name, set()).add(values)
        loops.append(cmd.loop_name)
        # why: read C, printf -vC and C+=x set a variable to what the text does not show
        changed = words if head in READERS else [head, *(words if head in SETTERS else ())]
        unknown |= {m[1] for w in changed if (m := (READ_NAME if head in READERS else APPENDED).match(w))}
    unknown |= {n for n, values in out.items() if n in lists or len(set(values)) > 1}
    # why: a loop whose list the text does not show has a header and no list
    unknown |= {n for n in loops if loops.count(n) != len(lists.get(n, ()))}
    for name, given in lists.items():
        out.setdefault(name, []).extend(v for values in sorted(given) for v in values)
    # why: a variable set twice may hold either value or neither: the word as it stands comes first
    return {n: [f"${{{n}}}", *dict.fromkeys(v)] if n in unknown else [*dict.fromkeys(v)] for n, v in out.items()}


def looked_up(found: re.Match[str]) -> str:
    given = [w for w in found[1].split() if w not in ("command", "-v", "which", "echo", "||")]
    kinds = {re.sub(r"^hart-|[\d.]+$", "", base(w)) for w in given}
    return given[0] if len(kinds) == 1 else found[0]


def readings(word: str, values: Mapping[str, Sequence[str]]) -> list[str]:
    # why: what the word may read as, with the variables the line sets filled in, each once (A=$B; B=$A has no end)
    def expand(text: str, used: frozenset[str]) -> Iterator[str]:
        for m in VARIABLE.finditer(text):
            name = m[1] or m[2]
            if name in values and name not in used:
                for value in values[name]:
                    yield from expand(text[: m.start()] + value + text[m.end() :], used | {name})
                return
        # why: $(echo test) and `printf land` print the words they show
        text = CLOCK.sub("0", text)  # why: a number starts no program, so $(($(date +%s)-s)) hides none
        text = SIMPLE_ECHO.sub(lambda m: re.sub(r"['\"]", "", m[1]).strip(), text)
        # why: $(command -v python3 || echo python3) and ${PY:-python3} name the program they give
        text = DEFAULT.sub(lambda m: m[0] if m[1] in values else m[2], text)
        yield LOOKUP.sub(looked_up, text)

    return list(islice(expand(word, frozenset()), MAX_READINGS))


def may_be(word: str, names: Iterable[str]) -> bool:
    """True when the shell may turn `word` into one of `names`. A word that is only a variable or a substitution says
    nothing about its value: False, and the caller decides on the text around it."""
    if not WILD.search(word):
        return word in names
    if "{" in WILD.sub(lambda m: m[0][0], word) and named(word):
        return True
    if not re.search(r"\w|\[", WILD.sub(lambda m: m[0][0], word)):
        return False
    return any(fnmatchcase(name, WILD.sub(lambda m: "*" if m[0][0] in "$`" else m[0], word)) for name in names)
