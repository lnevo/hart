from __future__ import annotations

import functools
import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import git_cmd  # noqa: E402

ENV = "CHECK_BASE"
MAIN = "origin/main"
TIMEOUT = 120


class BaseError(Exception):
    pass


def _said(failed: str) -> git_cmd.Say:
    # why: a git that cannot start or hangs is named by its first word; a non-zero exit by `failed` and git's stderr
    def say(f: git_cmd.GitFailure) -> str:
        return f"git {f.args[0]} could not run: {f.cause}" if f.cause is not None else f"{failed}: {f.stderr.strip()}"

    return say


_GIT = functools.partial(git_cmd.git, error=BaseError, binary=True, timeout=TIMEOUT)


def resolve(root: Path) -> str:
    named = os.environ.get(ENV, "").strip()
    if named:
        out: bytes | None = _GIT(
            "rev-parse",
            "--verify",
            "--quiet",
            f"{named}^{{commit}}",
            cwd=root,
            check=False,
            say=_said("git rev-parse failed"),
        )
        if out is None:
            raise BaseError(f"{ENV}={named} is not a commit in this clone")
        return out.decode().strip()
    out = _GIT("merge-base", "HEAD", MAIN, cwd=root, check=False, say=_said("git merge-base failed"))
    if out is None or not out.strip():
        raise BaseError(
            f"no base commit: {ENV} is not set and HEAD has no merge base with {MAIN} "
            f"(fetch {MAIN}, or set {ENV}=<commit>)"
        )
    return out.decode().strip()


def texts(root: Path, base: str, paths: Iterable[str]) -> dict[str, str | None]:
    names = list(dict.fromkeys(paths))
    if not names:
        return {}
    query = "".join(f"{base}:{p}\n" for p in names).encode()
    buf = _GIT("cat-file", "--batch", cwd=root, data=query, say=_said("git cat-file --batch failed"))
    out: dict[str, str | None] = {}
    at = 0
    for name in names:
        end = buf.index(b"\n", at)
        head = buf[at:end].split()
        at = end + 1
        out[name] = None
        if len(head) == 3:
            size = int(head[2])
            if head[1] == b"blob":
                out[name] = buf[at : at + size].decode("utf-8", "replace")
            at += size + 1
    return out


def sources(root: Path, base: str) -> dict[str, str]:
    listed = _GIT(
        "diff", "-M", "--name-status", "-z", base, "--", cwd=root, say=_said(f"git diff -M {base[:12]} failed")
    )
    fields = listed.decode("utf-8", "replace").split("\0")
    out: dict[str, str] = {}
    at = 0
    while at < len(fields) and fields[at]:
        status = fields[at]
        if status[0] in "RC":
            out[fields[at + 2]] = fields[at + 1]
            at += 3
        else:
            at += 2
    return out


def changed(root: Path, base: str, *pathspecs: str) -> list[str]:
    args = ("diff", "--name-only", "--no-renames", "-z", base, "--", *pathspecs)
    listed = _GIT(*args, cwd=root, say=_said(f"git diff {base[:12]} failed"))
    return [p for p in listed.decode("utf-8", "replace").split("\0") if p]


def rises(head: Mapping[str, int], base: Mapping[str, int]) -> dict[str, tuple[int, int]]:
    if sum(head.values()) <= sum(base.values()):
        return {}
    return {k: (base.get(k, 0), n) for k, n in sorted(head.items()) if n > base.get(k, 0)}


def line_count(text: str) -> int:
    return text.count("\n") + (1 if text and not text.endswith("\n") else 0)
