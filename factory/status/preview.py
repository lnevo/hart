#!/usr/bin/env hart-python
"""make status-preview: the status portal from branches merged onto main (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/agent")
import git_cmd

CODE = hartlib.root.REPO_ROOT
REPO = Path(os.environ.get("HART_REPO") or CODE)
PREVIEW_REF = "refs/hart/status-preview"
BUILD = CODE / "factory" / "status" / "build.py"


class PreviewError(Exception):
    pass


def _git_failed(f: git_cmd.GitFailure) -> str | BaseException:
    # why: a hang or a missing git raises as subprocess.run raised it
    return f.cause or f"{f.command}: {(f.stdout + f.stderr).strip()}"


git = functools.partial(git_cmd.git, error=PreviewError, say=_git_failed, timeout=120)


def branch_name(item: str) -> str:
    if re.fullmatch(r"#?[0-9]+", item):
        done = subprocess.run(
            ["gh", "pr", "view", item.lstrip("#"), "--json", "headRefName"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if done.returncode != 0:
            raise PreviewError(f"gh pr view {item}: {(done.stdout + done.stderr).strip()}")
        return str(json.loads(done.stdout)["headRefName"])
    for name in (item, f"agent/claude/{item}"):
        if git("ls-remote", "--heads", "origin", f"refs/heads/{name}", cwd=REPO):
            return name
    raise PreviewError(f"no branch {item} (or agent/claude/{item}) on origin")


def merged_ref(items: list[str]) -> tuple[str, list[str]]:
    names = [branch_name(i) for i in items]
    git("fetch", "-q", "origin", "main", *(f"+refs/heads/{n}:refs/remotes/origin/{n}" for n in names), cwd=REPO)
    with tempfile.TemporaryDirectory(prefix="hart-status-preview-") as scratch:
        return merge_in(Path(scratch) / "tree", names), names


def merge_in(tree: Path, names: list[str]) -> str:
    git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=REPO)
    try:
        for name in names:
            done = subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=status-preview",
                    "-c",
                    "user.email=preview@localhost",
                    "merge",
                    "-q",
                    "--no-edit",
                    "--no-ff",  # why: a branch that holds main would take main's merges off the first-parent line
                    f"origin/{name}",
                ],
                cwd=tree,
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if done.returncode != 0:
                raise PreviewError(f"{name} does not merge cleanly onto origin/main and the branches before it")
        sha = git("rev-parse", "HEAD", cwd=tree)
    finally:
        subprocess.run(
            ["git", "-C", str(REPO), "worktree", "remove", "--force", str(tree)], check=False, capture_output=True
        )
        subprocess.run(["git", "-C", str(REPO), "worktree", "prune"], check=False, capture_output=True)
    git("update-ref", PREVIEW_REF, sha, cwd=REPO)
    return sha


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("branches", nargs="+", help="branch names, agent topics or PR numbers")
    ap.add_argument("--out", type=Path, help="where to build (default: a new temp folder)")
    args = ap.parse_args(argv)
    try:
        sha, names = merged_ref(args.branches)
    except (PreviewError, subprocess.SubprocessError, ValueError, KeyError) as e:
        print(f"status-preview: {e}", file=sys.stderr)
        return 1
    out = (args.out or Path(tempfile.mkdtemp(prefix="hart-status-preview-out-"))).resolve()
    env = {**os.environ, "HART_STATUS_REF": sha, "HART_REPO": str(REPO)}
    rc = subprocess.run([sys.executable, str(BUILD), str(out), "--no-sample"], check=False, env=env).returncode
    if rc != 0:
        print(f"status-preview: the build exited {rc}", file=sys.stderr)
        return rc
    print(f"status-preview: origin/main + {', '.join(names)} ({sha[:12]}) built in {out}")
    print(f"serve it: python3 -m http.server 8790 --bind 127.0.0.1 --directory {out}  (then /work/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
