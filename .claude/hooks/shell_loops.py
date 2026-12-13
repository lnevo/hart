from __future__ import annotations

import itertools
import re
from collections.abc import Mapping, Sequence

MAX_CHOICES = 64
PLAIN = re.compile(r"[\w./@+,%:=~-]+", re.ASCII)
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
OPENERS = {"then", "else", "elif", "{", "!", "if", "while", "until", "time"}
Values = Mapping[str, tuple[str, ...]]


def _header(words: Sequence[str]) -> dict[str, tuple[str, ...]]:
    # why: a loop whose list does not resolve still sets NAME; () marks it so a same-name outer loop is not trusted
    if len(words) < 2 or not NAME.fullmatch(words[1]):
        return {}
    listed = tuple(words[3:])
    plain = words[0] == "for" and words[2:3] == ["in"] and all(PLAIN.fullmatch(w) for w in listed)
    return {words[1]: listed if plain else ()}


def body_values(parts: Sequence[Sequence[str]]) -> list[dict[str, tuple[str, ...]]]:
    # why: a use after `done` or in another pipeline element may see NAME unset; only the body is spelled out
    stack: list[dict[str, tuple[str, ...]]] = []
    pending: dict[str, tuple[str, ...]] | None = None
    out: list[dict[str, tuple[str, ...]]] = []
    nested: set[str] = set()
    for words in parts:
        head, i = pending, 0
        pending = None
        while i < len(words) and words[i] in OPENERS | {"do", "done"}:
            if words[i] == "do":
                # why: an inner loop of the same name leaves its last word in NAME for the rest of the outer body
                nested |= {n for n in head or {} if any(n in frame for frame in stack)}
                stack.append(head or {})
                head = None
            elif words[i] == "done" and stack:
                stack.pop()
            i += 1
        rest = words[i:]
        if rest[:1] in (["for"], ["select"]):
            pending = _header(rest)
        out.append({k: v for frame in stack for k, v in frame.items()})
    return [{k: v for k, v in got.items() if v and k not in nested} for got in out]


def use(name: str) -> str:
    # why: zsh reads $NAME[2,-1] as a slice and $NAME:h as a modifier; a `:` before a blank or sign modifies nothing
    return rf"(?:{name}(?![\w\[])(?!:[A-Za-z&])|\{{{name}\}}(?!\[))"


def mentioned(name: str, text: str) -> int:
    # why: a `-` inside a word (tools/mqtt-mimic) starts no option, so mimic is no -vNAME
    rest = re.sub(r"\$" + use(name), "", text)
    return len(re.findall(rf"(?:^|[^\w-]|(?<![\w-])-+[A-Za-z]+){name}(?!\w)", rest))


def resolvable(name: str, text: str, unseen: re.Pattern[str], shell_set: frozenset[str]) -> bool:
    # why: an assignment, read, unset, printf -v or ${NAME:=x} changes the value the loop gave
    if name in shell_set or name.startswith(("BASH", "ZSH")) or unseen.search(text):
        return False
    return not mentioned(name, re.sub(rf"(?<![\w-])for[ \t]+{name}[ \t]+in(?![\w-])", " ", text))


def choices(loops: Values, text: str, unseen: re.Pattern[str], shell_set: frozenset[str]) -> list[dict[str, str]]:
    names = [n for n in loops if resolvable(n, text, unseen, shell_set)]
    total = 1
    for n in names:
        total *= len(loops[n])
    if not names or total > MAX_CHOICES:
        return [{}]
    return [dict(zip(names, combo)) for combo in itertools.product(*(loops[n] for n in names))]
