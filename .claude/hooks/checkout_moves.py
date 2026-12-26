"""main_guard.py's main-checkout rule: where each command of a line runs, and what moves HEAD off main there."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence

import shell_parse
from hook_git import git
from shell_parse import SimpleCommand

UNSHOWN = re.compile(r"[$`{}*?\[]")
CD_OPTION = re.compile(r"-[LPe@]+")
NEW_BRANCH = {"checkout": "bB", "switch": "cC"}


# why: the shell drops a comment, shell_parse keeps it as words
def uncommented(words: Sequence[str]) -> list[str]:
    return list(words[: next((i for i, w in enumerate(words) if w.startswith("#")), len(words))])


# why: None is a directory the text does not show (`cd -`, a variable, the pushd stack); it may be the main checkout
def cd_dest(words: Sequence[str]) -> str | None:
    head, args = shell_parse.base(words[0]), uncommented(words[1:])
    while args and CD_OPTION.fullmatch(args[0]):
        args.pop(0)
    args = args[1:] if args[:1] == ["--"] else args
    if head == "popd" or len(args) > 1 or (head == "pushd" and not args):
        return None
    dest = args[0] if args else "~"
    return None if dest.startswith(("-", "+")) or UNSHOWN.search(dest) else os.path.expanduser(dest)


# why: a cd in a subshell or substitution that ended does not move later commands; one in text read again may (eval)
def places(
    start: str, cds: Sequence[tuple[tuple[str, ...], str | None, bool]], scope: tuple[str, ...]
) -> set[str | None]:
    found: set[str | None] = {start}
    for at, dest, made in cds:
        same = next((i for i, (a, b) in enumerate(zip(at, scope)) if a != b), min(len(at), len(scope)))
        if same < len(at) and not at[same].startswith("-"):
            continue
        moved = {
            None if dest is None or (p is None and not os.path.isabs(dest)) else os.path.join(p or "", dest)
            for p in found
        }
        # why: a cd to a folder that is not there may fail, and `;` then runs the rest where the shell was; one an
        # why: earlier command of the line names (git clone, mkdir) is there by then
        sure = same == len(at) and (made or all(p is None or os.path.isdir(p) for p in moved))
        found = moved if sure else found | moved
    return found


def placed(commands: Sequence[SimpleCommand], cwd: str) -> list[tuple[list[str], set[str | None]]]:
    out, cds, named = [], [], set()
    for cmd in commands:
        words = shell_parse.operands(list(cmd.words))[0]
        head = shell_parse.base(words[0]) if words else ""
        if head in ("cd", "pushd", "popd"):
            cds.append((cmd.scope, cd_dest(words), not named.isdisjoint(words[1:])))
            continue
        if head in ("git", "gh"):
            out.append((words, places(cwd, cds, cmd.scope)))
        named.update(w for w in words[1:] if not w.startswith("-"))
    return out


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
def switch_problem(target: str, sub: str, args: Sequence[str]) -> str | None:
    kept = uncommented(args)
    comment, after = list(args[len(kept) :]), []
    if "--" in kept:
        at = kept.index("--")
        kept, after = kept[:at], kept[at + 1 :]
        # why: `<ref> --` with no path after it moves HEAD like `<ref>` alone; with paths it restores them
        if sub == "checkout" and after:
            return None
    if found := new_head(sub, kept):
        return found
    if sub == "checkout" and any(a.startswith("--pathspec-from-file") for a in kept):
        return None
    # why: git switch has no paths, so what follows its `--` is the branch; a quoted `#name` reads as a comment here
    names = [a for a in kept if a == "-" or not a.startswith("-")] + after or comment[:1]
    if not names or names == ["main"]:
        return None
    if sub == "checkout" and names[0] != "-" and restores_files(target, names):
        return None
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


def problem(
    where: str | None,
    words: Sequence[str],
    call: tuple[str | None, str, list[str]] | None,
    at: tuple[str, Callable[[str], str]],
) -> tuple[str, str]:
    # why: a folder the text does not show may be the main checkout; a commit there is judged by the shell's cwd
    cwd, main_of = at
    if not call:
        return ("a gh pr checkout", where or main_of(cwd)) if gh_pr_checkout(words) else ("", "")
    folder, sub, args = call[0] or "", call[1], call[2]
    hidden = bool(UNSHOWN.search(folder))
    if sub == "commit":
        return "a commit", os.path.join(where or cwd, "" if hidden else folder)
    if sub not in NEW_BRANCH:
        return "", ""
    target = main_of(cwd) if hidden or where is None else os.path.join(where, folder)
    return switch_problem(target, sub, args) or "", target
