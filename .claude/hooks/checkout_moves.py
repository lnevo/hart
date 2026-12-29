"""main_guard.py's main-checkout rule: where each command of a line runs, and what moves HEAD off main there."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Collection, Mapping, Sequence

import acts
import land_words
import shell_parse
from hook_git import git
from shell_parse import SimpleCommand

UNSHOWN = re.compile(r"[$`{}*?\[]")
CD_OPTION = re.compile(r"-[LPe@]+")
Cd = tuple[tuple[str, ...], int, str | None]
Call = tuple[str | None, str, list[str]] | None
NEW_BRANCH = {"checkout": "bB", "switch": "cC"}
MOVES = ("cd", "pushd", "popd")
COMPOUND = ("for", "while", "until", "if", "{")
TEMP = "/tmp/mktemp.XXXXXX"
MKTEMP = re.compile(r"\$\(\s*mktemp\b([^()]*)\)")
MKTEMP_AT = re.compile(r"\$\(\s*cd \"?([^\s\"$]+)\"? && pwd(?: -P)?\s*\)")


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
    if head == "cd" and dest == "-":
        return "-"
    return None if dest.startswith(("-", "+")) or UNSHOWN.search(dest) else os.path.expanduser(dest)


# why: a cd surely moves a later part when `&&` alone leads from it there, or when it is no part of a pipe or an `if`
# why: and its folder is there; any other cd may fail or not run, so the shell may still be where it was
def surely(parts: Sequence[tuple[str, str]], cd: int, at: int, there: bool) -> bool:
    if not 0 <= cd < at or parts[cd][0] not in ("", ";", "&&"):
        return False
    joins = {join for join, _ in parts[cd + 1 : at + 1]}
    alone = parts[cd][1] in MOVES and parts[cd + 1][0] not in ("|", "|&", "&")
    # why: `cd x && for ...; do git ...; done`: the loop's body runs only after the cd did
    body = parts[cd + 1][0] == "&&" and parts[cd + 1][1] in COMPOUND
    body = body and not any(head in shell_parse.CLOSERS for _, head in parts[cd + 1 : at + 1])
    return joins == {"&&"} or body or (alone and there)


# why: a cd in a subshell or substitution that ended does not move later commands; one in text read again may (eval)
def places(
    start: str, cds: Sequence[Cd], cmd: SimpleCommand, parts: Sequence[tuple[str, str]], made: Collection[str] = ()
) -> set[str | None]:
    found: set[str | None] = {start}
    before: set[str | None] = {None}
    for at, part, dest in cds:
        same = next((i for i, (a, b) in enumerate(zip(at, cmd.scope)) if a != b), min(len(at), len(cmd.scope)))
        if same < len(at) and not at[same].startswith("-"):
            continue
        moved = (
            before
            if dest == "-"
            else {
                None if dest is None or (p is None and not os.path.isabs(dest)) else os.path.join(p or "", dest)
                for p in found
            }
        )
        # why: a full path is where the line means to go, there or not
        full = os.path.isabs(dest or "")
        there = full or all(p is None or os.path.isdir(p) or under(p, made) for p in moved)
        before, found = found, moved if surely(parts, part, cmd.part, there) else found | moved
    return found


def under(path: str, folders: Collection[str]) -> bool:
    path = os.path.normpath(path)
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in folders)


def shown(words: Sequence[str], values: Mapping[str, Sequence[str]], cloned: Collection[str]) -> list[str]:
    # why: a word the line gives one value reads as that value, and a new folder (mktemp, git clone's target) is a new one
    out = []
    for word in words:
        read = land_words.readings(word, values)
        text = MKTEMP.sub(new_folder, read[0]) if len(read) == 1 else word
        text = MKTEMP_AT.sub(lambda m: m[1], text).replace("$$", "0")
        out.append(next((TEMP + text[len(c) :] for c in cloned if UNSHOWN.search(c) and under(text, [c])), text))
    return out


def new_folder(found: re.Match[str]) -> str:
    named = [w.strip("\"'") for w in found[1].split() if not w.startswith("-")]
    text = re.sub(r"^\$\{?TMPDIR\}?", TEMP, named[0]) if named and "-t" not in found[1].split() else TEMP
    return text if os.path.isabs(text) and "$" not in text else found[0]


def makes(words: Sequence[str]) -> list[str]:
    # why: the folders a command makes: mkdir x, git init x, git clone url x, git worktree add x, make wt TOPIC=x
    head, rest = shell_parse.base(words[0]), [w for w in words[1:] if not w.startswith("-")]
    if head == "make" and "wt" in rest:
        return [".claude/worktrees/" + w.removeprefix("TOPIC=") for w in rest if w.startswith("TOPIC=")]
    made = head == "mkdir" or (head == "git" and {"init", "clone", "worktree"} & set(rest))
    return rest if made else []


def placed(command: str, cwd: str) -> list[tuple[list[str], set[str | None]]]:
    commands, rough = acts.parse(command)
    values = land_words.assigned(commands)
    out: list[tuple[list[str], set[str | None]]] = []
    cds: list[Cd] = []
    parts: list[tuple[str, str]] = []
    made = {TEMP, *(m for v in values.values() for m in shown(v, values, ()) if "XX" in m)}
    cloned: set[str] = set()
    for cmd in commands:
        words = shown(shell_parse.operands(list(cmd.words))[0], values, cloned)
        head = shell_parse.base(words[0]) if words else ""
        if head in MOVES and not shell_parse.apart(cmd):
            if not cds and not rough:
                split = shell_parse._Scanner(command).scan()[0]
                parts = [(re.sub(r"[()\s]", "", p.before), p.words[0] if p.words else "") for p in split]
            cds.append((cmd.scope, cmd.part, cd_dest(words)))
        elif words and (new := makes(words)):
            wheres = places(cwd, cds, cmd, parts, made)
            made |= {os.path.normpath(os.path.join(p, w)) for p in wheres if p for w in new if not UNSHOWN.search(w)}
            cloned |= set(new[-1:]) if "clone" in new else set()
        if head in ("git", "gh"):
            out.append((words, places(cwd, cds, cmd, parts, made)))
    return out


def in_repo(where: str | None, folder: str, root: str, common_dir: Callable[[str], str]) -> bool:
    # why: a folder the text does not show may be this repo's, so it counts as inside
    if UNSHOWN.search(folder) or (where is None and not os.path.isabs(folder)):
        return True
    path = os.path.realpath(os.path.join(where or "", folder))
    return not root or under(path, [os.path.realpath(root)]) or common_dir(path) == common_dir(root)


def left_branch(commands: Sequence[SimpleCommand], cwd: str, git_call: Callable[[Sequence[str]], Call]) -> list[bool]:
    left: set[str] = set()
    cds: list[tuple[tuple[str, ...], list[str]]] = []
    out: list[bool] = []
    for cmd in commands:
        place, where, call = cwd, "", git_call(cmd.words)
        for scope, cd in cds:
            place = os.path.join(place, cd_dest(cd) or " ".join(cd)) if cmd.scope[: len(scope)] == scope else place
        if cmd.words and shell_parse.base(cmd.words[0]) in MOVES and not shell_parse.apart(cmd):
            cds.append((cmd.scope, shell_parse.operands(list(cmd.words))[0]))
        if call and (call[1] == "push" or call[1] in NEW_BRANCH):
            where = checkout_of(os.path.join(place, call[0] or "."), cmd, len(call[2]) + 1)
            made = any(a[:1] == "-" and a[1:] in tuple(NEW_BRANCH.get(call[1], "")) for a in call[2])
            if made and not cmd.elsewhere:
                left.add(where)
        out.append(where in left)
    return out


def checkout_of(place: str, cmd: SimpleCommand, after: int) -> str:
    named = re.findall(r"(?<!\S)--git-dir[= ](\S+)", " ".join(cmd.words[1:-after]))
    named = named[-1:] or [v for k, v in cmd.assigned.items() if k == "GIT_DIR"]
    given = [f"--git-dir={v}" for v in named]
    return git(place, *given, "rev-parse", "--absolute-git-dir") or os.path.normpath(place) + "".join(given)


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
    call: Call,
    at: tuple[str, Callable[[str], str]],
) -> tuple[str, str]:
    # why: a folder the text does not show may be the main checkout
    project, main_of = at
    if not call:
        return ("a gh pr checkout", where or main_of(project)) if gh_pr_checkout(words) else ("", "")
    folder, sub, args = call[0] or "", call[1], call[2]
    if sub != "commit" and sub not in NEW_BRANCH:
        return "", ""
    shown = not UNSHOWN.search(folder) and (where is not None or os.path.isabs(folder))
    target = os.path.join(where or "", folder) if shown else main_of(project)
    return "a commit" if sub == "commit" else switch_problem(target, sub, args) or "", target
