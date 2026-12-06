from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

ENV = "CHECK_BASE"
MAIN = "origin/main"
TIMEOUT = 120


class BaseError(Exception):
    pass


def _git(root: Path, *args: str, data: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as err:
        raise BaseError(f"git {args[0]} could not run: {err}") from err


def resolve(root: Path) -> str:
    named = os.environ.get(ENV, "").strip()
    if named:
        done = _git(root, "rev-parse", "--verify", "--quiet", f"{named}^{{commit}}")
        if done.returncode != 0:
            raise BaseError(f"{ENV}={named} is not a commit in this clone")
        return done.stdout.decode().strip()
    done = _git(root, "merge-base", "HEAD", MAIN)
    if done.returncode != 0 or not done.stdout.strip():
        raise BaseError(
            f"no base commit: {ENV} is not set and HEAD has no merge base with {MAIN} "
            f"(fetch {MAIN}, or set {ENV}=<commit>)"
        )
    return done.stdout.decode().strip()


def texts(root: Path, base: str, paths: Iterable[str]) -> dict[str, str | None]:
    names = list(dict.fromkeys(paths))
    if not names:
        return {}
    done = _git(root, "cat-file", "--batch", data="".join(f"{base}:{p}\n" for p in names).encode())
    if done.returncode != 0:
        raise BaseError(f"git cat-file --batch failed: {done.stderr.decode(errors='replace').strip()}")
    out: dict[str, str | None] = {}
    buf, at = done.stdout, 0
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
    done = _git(root, "diff", "-M", "--name-status", "-z", base, "--")
    if done.returncode != 0:
        raise BaseError(f"git diff -M {base[:12]} failed: {done.stderr.decode(errors='replace').strip()}")
    fields = done.stdout.decode("utf-8", "replace").split("\0")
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
    done = _git(root, "diff", "--name-only", "--no-renames", "-z", base, "--", *pathspecs)
    if done.returncode != 0:
        raise BaseError(f"git diff {base[:12]} failed: {done.stderr.decode(errors='replace').strip()}")
    return [p for p in done.stdout.decode("utf-8", "replace").split("\0") if p]


def rises(head: Mapping[str, int], base: Mapping[str, int]) -> dict[str, tuple[int, int]]:
    if sum(head.values()) <= sum(base.values()):
        return {}
    return {k: (base.get(k, 0), n) for k, n in sorted(head.items()) if n > base.get(k, 0)}


def line_count(text: str) -> int:
    return text.count("\n") + (1 if text and not text.endswith("\n") else 0)
