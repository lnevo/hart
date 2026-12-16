"""Private folders (/private/, /.secrets in .gitignore): main_guard and edit_guard refuse paths in them."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence

FOLDERS = ("private", ".secrets")
_NAMES = "|".join(re.escape(f) for f in FOLDERS)
# why: macOS's own /private/var and /private/tmp start with a slash, so they do not match.
_RELATIVE = re.compile(r"(?:^|[\s'\"=(,:])(?:\.{1,2}/)*(?:" + _NAMES + r")(?:/|$)")
_WORKTREE = re.compile(r"/\.claude/worktrees/[^/\s'\"]+/(?:" + _NAMES + r")(?=/|$|[\s'\")\];,])")

RULE_WHY = (
    "The gitignored folders private/ and .secrets hold the owner's logins, hosts and keys; "
    "agents do not read or write them."
)
RULE_DO = (
    "ask the owner for the value you need; running a program kept there (private/api-jobs/claude-api-job) "
    "or a deploy script that reads its own config still works"
)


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


# why: the program word may sit in a private folder; running it is allowed (owner, 2026-12-15)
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
