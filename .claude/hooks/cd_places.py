from __future__ import annotations

import os
import re
from collections.abc import Sequence

import shell_parse

UNSHOWN = re.compile(r"[$`{}*?\[]")  # an ssh target or cd destination the text does not spell out


# why: shell_parse leaves redirections in a command's words; `2>&1` is no branch name. `>` alone takes the next word.
REDIRECT = re.compile(r"(?:\d+|&)?(?:>>|>&|>\||<<<|<<|<&|<>|>|<)(.*)", re.S)


def without_redirects(words: Sequence[str]) -> list[str]:
    kept: list[str] = []
    skip = False
    for w in words:
        if skip:
            skip = False
        elif m := REDIRECT.fullmatch(w):
            skip = not m.group(1)
        else:
            kept.append(w)
    return kept


# why: the shell drops a comment, shell_parse keeps it as words.
def uncommented(words: Sequence[str]) -> list[str]:
    return list(words[: next((i for i, w in enumerate(words) if w.startswith("#")), len(words))])


CD_OPTION = re.compile(r"-[LPe@]+")


# why: None is a directory the text does not show (`cd -`, a variable, the pushd stack); it may be the main checkout.
def cd_dest(words: Sequence[str]) -> str | None:
    head, args = shell_parse.base(words[0]), uncommented(words[1:])
    while args and CD_OPTION.fullmatch(args[0]):
        args.pop(0)
    args = args[1:] if args[:1] == ["--"] else args
    if head == "popd" or len(args) > 1 or (head == "pushd" and not args):
        return None
    dest = args[0] if args else "~"
    return None if dest.startswith(("-", "+")) or UNSHOWN.search(dest) else os.path.expanduser(dest)


Place = str | None


# why: a cd in a subshell or substitution that ended does not move later commands; one in text read again may (eval).
def places(start: str, cds: Sequence[tuple[tuple[str, ...], Place]], scope: tuple[str, ...]) -> set[Place]:
    found: set[Place] = {start}
    for at, dest in cds:
        same = next((i for i, (a, b) in enumerate(zip(at, scope)) if a != b), min(len(at), len(scope)))
        if same < len(at) and not at[same].startswith("-"):
            continue
        moved = {
            None if dest is None or (p is None and not os.path.isabs(dest)) else os.path.join(p or "", dest)
            for p in found
        }
        found = moved if same == len(at) else found | moved
    return found
