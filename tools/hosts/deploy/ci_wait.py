#!/usr/bin/env python3
"""Wait for main's push run before a deploy: owner decision D1214-1fbf (docs/hosts/DEPLOY.md, G0c)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import ci_pass
import site_wait

NOT_BLOCKING = ci_pass.NOT_BLOCKING
STOP = ci_pass.MAIN_RED
WAIT_MINUTES = 30
POLL_SECONDS = 5
JOB = "check"
NO_RUN_SECONDS = 90
SAY_EVERY = 120


@dataclass(frozen=True)
class Clock:
    now: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class Limits:
    wait: float = WAIT_MINUTES * 60
    poll: float = POLL_SECONDS
    no_run: float = NO_RUN_SECONDS


def say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def wait_for_main(
    sha: str, root: Path, gh: ci_pass.Gh, limits: Limits = Limits(), clock: Clock = Clock()
) -> tuple[bool, str]:
    short = sha[:12]
    try:
        slug = ci_pass.repo_slug(root)
    except ci_pass.CiPassError as e:
        return False, f"main red check: could not ask GitHub ({e}); {NOT_BLOCKING}"
    start = clock.now()
    said: float = -SAY_EVERY
    while True:
        try:
            run = ci_pass.newest_run(slug, sha, gh)
        except ci_pass.NoPass:
            run = None
        except ci_pass.CiPassError as e:
            return False, f"main red check: could not ask GitHub ({e}); {NOT_BLOCKING}"
        waited = clock.now() - start
        job = None if run is None else ci_pass.finished_job(slug, run, JOB, gh)
        if job is not None or (run is not None and run.status == "completed"):
            red, line = ci_pass.run_verdict(slug, sha, job or run, f"the {JOB} job of " if job else "")
            if waited >= 1:
                what = f"the {JOB} job of main's" if job else "main's"
                say(f"main red check: {what} push run for {short} finished after {round(waited)} s of waiting")
            return red, line
        if run is None and waited >= limits.no_run:
            # why: a push the workflow does not run for has no run to wait for; the deploy goes on as before
            return False, (
                f"main red check: no push run of check.yml on main for {short} after {round(waited)} s; {NOT_BLOCKING}"
            )
        if run is not None and waited >= limits.wait:
            return True, (
                f"STOP: main's push run of {ci_pass.WORKFLOW} for {short} is still {run.status} after "
                f"{round(waited / 60)} min ({ci_pass.run_url(slug, run)}). Nothing was sent to any host. Deploy "
                "again once it finishes (HART_CI_WAIT_MINUTES=<n> waits longer)."
            )
        if waited - said >= SAY_EVERY:
            said = waited
            what = f"is {run.status} ({ci_pass.run_url(slug, run)})" if run is not None else "has not started yet"
            say(
                f"main red check: waiting for main's push run for {short}: it {what}; "
                f"{round(waited)} s so far, up to {round(limits.wait / 60)} min"
            )
        clock.sleep(max(0.0, min(limits.poll, (limits.no_run if run is None else limits.wait) - waited)))


def last_deploy(manifest: Path) -> str | None:
    try:
        commit = json.loads(manifest.read_text(encoding="utf-8"))["deploy"]["commit"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return commit if isinstance(commit, str) and ci_pass.SHA.fullmatch(commit) else None


def changes_since(root: Path, base: str, sha: str) -> tuple[list[site_wait.Change], frozenset[str]]:
    out = ci_pass.git(root, "diff", "--name-status", "--no-renames", "-z", base, sha, "--")
    fields = out.split("\0")
    changes = [
        site_wait.Change(path, added=status == "A") for status, path in zip(fields[0::2], fields[1::2]) if status
    ]
    tracked = ci_pass.git(root, "ls-tree", "-r", "--name-only", "-z", base, "--", "www").split("\0")
    # why: a folder is an existing feed's only if it already held a feed file; an index.html alone does not count
    pats = site_wait.Patterns.read()
    return changes, frozenset(str(Path(p).parent) for p in tracked if p and pats.has("feed", Path(p).name))


def site_needs_wait(root: Path, sha: str, manifest: Path) -> tuple[bool, str]:
    base = last_deploy(manifest)
    if base is None:
        return True, f"no last deploy's commit in {manifest}"
    try:
        changes, old_dirs = changes_since(root, base, sha)
    except ci_pass.CiPassError as e:
        return True, f"the changes since the last deploy ({base[:12]}) cannot be read: {e}"
    found = site_wait.reasons(changes, old_dirs)
    if not found:
        return False, f"none of the {len(changes)} path(s) changed since the last deploy ({base[:12]}) needs it"
    listed = "; ".join(f"{path} ({k})" for path, k in found[:5])
    more = f"; and {len(found) - 5} more" if len(found) > 5 else ""
    return True, f"{len(found)} path(s) changed since the last deploy ({base[:12]}) need it: {listed}{more}"


def env_seconds(name: str, default: float, scale: float) -> float:
    try:
        value = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return value * scale if value >= 0 else default


def limits_from_env() -> Limits:
    return Limits(
        wait=env_seconds("HART_CI_WAIT_MINUTES", WAIT_MINUTES * 60, 60),
        poll=env_seconds("HART_CI_POLL_SECONDS", POLL_SECONDS, 1),
        no_run=env_seconds("HART_CI_NO_RUN_SECONDS", NO_RUN_SECONDS, 1),
    )


def verdict(a: argparse.Namespace, root: Path, gh: ci_pass.Gh, clock: Clock) -> int:
    if not ci_pass.SHA.fullmatch(a.commit):
        print(f"main red check: --commit must be a full 40-character commit sha, not {a.commit!r}; {NOT_BLOCKING}")
        return 0
    if a.site is not None:
        wait, why = site_needs_wait(root, a.commit, Path(a.site))
        say(f"site wait: {'waiting for' if wait else 'not waiting for'} main's push run: {why}")
        if not wait:
            return ci_pass.main_red_verdict(a.commit, root, gh)
    red, line = wait_for_main(a.commit, root, gh, limits_from_env(), clock)
    print(line)
    return STOP if red else 0


def main(
    argv: list[str] | None = None, root: Path = ci_pass.ROOT, gh: ci_pass.Gh = ci_pass.run_gh, clock: Clock = Clock()
) -> int:
    ap = argparse.ArgumentParser(prog="ci_wait.py", allow_abbrev=False, description=__doc__)
    ap.add_argument("--commit", required=True, help="the 40-character commit the deploy ships")
    ap.add_argument(
        "--site",
        metavar="MANIFEST",
        help="the website deploy's record: wait only for the changes site_wait.py lists since its commit",
    )
    try:
        a = ap.parse_args(sys.argv[1:] if argv is None else argv)
        return verdict(a, root, gh, clock)
    except SystemExit as e:
        print(f"main red check: a bad call or help only (exit {e.code}); {NOT_BLOCKING}")
        return 0
    except ci_pass.BUGS as e:
        print(f"main red check: the wait failed: {type(e).__name__}: {e}; {NOT_BLOCKING}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
