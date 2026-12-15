#!/usr/bin/env python3
"""Whether CI's full check.sh pass covers the commit a deploy ships, so the gate may skip G4 (build_tables.py --check).

    ci_pass.py --commit SHA     exit 0 and print "skipped G4: CI full pass for <sha> ..." when every point below holds;
                                exit 1 and print "ran G4: <why>" when one does not (the gate then runs G4);
                                exit 2 for a bad call, 3 for a failure of this script itself (the gate runs G4
                                for both)
    ci_pass.py --main-red --commit SHA
                                the gate's G0c before any ssh, and the site deploy before it builds: exit 4 and print
                                a STOP line naming the run when the newest push run of check.yml on main for SHA
                                finished failure, cancelled or timed_out (main is red: fix forward or revert first).
                                Exit 0 and print a "main red check:" line saying why not in every other case (the run
                                passed, is still running, ended another way, there is no run yet, GitHub could not be
                                asked, a bad call or --commit, or a failure of this script): none of them blocks a
                                deploy

The gate (tools/hosts/deploy/gate.sh) asks this only for a real deploy to the Pi or Windows, after check_on_main
(common.sh) has held the commit to origin/main. A skip needs all of these, read in this order; the first that fails
names the reason:

1. the checkout is SHA itself: HEAD is SHA and `git status --porcelain --ignore-submodules=dirty` is empty (the
   deploy ships the working tree, and CI checked the commit, not files beside it). A submodule at another commit
   counts as a change; local edits inside a submodule do not (the deploy ships none of their files, and the schematic
   plugin enters tables.xml by its pinned commit);
2. the commit pins the schematic-maps plugin (a gitlink at external/model-railroad-skills): G4 draws with it;
3. GitHub has a push run of .github/workflows/check.yml on main for SHA, the newest one completed with success;
4. its one job "check" (the required status check, which needs the shards) passed, and so did each of its check.sh
   shards: the jobs "check shard <i>/<n>" (": <label>" may follow), every i from 1 to n present once with one n, each
   with its "Run ./factory/check.sh" step a success. A missing shard, or a run of the shape before the shards (one job "check"
   that ran check.sh itself), is no pass: G4 runs;
5. the shards' logs together show a full run that did what G4 does. G4 is `SCHEMATIC_REQUIRED=1 build_tables.py --check` with the
   plugin at the commit's pin; in CI that is check.sh's "panels-tables" job (the "tables" step of
   factory/pipeline/panels.toml run with its check_args, one job per panels step since ADR-037 stage 6). check.sh runs
   every queued job each time, so each shard's log must show: the check.sh step with CHECK_SHARD <i>/<n> (its own
   shard), SCHEMATIC_REQUIRED 1 and no CHECK_ONLY; its last line "ALL PASSED"; and across the shards one
   "--- panels-tables (Ns)" job heading, not FAILED; in that job's own output (up to its fold's end, the next job's
   heading or the step's last line) "plugin: submodule at <the pin>" (no other plugin line) and
   "ok: jmri/layouts/hart/output/tables.xml current (...)", and no SKIPPED, "skipped" or FAILED. A log of the shape before stage 6 (one "panels" job) has no such heading: G4 runs.

The run's own log is the record of what that check.sh run covered. Anything that cannot be read (no gh, no network,
no login, an unexpected answer) is "CI record unreadable" and G4 runs. A log of another shape than check.sh prints (a
format change) is "no CI pass", never a skip: tools/hosts/tests/fixtures/ci_pass/shard_pass.txt is a real shard's
log of check.sh as it prints today, and the tests keep this check passing on it.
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
from dataclasses import dataclass
from pathlib import Path
from subprocess import SubprocessError
from typing import NoReturn

# why: the checkout this script sits in; a copy in another repo checks that repo, and hartlib may not be beside it
ROOT = next((p for p in Path(__file__).resolve().parents if (p / ".git").exists()), Path(__file__).resolve().parent)
WORKFLOW = ".github/workflows/check.yml"
JOB = "check"
# check.yml's check.sh shards: "check shard <i>/<n>", with ": <label>" when its plan job gave one (the matrix job's name)
SHARD_JOB = re.compile(r"check shard (?P<i>[1-9][0-9]*)/(?P<n>[1-9][0-9]*)(?:: \S.*)?")
CHECK_STEP = "Run ./factory/check.sh"
PLUGIN = "external/model-railroad-skills"
TABLES_JOB = "panels-tables"  # check.sh's job for panels.toml's tables step (manifest_panels.PANEL_JOB_PREFIX)
TABLES_OK = "ok: jmri/layouts/hart/output/tables.xml current ("
# check.sh's heading for a job that finished: "--- <name> (<s>s)", or "--- <name> FAILED (<s>s)"
JOB_HEAD = re.compile(r"--- (?P<name>.+?)(?P<failed> FAILED)? \([^()]*s\)")
# in CI check.sh folds each job's lines: "##[group]<name> (<s>s, passed|failed)", then "##[endgroup]" (factory/check.sh,
# ci_group); a fold is not the next step's group
JOB_FOLD = re.compile(r"##\[group\].+ \([^()]*s, (?:passed|failed)\)")
FOLD_END = "##[endgroup]"
# and wraps each job's log in "::stop-commands::<token>" ... "::<token>::" (job_log), if the log shows them
STOP_COMMANDS = re.compile(r"::stop-commands::(?P<token>\S+)")


def without_command_stops(lines: list[str]) -> list[str]:
    """The lines less each ::stop-commands:: line and the resume line of its token; a fold's end ("##[endgroup]")
    that a job printed itself, between them, is its text and comes back as an empty line."""
    out, resume = [], None
    for line in lines:
        stop = STOP_COMMANDS.fullmatch(line)
        if stop:
            resume = f"::{stop.group('token')}::"
        elif line == resume:
            resume = None
        else:
            out.append("" if resume is not None and line == FOLD_END else line)
    return out


SHA = re.compile(r"[0-9a-f]{40}")
GITHUB_URL = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?"
)
LOG_TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")
GH_TIMEOUT = 30
# why: gh 2.106 refuses (exit 1) a job log holding terminal escapes unless asked; plain_log strips them after
ESCAPES_OK = "--allow-escape-sequences"
# The conclusions of a finished push run that make main red: a deploy of that commit stops (--main-red, exit 4).
RED = ("failure", "cancelled", "timed_out")
MAIN_RED = 4
# Ends the --main-red line for every case that does not stop a deploy (a run still going, no run yet, GitHub not
# answering, a failure of this script); the deploy scripts' tests import it.
NOT_BLOCKING = "not blocking"
LOG_TIMEOUT = 90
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
OSC = re.compile(r"\x1b\](?P<payload>[^\x07\x1b]*)(?:\x07|\x1b\\)")
ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[ -/]*[0-~]")
CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
OFF_WORDS = re.compile(r"SKIPPED|skipped|FAILED")


class HiddenWord(ValueError):
    pass


def plain_log(text: str) -> str:
    # why: an OSC payload with a refused word raises, so no escape hides it; a split word rejoins once escapes go
    text = text.replace("\r\n", "\n")

    def osc(m: re.Match[str]) -> str:
        word = OFF_WORDS.search(m.group("payload"))
        if word:
            raise HiddenWord(f"an escape sequence in the job log hides {word[0]!r}")
        return ""

    return CONTROLS.sub("", ESCAPES.sub("", OSC.sub(osc, text)))


class CiPassError(Exception):
    """Why G4 runs. `lead` starts the gate's line."""

    lead = "no CI pass"


class NoPass(CiPassError):
    """CI's record was read and does not show a full pass for this commit."""


class Unreadable(CiPassError):
    """CI's record could not be read (gh, the network, an answer of another shape)."""

    lead = "CI record unreadable"


class CheckoutUnreadable(CiPassError):
    """git could not say what the checkout holds."""

    lead = "the checkout cannot be read"


Gh = Callable[[list[str], int], str]


def git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=GH_TIMEOUT)
    except (OSError, SubprocessError, UnicodeDecodeError) as e:
        raise CheckoutUnreadable(f"git {args[0]} could not run: {e}") from e
    if done.returncode != 0:
        tail = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise CheckoutUnreadable(f"git {' '.join(args)} failed (exit {done.returncode}): {tail}")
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


def check_checkout(root: Path, sha: str) -> None:
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
    if head != sha:
        raise NoPass(f"the checkout is at {head[:12]}, not the commit {sha[:12]} the deploy names")
    changes = [
        line for line in git(root, "status", "--porcelain", "--ignore-submodules=dirty").splitlines() if line.strip()
    ]
    if changes:
        raise NoPass(
            f"the checkout has {len(changes)} uncommitted or untracked path(s) (first: {changes[0].strip()}); "
            "CI checked the commit, not these files"
        )


def plugin_pin(root: Path, sha: str) -> str:
    """The schematic-maps plugin commit `sha` pins: G4 draws with it, so CI's tables step must have too."""
    entry = git(root, "ls-tree", sha, "--", PLUGIN).strip()
    mode, kind, pin = (entry.split("\t", 1)[0].split() + ["", "", ""])[:3]
    if (mode, kind) != ("160000", "commit") or not SHA.fullmatch(pin):
        raise NoPass(f"the commit pins no schematic-maps plugin at {PLUGIN} ({entry or 'no entry'}); G4 checks with it")
    return pin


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


def _entries(obj: Json, key: str, what: str) -> list[Json]:
    """The list `key` of `obj`, every entry an object."""
    return _objects(_list(obj, key, what), what)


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


@dataclass(frozen=True)
class JobStep:
    name: str
    conclusion: str | None


@dataclass(frozen=True)
class Job:
    """A job of a run, as GitHub's jobs list gives it."""

    id: int
    head_sha: str | None
    conclusion: str | None
    steps: tuple[JobStep, ...]

    @classmethod
    def parse(cls, obj: Json, run_id: int) -> Job:
        job_id = _int(obj, "id", f"run {run_id}'s job")
        what = f"job {job_id}"
        steps = tuple(
            JobStep(_str(s, "name", f"a step of {what}"), _str_or_none(s, "conclusion", f"a step of {what}"))
            for s in _entries(obj, "steps", what)
        )
        return cls(
            id=job_id,
            head_sha=_str_or_none(obj, "head_sha", what),
            conclusion=_str_or_none(obj, "conclusion", what),
            steps=steps,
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


def find_run(slug: str, sha: str, gh: Gh) -> int:
    """The id of the newest push run of check.yml on main for `sha`, which must have passed."""
    run = newest_run(slug, sha, gh)
    if run.status != "completed":
        raise NoPass(f"CI's run {run.id} is {run.status}, not completed")
    if run.conclusion != "success":
        raise NoPass(f"CI's run {run.id} ended {run.conclusion}")
    return run.id


def _passed_job(job: Job, sha: str) -> None:
    if job.head_sha != sha:
        raise Unreadable(f"job {job.id} names commit {str(job.head_sha)[:12]}, not {sha[:12]}")
    if job.conclusion != "success":
        raise NoPass(f"CI's job {job.id} ended {job.conclusion}")


def find_jobs(slug: str, sha: str, run_id: int, gh: Gh) -> list[tuple[str, int]]:
    """The run's check.sh shards as (their CHECK_SHARD "<i>/<n>", job id), in shard order: every shard passed with its
    check.sh step, and so did the one "check" job that needs them."""
    what = f"run {run_id}'s jobs"
    data = _json(_get(gh, f"repos/{slug}/actions/runs/{run_id}/jobs", "filter=latest", "per_page=100"), what)
    entries = _entries(data, "jobs", what)
    checks = [Job.parse(j, run_id) for j in entries if j.get("name") == JOB]
    if len(checks) != 1:
        raise Unreadable(f"{what} hold {len(checks)} jobs named {JOB!r}, not one")
    shards = _shard_jobs(entries, run_id)
    _passed_job(checks[0], sha)
    out = []
    for (i, n), job in sorted(shards.items()):
        _passed_job(job, sha)
        steps = [step for step in job.steps if step.name == CHECK_STEP]
        if len(steps) != 1:
            raise Unreadable(f"job {job.id} has {len(steps)} steps named {CHECK_STEP!r}, not one")
        if steps[0].conclusion != "success":
            raise NoPass(f"CI's check.sh step in job {job.id} ended {steps[0].conclusion}")
        out.append((f"{i}/{n}", job.id))
    return out


def _shard_jobs(entries: list[Json], run_id: int) -> dict[tuple[int, int], Job]:
    what = f"run {run_id}'s jobs"
    shards: dict[tuple[int, int], Job] = {}
    for j in entries:
        m = SHARD_JOB.fullmatch(str(j.get("name")))
        if m:
            at = (int(m["i"]), int(m["n"]))
            if at in shards:
                raise Unreadable(f"{what} hold two jobs named 'check shard {at[0]}/{at[1]}...'")
            shards[at] = Job.parse(j, run_id)
    counts = {n for _, n in shards}
    if not shards:
        raise NoPass(f"{what} hold no 'check shard <i>/<n>' job: not a sharded check.sh run")
    if len(counts) != 1 or sorted(shards) != [(i, n) for n in counts for i in range(1, n + 1)]:
        raise NoPass(
            f"{what} hold the shards {', '.join(f'{i}/{n}' for i, n in sorted(shards))}: one is missing "
            "or counted another way"
        )
    return shards


def _tables_job(out: list[str]) -> list[str]:
    """The panels-tables job's own output: after its "--- panels-tables (Ns)" heading, up to its fold's end, the next
    job's heading or the step's last line ("ALL PASSED", which check_log made sure of), whichever comes first."""
    heads = [
        (i, m)
        for i, m in ((i, JOB_HEAD.fullmatch(line)) for i, line in enumerate(out))
        if m and m.group("name") == TABLES_JOB
    ]
    if len(heads) != 1:
        raise NoPass(f"its check.sh log has {len(heads)} '--- {TABLES_JOB} (Ns)' job headings, not one")
    at, head = heads[0]
    if head.group("failed"):
        raise NoPass(f"its {TABLES_JOB} job FAILED")
    job = []
    for line in out[at + 1 : -1]:
        if line == FOLD_END or JOB_HEAD.fullmatch(line):
            break
        job.append(line)
    return job


def _tables_ran(job: list[str], pin: str) -> None:
    """The panels-tables job ran build_tables.py --check with the pinned plugin, and it passed."""
    off = [line.strip() for line in job if any(word in line for word in ("SKIPPED", "skipped", "FAILED"))]
    if off:
        raise NoPass(f"its {TABLES_JOB} job was skipped or failed: {off[0]}")
    plugins = [line for line in job if line.startswith("plugin: ")]
    want = f"plugin: submodule at {pin[:8]}"
    if not plugins or any(line != want for line in plugins):
        raise NoPass(
            f"its {TABLES_JOB} job did not draw with the commit's plugin pin {pin[:8]} "
            f"(it printed {plugins[0] if plugins else 'no plugin line'!r})"
        )
    if not any(line.startswith(TABLES_OK) for line in job):
        raise NoPass(f"its {TABLES_JOB} job did not print that tables.xml is current")


def check_log(text: str, shard: str) -> list[str]:
    """One shard's check.sh step log shows a full run of that shard that passed (the module docstring, 5); its
    output lines, for the tables check across the shards."""
    step = check_step(text)
    try:
        env_at, end_at = step.index("env:"), step.index("##[endgroup]")
    except ValueError as e:
        raise Unreadable("the check.sh step's log has no env block") from e
    if env_at > end_at:
        raise Unreadable("the check.sh step's env block is out of order")
    check_env(step[env_at + 1 : end_at], shard)
    out = [line for line in without_command_stops(step[end_at + 1 :]) if line.strip() and not JOB_FOLD.fullmatch(line)]
    said = [line for line in out if line != FOLD_END]
    if not said or said[-1] != "ALL PASSED":
        raise NoPass(
            f"its check.sh log of shard {shard} does not end ALL PASSED (last line {said[-1] if said else 'none'!r})"
        )
    while out[-1] == FOLD_END:
        out.pop()
    return out


def check_step(text: str) -> list[str]:
    try:
        text = plain_log(text)
    except HiddenWord as e:
        raise NoPass(str(e)) from e
    lines = [LOG_TIME.sub("", raw) for raw in text.splitlines()]
    starts = [i for i, line in enumerate(lines) if line == f"##[group]{CHECK_STEP}"]
    if len(starts) != 1:
        raise Unreadable(f"the job log has {len(starts)} check.sh steps, not one")
    step = []
    resume = None  # inside a job's stopped commands a "##[group]" line is the job's text, not the next step
    for line in lines[starts[0] + 1 :]:
        stop = STOP_COMMANDS.fullmatch(line)
        if stop:
            resume = f"::{stop.group('token')}::"
        elif line == resume:
            resume = None
        elif resume is None and line.startswith("##[group]") and not JOB_FOLD.fullmatch(line):
            break
        step.append(line)
    return step


def check_env(block: list[str], shard: str) -> None:
    env = {}
    for line in block:
        k, sep, v = line.strip().partition(":")
        if sep:
            env[k] = v.strip()
    if env.get("CHECK_SHARD") != shard:
        raise NoPass(f"its check.sh shard {shard} ran with CHECK_SHARD {env.get('CHECK_SHARD')!r}, not {shard!r}")
    if "CHECK_ONLY" in env:
        raise NoPass("its check.sh run had CHECK_ONLY: a partial run")
    if env.get("SCHEMATIC_REQUIRED") != "1":
        raise NoPass(
            f"its check.sh run had SCHEMATIC_REQUIRED {env.get('SCHEMATIC_REQUIRED')!r}, not 1 as G4 runs: a "
            "missing plugin could have passed as SKIPPED"
        )


def check_logs(outs: list[list[str]], pin: str) -> None:
    """Across the shards' outputs, the one panels-tables job ran G4's tables check and passed."""
    has = [
        out for out in outs if any((m := JOB_HEAD.fullmatch(line)) and m.group("name") == TABLES_JOB for line in out)
    ]
    if len(has) != 1:
        raise NoPass(
            f"its check.sh shards' logs hold {len(has)} '--- {TABLES_JOB} (Ns)' job headings in all, not one"
            if len(has) > 1
            else f"its check.sh log has 0 '--- {TABLES_JOB} (Ns)' job headings, not one"
        )
    _tables_ran(_tables_job(has[0]), pin)


def decide(sha: str, root: Path = ROOT, gh: Gh = run_gh) -> int:
    """The passing run's id; else a CiPassError naming why G4 must run."""
    check_checkout(root, sha)
    pin = plugin_pin(root, sha)
    slug = repo_slug(root)
    run_id = find_run(slug, sha, gh)
    jobs = find_jobs(slug, sha, run_id, gh)
    check_logs(
        [
            check_log(gh(["api", ESCAPES_OK, f"repos/{slug}/actions/jobs/{job_id}/logs"], LOG_TIMEOUT), shard)
            for shard, job_id in jobs
        ],
        pin,
    )
    return run_id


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


def run_verdict(slug: str, sha: str, run: WorkflowRun) -> tuple[bool, str]:
    """Whether `run` (main's newest push run for `sha`) makes main red, and the gate's line; a run not finished never
    does (ci_wait.py waits for it first where a deploy must)."""
    url = run_url(slug, run)
    status, conclusion = run.status, run.conclusion
    if status != "completed":
        return False, (
            f"main red check: main's push run for {sha[:12]} is {status} ({url}); not waiting for it, {NOT_BLOCKING}"
        )
    if conclusion in RED:
        return True, (
            f"STOP: main is red: the push run of {WORKFLOW} on main for {sha[:12]} ended {conclusion} "
            f"({url}). Fix forward or revert first, then deploy the fixed main. Nothing was sent to any "
            "host."
        )
    if conclusion == "success":
        return False, f"main red check: main's push run for {sha[:12]} passed ({url})"
    return False, (
        f"main red check: main's push run for {sha[:12]} ended {conclusion} ({url}), not "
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
        description="Whether CI's full check.sh pass covers the commit a deploy ships "
        "(--commit), or whether main is red for it (--main-red).",
    )
    ap.add_argument("--commit", required=True, help="the 40-character commit the deploy ships")
    ap.add_argument(
        "--main-red",
        action="store_true",
        help="exit 4 when main's push run for the commit finished red (failure, cancelled, timed_out)",
    )
    return ap


def g4_verdict(sha: str, root: Path = ROOT, gh: Gh = run_gh) -> int:
    """Print the gate's G4 line; 0 skips G4, 1 runs it, 2 a bad commit, 3 a bug here."""
    if not SHA.fullmatch(sha):
        print(f"ci_pass.py: --commit must be a full 40-character commit sha, not {sha!r}", file=sys.stderr)
        return 2
    try:
        run_id = decide(sha, root, gh)
    except CiPassError as e:
        print(f"ran G4: {e.lead} for {sha[:12]}: {e}")
        return 1
    except BUGS as e:  # a bug here: say so in the gate's line (exit 3), never as exit 1 with no reason
        print(f"ran G4: the CI pass check failed for {sha[:12]}: {type(e).__name__}: {e}")
        return 3
    print(f"skipped G4: CI full pass for {sha[:12]} (check.yml run {run_id})")
    return 0


def main(argv: list[str] | None = None, root: Path = ROOT, gh: Gh = run_gh) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--main-red" not in args:
        try:
            a = parser().parse_args(args)
        except BadCall as e:
            print(f"ci_pass.py: {e} (see --help)", file=sys.stderr)
            return 2
        return g4_verdict(a.commit, root, gh)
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
