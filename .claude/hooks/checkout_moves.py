"""main_guard.py's main-checkout rule: what commits there or moves HEAD off main."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence

from hook_git import git

NEW_BRANCH = {"checkout": "bB", "switch": "cC"}


def new_head(sub: str, args: Sequence[str]) -> str:
    # why: git takes a value attached to its option too: -cnew, -bfix/x, --create=new
    clusters = "".join(m[1] for a in args if (m := re.match(r"-([A-Za-z]+)", a)))
    if {"--create", "--force-create", "--orphan"} & {a.split("=")[0] for a in args} or set(clusters) & set(
        NEW_BRANCH[sub]
    ):
        return "a new branch"
    if "--detach" in args or "d" in clusters:
        return "a detached HEAD"
    return ""


# why: main itself passes, and so does restoring files: paths after `--`, `<tree-ish> <path>...`, or one name that is
# why: an existing path and no commit; anything else is a branch, commit or revision
def switch_problem(target: str, sub: str, args: Sequence[str]) -> str:
    at = args.index("--") if "--" in args else len(args)
    kept, after = list(args[:at]), list(args[at + 1 :])
    if sub == "checkout" and (after or any(a.startswith("--pathspec-from-file") for a in kept)):
        return ""
    if found := new_head(sub, kept):
        return found
    # why: git switch has no paths, so what follows its `--` is the branch
    names = [a for a in kept if a == "-" or not a.startswith("-")] + after
    if not names or names == ["main"]:
        return ""
    if sub == "checkout" and names[0] != "-" and restores_files(target, names):
        return ""
    return f"a {sub} to {names[0]}"


def restores_files(target: str, names: Sequence[str]) -> bool:
    if len(names) > 1:
        return True
    commit = git(target, "rev-parse", "--verify", "--quiet", names[0] + "^{commit}")
    return os.path.exists(os.path.join(target, names[0])) and not commit


def gh_pr_checkout(words: Sequence[str]) -> bool:
    plain = [w for w in words[1:] if not w.startswith("-")]
    return any(plain[i : i + 2] in (["pr", "checkout"], ["pr", "co"]) for i in range(len(plain)))


def own_clone() -> bool:
    # why: a cloud session (Claude Code sets CLAUDE_CODE_REMOTE=true) works in a clone of its own, on its branch
    return os.environ.get("CLAUDE_CODE_REMOTE", "").strip().lower() == "true"
