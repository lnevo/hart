from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from block_log import Rule

FOLDERS = ("private", ".secrets")
_NAMES = "|".join(re.escape(f) for f in FOLDERS)
# why: macOS's own /private/var and /private/tmp start with a slash, so they do not match.
_RELATIVE = re.compile(r"(?:^|[\s'\"=(,:])(?:\.{1,2}/)*(?:" + _NAMES + r")(?:/|$)")
_WORKTREE = re.compile(r"/\.claude/worktrees/[^/\s'\"]+/(?:" + _NAMES + r")(?=/|$|[\s'\")\];,])")


def _absolute(tops: Iterable[str]) -> re.Pattern[str] | None:
    spelled = set()
    home = os.path.expanduser("~")
    for top in tops:
        if not top:
            continue
        top = top.rstrip("/")
        spelled.add(top)
        if top.startswith(home + "/"):
            spelled.add("~" + top[len(home) :])
            spelled.add("$HOME" + top[len(home) :])
    if not spelled:
        return None
    alts = "|".join(re.escape(t) for t in sorted(spelled, key=len, reverse=True))
    return re.compile(r"(?:" + alts + r")/(?:" + _NAMES + r")(?=/|$|[\s'\")\];,])")


def names_private(text: str, tops: Iterable[str] = ()) -> bool:
    if _RELATIVE.search(text) or _WORKTREE.search(text):
        return True
    absolute = _absolute(tops)
    return bool(absolute and absolute.search(text))


MESSAGE_FLAGS = ("-m", "--message", "--title", "-t", "--body", "-b", "--subject")


def _arguments(words: Sequence[str]) -> list[str]:
    if words[:1] not in (("git",), ("gh",)):
        return list(words[1:])
    # why: a commit message or PR title that mentions the folders reads nothing from them
    kept, skip = [], False
    for word in words[1:]:
        if skip:
            skip = False
        elif word in MESSAGE_FLAGS:
            skip = True
        elif not any(word.startswith(f + "=") for f in MESSAGE_FLAGS if f.startswith("--")):
            kept.append(word)
    return kept


# why: the program word may sit in a private folder; running it is allowed
def command_problem(words: Sequence[str], assigned: Iterable[str], tops: Iterable[str]) -> str | None:
    tops = list(tops)
    for word in [*_arguments(words), *assigned]:
        if names_private(word, tops):
            return f"{word!r} is inside a private folder"
    return None


def inside(path: str, tops: Iterable[str]) -> bool:
    real = os.path.normpath(path)
    for top in tops:
        if not top:
            continue
        rel = os.path.relpath(real, os.path.normpath(top))
        if rel.split(os.sep)[0] in FOLDERS:
            return True
    return bool(_WORKTREE.search(real))


RULES = {
    "private-folder": Rule(
        "The gitignored folders private/ and .secrets hold the owner's logins, hosts and keys; agents do not read or write them.",
        "ask the owner for the value you need; a program kept there, or a deploy script that reads its own config, still runs",
    )
}


def problem(
    command: str,
    commands: Sequence[Any],
    cwd: str,
    main_of: Callable[[str], str | None],
    git: Callable[..., str],
) -> tuple[str, str] | None:
    if not any(name in command for name in FOLDERS):
        return None
    tops = [main_of(cwd) or "", git(cwd, "rev-parse", "--show-toplevel")] if cwd else []
    for cmd in commands:
        what = command_problem(cmd.words, cmd.assigned.values(), tops)
        if what:
            return "private-folder", what
    return None
