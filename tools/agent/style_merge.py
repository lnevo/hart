#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit")
import check_ruff  # noqa: E402

USAGE = "merge origin/main into this worktree's branch across style(ruff) commits, run in the worktree"
PREFIX = "style(ruff): "
FIXED_MESSAGE = PREFIX + "fix and format this branch's files as the style commit {sha} does"
MAIN_MESSAGE = PREFIX + "fix and format what the merge of {ref} brought in"
TEMP_CONFIG = ".style-merge-ruff.toml"
Commit = Callable[[Sequence[str], str], None]


class StyleMergeError(Exception):
    pass


def git(repo: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if not check:
        return "yes" if done.returncode == 0 else ""
    if done.returncode != 0:
        raise StyleMergeError(
            f"git {' '.join(args)} failed ({done.returncode}):\n{(done.stdout + done.stderr).strip()}"
        )
    return done.stdout.strip()


def paths(repo: Path, *args: str) -> list[str]:
    return [p for p in git(repo, *args, "-z").split("\0") if p]


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=repo).returncode == 0


def style_commits(repo: Path, since: str, until: str) -> list[str]:
    out = git(repo, "log", "--no-merges", "--reverse", "--format=%H %s", f"{since}..{until}")
    return [
        line.split(" ", 1)[0]
        for line in out.splitlines()
        if line.split(" ", 1)[1:] and line.split(" ", 1)[1].startswith(PREFIX)
    ]


def plain_commit(repo: Path) -> Commit:
    def commit(files: Sequence[str], message: str) -> None:
        git(repo, "add", "--", *files)
        git(repo, "commit", "-q", "-m", message)

    return commit


def fix_files(repo: Path, files: Sequence[str], config_from: str | None = None) -> list[str]:
    names = [f for f in dict.fromkeys(files) if f.endswith(".py") and (repo / f).is_file()]
    if not names:
        return []
    config = None
    if config_from:
        config = repo / TEMP_CONFIG
        config.write_text(git(repo, "show", f"{config_from}:{check_ruff.CONFIG}") + "\n", encoding="utf-8")
    try:
        check_ruff.fix(repo, [str(repo / f) for f in names], config=config)
    finally:
        if config:
            config.unlink()
    return [f for f in names if git(repo, "status", "--porcelain", "--", f)]


def merge_rev(repo: Path, rev: str, *options: str) -> list[str]:
    done = subprocess.run(["git", "merge", "--no-edit", *options, rev], cwd=repo, capture_output=True, text=True)
    if done.returncode == 0:
        return []
    conflicts = paths(repo, "diff", "--name-only", "--diff-filter=U")
    if not conflicts:
        abort(repo)
        raise StyleMergeError(f"merging {rev} failed:\n{(done.stdout + done.stderr).strip()}")
    return conflicts


def abort(repo: Path) -> None:
    subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)


def stop(repo: Path, rev: str, conflicts: Sequence[str]) -> StyleMergeError:
    abort(repo)
    return StyleMergeError(f"merging {rev} failed and was aborted; conflicts in: {' '.join(conflicts)}")


def cross(repo: Path, ref: str, say: Callable[[str], None], commit: Commit) -> None:
    for sha in style_commits(repo, git(repo, "merge-base", "HEAD", ref), ref):
        if is_ancestor(repo, sha, "HEAD"):
            continue
        before = f"{sha}^"
        if not is_ancestor(repo, before, "HEAD"):
            say(
                f"style merge: merging {git(repo, 'rev-parse', '--short', before)}, the commit before style commit "
                f"{sha[:10]}"
            )
            conflicts = merge_rev(repo, before)
            if conflicts:
                raise stop(repo, before, conflicts)
        mine = paths(repo, "diff", "--name-only", "--diff-filter=AMR", before, "HEAD")
        fixed = fix_files(repo, mine, config_from=sha)
        if fixed:
            commit(fixed, FIXED_MESSAGE.format(sha=sha[:10]))
        say(f"style merge: merging style commit {sha[:10]} with -X ours ({len(fixed)} file(s) of this branch fixed)")
        conflicts = merge_rev(repo, sha, "-X", "ours")
        if conflicts:
            raise stop(repo, sha, conflicts)


def merge(
    repo: Path,
    ref: str = "origin/main",
    say: Callable[[str], None] = print,
    commit: Commit | None = None,
    fail: type[Exception] = StyleMergeError,
) -> None:
    try:
        merge_across(repo, ref, say, commit or plain_commit(repo))
    except (StyleMergeError, check_ruff.RuffSetupError, check_ruff.RuffError) as err:
        if git(repo, "rev-parse", "-q", "--verify", "--no-revs", "MERGE_HEAD", check=False):
            abort(repo)
        raise fail(str(err)) from err


def merge_across(repo: Path, ref: str, say: Callable[[str], None], commit: Commit) -> None:
    cross(repo, ref, say, commit)
    base = git(repo, "merge-base", "HEAD", ref)
    own = set(style_commits(repo, ref, "HEAD"))
    theirs = paths(repo, "diff", "--name-only", "--diff-filter=AMR", base, ref)
    conflicts = merge_rev(repo, ref)
    if conflicts:
        others = [
            f
            for f in conflicts
            if not own
            or not f.endswith(".py")
            or set(git(repo, "log", "--no-merges", "--format=%H", f"{base}..HEAD", "--", f).split()) - own
        ]
        if others:
            raise stop(repo, ref, others)
        say(f"style merge: {len(conflicts)} file(s) only this branch's style commits changed take {ref}'s text, fixed")
        git(repo, "checkout", "--theirs", "--", *conflicts)
        fix_files(repo, conflicts)
        git(repo, "add", "--", *conflicts)
        git(repo, "commit", "-q", "--no-edit")
    if own:
        fixed = fix_files(repo, theirs)
        if fixed:
            commit(fixed, MAIN_MESSAGE.format(ref=ref))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=USAGE)
    ap.add_argument("--ref", default="origin/main", help="what to merge (default origin/main; fetch it first)")
    args = ap.parse_args(argv)
    repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))
    try:
        merge(repo, args.ref)
    except (StyleMergeError, check_ruff.RuffSetupError, check_ruff.RuffError) as err:
        print(f"style_merge: {err}", file=sys.stderr)
        return 1
    print(f"style_merge: merged {args.ref}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
