#!/usr/bin/env python3
"""Whether main is red for the commit a deploy ships (docs/hosts/DEPLOY.md, G0c).

ci_pass.py --main-red --commit SHA
                            the gate's G0c before any ssh, and the site deploy before it builds: exit 4 and print
                            a STOP line naming the run when the newest push run of check.yml on main for SHA
                            finished with an ending in RED (main is red: fix forward or revert first).
                            Exit 0 and print a "main red check:" line saying why not in every other case (the run
                            passed, is still running, ended another way, there is no run yet, GitHub could not be
                            asked, a bad call or --commit, or a failure of this script): none of them blocks a
                            deploy
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass, replace
from pathlib import Path
from subprocess import SubprocessError
from typing import NoReturn

# why: the checkout this script sits in; a copy in another repo checks that repo, and hartlib may not be beside it
ROOT = next((p for p in Path(__file__).resolve().parents if (p / ".git").exists()), Path(__file__).resolve().parent)
WORKFLOW = ".github/workflows/check.yml"
SHA = re.compile(r"[0-9a-f]{40}")
GITHUB_URL = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?"
)
GH_TIMEOUT = 30
# The conclusions of a finished push run that make main red: a deploy of that commit stops (--main-red, exit 4).
# why: RED of factory/status/merge_stops.py, which stops merges; a copy, as this script runs without the factory
RED = ("failure", "cancelled", "timed_out", "startup_failure", "action_required")
MAIN_RED = 4
# Ends the --main-red line for every case that does not stop a deploy (a run still going, no run yet, GitHub not
# answering, a failure of this script); the deploy scripts' tests import it.
NOT_BLOCKING = "not blocking"
# why: every way this script's own code fails on an odd answer; a handler reports it and the gate goes on
BUGS = (
    ArithmeticError,
    AssertionError,
    AttributeError,
    BufferError,
    EOFError,
    ImportError,
    LookupError,
    NameError,
    OSError,
    RuntimeError,
    SubprocessError,
    SyntaxError,
    TypeError,
    ValueError,
)


class CiPassError(Exception):
    """Why main's run is not known."""


class NoPass(CiPassError):
    """GitHub has no push run of check.yml on main for this commit."""


class Unreadable(CiPassError):
    """CI's record could not be read (gh, the network, an answer of another shape)."""


Gh = Callable[[list[str], int], str]


def git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=GH_TIMEOUT)
    except (OSError, SubprocessError, UnicodeDecodeError) as e:
        raise Unreadable(f"git {args[0]} could not run: {e}") from e
    if done.returncode != 0:
        tail = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise Unreadable(f"git {' '.join(args)} failed (exit {done.returncode}): {tail}")
    return done.stdout


def run_gh(args: list[str], timeout: int) -> str:
    """gh's output, or Unreadable naming what failed. No prompt: the gate runs unattended."""
    env = dict(os.environ, GH_PROMPT_DISABLED="1")
    try:
        done = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as e:
        raise Unreadable("gh (the GitHub CLI) is not installed") from e
    except subprocess.TimeoutExpired as e:
        raise Unreadable(f"gh {' '.join(args[:2])} took over {timeout} s") from e
    except OSError as e:
        raise Unreadable(f"gh could not run: {e}") from e
    except UnicodeDecodeError as e:
        raise Unreadable(f"gh {' '.join(args[:2])} answered with bytes that are not UTF-8: {e}") from e
    if done.returncode != 0:
        tail = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise Unreadable(f"gh {' '.join(args[:2])} failed (exit {done.returncode}): {tail}")
    return done.stdout


def repo_slug(root: Path) -> str:
    """owner/name of origin on GitHub; HART_CI_REPO names it instead (the tests, whose origin is a local folder)."""
    override = os.environ.get("HART_CI_REPO", "")
    if override:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", override):
            raise Unreadable(f"HART_CI_REPO is not owner/name ({override!r})")
        return override
    url = git(root, "remote", "get-url", "origin").strip()
    m = GITHUB_URL.fullmatch(url)
    if not m:
        raise Unreadable(f"origin is not a GitHub repository ({url!r})")
    return f"{m.group(1)}/{m.group(2)}"


Json = dict[str, object]


def _json(text: str, what: str) -> Json:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Unreadable(f"{what} is not JSON: {e}") from e
    if not isinstance(data, dict):
        raise Unreadable(f"{what} is not a JSON object")
    return data


def _int(obj: Json, key: str, what: str) -> int:
    value = obj.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise Unreadable(f"{what} has no int {key!r}")
    return value


def _str(obj: Json, key: str, what: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str):
        raise Unreadable(f"{what} has no str {key!r}")
    return value


def _str_or_none(obj: Json, key: str, what: str) -> str | None:
    """A field GitHub sends as a string or null (a conclusion before the run ends); missing counts as null."""
    value = obj.get(key)
    if value is not None and not isinstance(value, str):
        raise Unreadable(f"{what} has {key!r} {value!r}, not a string or null")
    return value


def _url_or_none(obj: Json, key: str) -> str | None:
    """A link field: only a string counts, anything else is no link (the caller then builds one), never an error."""
    value = obj.get(key)
    return value if isinstance(value, str) else None


def _list(obj: Json, key: str, what: str) -> list[object]:
    value = obj.get(key)
    if not isinstance(value, list):
        raise Unreadable(f"{what} has no list {key!r}")
    return value


def _objects(entries: list[object], what: str) -> list[Json]:
    """`entries`, every one a JSON object."""
    objects = [entry for entry in entries if isinstance(entry, dict)]
    if len(objects) != len(entries):
        raise Unreadable(f"{what} hold an entry that is not an object")
    return objects


@dataclass(frozen=True)
class WorkflowRun:
    """A run of a workflow, as GitHub's workflow runs list gives it."""

    id: int
    run_number: int
    status: str
    conclusion: str | None
    html_url: str | None

    @classmethod
    def parse(cls, obj: Json) -> WorkflowRun:
        what = "a check.yml run"
        return cls(
            run_number=_int(obj, "run_number", what),
            status=_str(obj, "status", what),
            id=_int(obj, "id", what),
            conclusion=_str_or_none(obj, "conclusion", what),
            html_url=_url_or_none(obj, "html_url"),
        )


def _get(gh: Gh, path: str, *fields: str) -> str:
    return gh(["api", "-X", "GET", path, *(arg for field in fields for arg in ("-f", field))], GH_TIMEOUT)


def newest_run(slug: str, sha: str, gh: Gh) -> WorkflowRun:
    """The newest push run of check.yml on main for `sha`; NoPass when GitHub has none. Only the newest matching run is
    read as a record: an older run's other fields never decide, so they cannot turn a red main into "unreadable"."""
    what = "the check.yml runs"
    runs_path = f"repos/{slug}/actions/workflows/check.yml/runs"
    data = _json(_get(gh, runs_path, f"head_sha={sha}", "event=push", "branch=main", "per_page=100"), what)
    listed = _list(data, "workflow_runs", what)
    total = _int(data, "total_count", what)
    if total > len(listed):
        raise Unreadable(f"{total} check.yml runs for {sha[:12]}, more than one page")
    mine = [
        run
        for run in _objects(listed, what)
        if (run.get("head_sha"), run.get("event"), run.get("head_branch"), run.get("path"))
        == (sha, "push", "main", WORKFLOW)
    ]
    if not mine:
        raise NoPass(f"CI has no push run of {WORKFLOW} on main for it (not merged yet, or another commit)")
    return WorkflowRun.parse(max(mine, key=lambda r: _int(r, "run_number", "a check.yml run")))


def finished_job(slug: str, run: WorkflowRun, name: str, gh: Gh) -> WorkflowRun | None:
    """`run` with the ending of its job `name`; None when that job has not finished or cannot be read."""
    what = "the run's jobs"
    try:
        data = _json(_get(gh, f"repos/{slug}/actions/runs/{run.id}/jobs", "filter=latest", "per_page=100"), what)
        mine = [job for job in _objects(_list(data, "jobs", what), what) if job.get("name") == name]
        if len(mine) != 1 or _str(mine[0], "status", what) != "completed":
            return None
        return replace(run, status="completed", conclusion=_str(mine[0], "conclusion", what))
    except CiPassError:
        return None


def run_url(slug: str, run: WorkflowRun) -> str:
    """The run's page on GitHub: its html_url, else the page its id names."""
    if run.html_url is not None and run.html_url.startswith("https://"):
        return run.html_url
    return f"https://github.com/{slug}/actions/runs/{run.id}"


def main_red(sha: str, root: Path = ROOT, gh: Gh = run_gh) -> tuple[bool, str]:
    """Whether main's newest push run of check.yml for `sha` finished red, and the gate's line either way. Only a
    finished run with a conclusion in RED stops the deploy; every other case leaves the gate as it was."""
    try:
        slug = repo_slug(root)
        run = newest_run(slug, sha, gh)
    except NoPass:
        return False, f"main red check: no push run of check.yml on main for {sha[:12]} yet; {NOT_BLOCKING}"
    except CiPassError as e:
        return False, f"main red check: could not ask GitHub ({e}); {NOT_BLOCKING}"
    return run_verdict(slug, sha, run)


def run_verdict(slug: str, sha: str, run: WorkflowRun, part: str = "") -> tuple[bool, str]:
    # why: ci_wait.py reads each poll's run through this, so a wait ends with the same line and stop as one check
    url = run_url(slug, run)
    status, conclusion = run.status, run.conclusion
    if status != "completed":
        return False, (
            f"main red check: main's push run for {sha[:12]} is {status} ({url}); not waiting for it, {NOT_BLOCKING}"
        )
    if conclusion in RED:
        return True, (
            f"STOP: main is red: {part}the push run of {WORKFLOW} on main for {sha[:12]} ended {conclusion} "
            f"({url}). Fix forward or revert first, then deploy the fixed main. Nothing was sent to any "
            "host."
        )
    if conclusion == "success":
        return False, f"main red check: {part}main's push run for {sha[:12]} passed ({url})"
    return False, (
        f"main red check: {part}main's push run for {sha[:12]} ended {conclusion} ({url}), not "
        f"{', '.join(RED)}; {NOT_BLOCKING}"
    )


def main_red_verdict(sha: str, root: Path = ROOT, gh: Gh = run_gh) -> int:
    """Print the --main-red line; MAIN_RED when main is red, else 0, a bad commit and a bug here included."""
    if not SHA.fullmatch(sha):
        print(f"main red check: --commit must be a full 40-character commit sha, not {sha!r}; {NOT_BLOCKING}")
        return 0
    try:
        red, line = main_red(sha, root, gh)
    except BUGS as e:  # a bug here: say so, and the deploy goes on
        print(f"main red check: failed for {sha[:12]}: {type(e).__name__}: {e}; {NOT_BLOCKING}")
        return 0
    print(line)
    return MAIN_RED if red else 0


class BadCall(Exception):
    """Arguments this script does not take (argparse's message)."""


class _Parser(argparse.ArgumentParser):
    """argparse that raises BadCall instead of exiting, so a bad --main-red call still prints the gate's line."""

    def error(self, message: str) -> NoReturn:
        raise BadCall(message)


def parser() -> _Parser:
    ap = _Parser(
        prog="ci_pass.py",
        allow_abbrev=False,
        description="Whether main is red for the commit a deploy ships.",
    )
    ap.add_argument("--commit", required=True, help="the 40-character commit the deploy ships")
    ap.add_argument(
        "--main-red",
        action="store_true",
        help="exit 4 when main's push run for the commit finished red (failure, cancelled, timed_out)",
    )
    return ap


def main(argv: list[str] | None = None, root: Path = ROOT, gh: Gh = run_gh) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--main-red" not in args:
        print("ci_pass.py: --main-red is required", file=sys.stderr)
        return 2
    # --main-red: from here on every way out prints the gate's line, and only a red main exits MAIN_RED
    try:
        with redirect_stdout(sys.stderr):  # --help text goes to stderr: the gate reads stdout as the verdict
            a = parser().parse_args(args)
    except BadCall as e:
        print(f"main red check: a bad call ({e}); {NOT_BLOCKING}")
        return 0
    except SystemExit:  # --help: argparse printed it and asked to exit
        print(f"main red check: help only, no check; {NOT_BLOCKING}")
        return 0
    except BUGS as e:  # a bug before the check's own handler: say so, and the deploy goes on
        print(f"main red check: failed before the check: {type(e).__name__}: {e}; {NOT_BLOCKING}")
        return 0
    return main_red_verdict(a.commit, root, gh)


if __name__ == "__main__":
    sys.exit(main())
