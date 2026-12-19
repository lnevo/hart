#!/usr/bin/env hart-python
"""make ready's repeat-red gate (wiki/projects/clean-merges.md, CM-2)."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/ci", "tools/hosts/deploy")
from ci_pass import LOG_TIME, CiPassError, HiddenWord, plain_log, repo_slug, run_gh  # noqa: E402
from ready_text import PrView, ReadyError  # noqa: E402
from ready_tools import HOPS_PY  # noqa: E402
from unit_env import unit_env  # noqa: E402

GATE = "repeat-red gate"
FORCE_ENV = "FORCE_PUSH_RED"
FORCE_ON = {"1", "yes", "true"}
WORKFLOW = "check.yml"
RED = ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE")
JOB_RED = ("failure", "timed_out")
# why: win_run.sh sends an unpushed commit only from a checkout with no untracked file; a BODY_FILE in the worktree is one
UNSENT_HINT = "; an untracked file here (a BODY_FILE in the worktree) keeps the commit from Windows: put it under /tmp"
GH_TIMEOUT = 30
LOG_TIMEOUT = 90
TEST_TIMEOUT = 600
TRACE_LINES = 40
HOPS = HOPS_PY.partition(".venv/")[0]  # why: that folder's tests run with its own venv, as check.sh's unit-hart-ops
# why: unittest's header of a failed test is "FAIL: test_x (module.Class.test_x)"; a subtest adds " [msg]", " (params)" or both
HEAD = re.compile(r"(?:##\[error\])?(?P<kind>FAIL|ERROR): (?P<name>\S+) \((?P<id>[\w.]+)\)(?: \[.*?\])?(?: \(.*\))?")
TRACE_FILE = re.compile(r'\s*File "(?P<path>[^"]+\.py)", line \d+')
FIXTURES = ("setUpClass", "tearDownClass", "setUpModule", "tearDownModule")
LOADER = (["unittest", "loader"], ["unittest", "suite"])
# why: the "--- <name> FAILED" form of check.sh's job lines, which ready_tools.box_down reads
FAILED_LINE = re.compile(r"^--- (?P<label>.+) FAILED$", re.M)

Gh = Callable[[list[str], int], str]


@dataclass(frozen=True, order=True)
class FailedTest:
    path: str
    pattern: str  # why: unittest -k's fnmatch pattern; "" runs the whole file (an import error, setUpModule)

    @property
    def label(self) -> str:
        return f"{self.path}::{self.pattern.strip('*.') or '(whole file)'}"

    def argv(self, python: str) -> list[str]:
        folder, name = posixpath.split(self.path)
        k = ["-k", self.pattern] if self.pattern else []
        return [python, "-m", "unittest", "discover", "-b", "-q", "-s", folder or ".", "-p", name, *k]


def _resolve(parts: list[str], traced: list[str], tracked: Sequence[str]) -> tuple[str, list[str]] | None:
    # why: the test id's module as a repo file; a path from the failure's traceback wins over the tracked list
    for i in range(len(parts)):
        tail = "/".join(parts[: i + 1]) + ".py"
        for pool in (traced, tracked):
            found = sorted({p for p in pool if p == tail or p.endswith("/" + tail)})
            if len(found) == 1:
                return found[0], parts[i + 1 :]
    return None


def _repo_path(abs_path: str, known: set[str]) -> str:
    parts = abs_path.split("/")
    return next(("/".join(parts[i:]) for i in range(1, len(parts)) if "/".join(parts[i:]) in known), "")


def _id_parts(name: str, ident: str) -> list[str]:
    parts = ident.split(".")
    if parts[:2] in LOADER:
        # why: an import error is "ERROR: test_x (unittest.loader._FailedTest.test_x)": the module is the name
        return [name] if name not in FIXTURES else parts[3:]
    if name not in FIXTURES and parts[-1] != name:
        parts.append(name)  # why: Python before 3.11 puts only module.Class in the parentheses
    return parts


def _traced(lines: list[str], known: set[str]) -> list[str]:
    out = []
    for line in lines:
        if HEAD.fullmatch(line.strip()):
            break
        if (m := TRACE_FILE.match(line)) and (path := _repo_path(m["path"], known)):
            out.append(path)
    return out


def failed_tests(text: str, tracked: Sequence[str]) -> tuple[list[FailedTest], list[str]]:
    # why: (the tests one job log names, the ids no file here matches); HiddenWord from ci_pass.plain_log
    lines = [LOG_TIME.sub("", raw) for raw in plain_log(text).splitlines()]
    known = set(tracked)
    found: set[FailedTest] = set()
    unmatched: list[str] = []
    for at, line in enumerate(lines):
        m = HEAD.fullmatch(line.strip())
        if not m:
            continue
        parts = _id_parts(m["name"], m["id"])
        hit = _resolve(parts, _traced(lines[at + 1 : at + TRACE_LINES], known), tracked)
        if hit is None:
            unmatched.append(".".join(parts))
            continue
        path, rest = hit
        suffix = ".*" if rest and m["name"] in FIXTURES else ""
        found.add(FailedTest(path, "*." + ".".join(rest) + suffix if rest else ""))
    whole = {t.path for t in found if not t.pattern}
    return sorted(t for t in found if not t.pattern or t.path not in whole), list(dict.fromkeys(unmatched))


@dataclass(frozen=True)
class Red:
    url: str
    jobs: tuple[str, ...]
    tests: tuple[FailedTest, ...]
    unmatched: tuple[str, ...] = ()


def _dicts(text: str, key: str, what: str) -> list[dict[str, object]]:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise CiPassError(f"{what}: not JSON ({exc})") from exc
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise CiPassError(f"{what}: no list {key!r}")
    return items


def red_run(slug: str, sha: str, gh: Gh, tracked: Sequence[str]) -> Red | None:
    # why: None when the newest completed pull_request run for `sha` did not fail; CiPassError when unreadable
    q = f"repos/{slug}/actions/workflows/{WORKFLOW}/runs?head_sha={sha}&event=pull_request&per_page=100"
    runs = [
        r
        for r in _dicts(gh(["api", q], GH_TIMEOUT), "workflow_runs", "the check.yml runs")
        if r.get("head_sha") == sha and r.get("status") == "completed"
    ]
    if not runs:
        return None
    run = max(runs, key=lambda r: int(str(r.get("run_number", 0))))
    if str(run.get("conclusion") or "").upper() not in RED:
        return None
    run_id = int(str(run.get("id")))
    return red_jobs(slug, run_id, str(run.get("html_url") or f"run {run_id}"), gh, tracked)


def red_jobs(slug: str, run_id: int, url: str, gh: Gh, tracked: Sequence[str]) -> Red:
    jobs = _dicts(
        gh(["api", f"repos/{slug}/actions/runs/{run_id}/jobs?filter=latest&per_page=100"], GH_TIMEOUT),
        "jobs",
        f"run {run_id}'s jobs",
    )
    # why: the job named "check" only gathers the shards' results; its log names no test
    failed = [j for j in jobs if str(j.get("conclusion")) in JOB_RED and j.get("name") != "check"]
    tests: set[FailedTest] = set()
    unmatched: list[str] = []
    for job in failed:
        path = f"repos/{slug}/actions/jobs/{int(str(job.get('id')))}/logs"
        found, missing = failed_tests(gh(["api", "--allow-escape-sequences", path], LOG_TIMEOUT), tracked)
        tests.update(found)
        unmatched.extend(missing)
    names = tuple(str(j.get("name")) for j in failed)
    return Red(url, names, tuple(sorted(tests)), tuple(dict.fromkeys(unmatched)))


def run_test_here(repo: Path, argv: Sequence[str]) -> tuple[int, str]:
    # why: run_steps' MAKE_VARS: make's command-line values would reach a test that runs make
    env = {k: v for k, v in unit_env(os.environ).items() if not k.startswith("MAKE") and k != "MFLAGS"}
    try:
        done = subprocess.run(list(argv), cwd=repo, capture_output=True, text=True, env=env, timeout=TEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, f"ran past {TEST_TIMEOUT} s"
    except OSError as exc:
        return 127, str(exc)
    return done.returncode, (done.stdout + done.stderr).strip()


def remote_script(tests: Sequence[FailedTest]) -> str:
    # why: python3 on the box is its venv's; each failure prints a FAILED_LINE, and any makes the exit 1
    steps = [
        f"{shlex.join(t.argv('python3'))} || {{ echo {shlex.quote(f'--- {t.label} FAILED')}; rc=1; }}" for t in tests
    ]
    return "rc=0; " + "; ".join(steps) + "; exit $rc"


def tracked_tests(repo: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], cwd=repo, capture_output=True, text=True)
    return [p for p in out.stdout.split("\0") if fnmatch.fnmatch(posixpath.basename(p), "test*.py")]


def remote_place(repo: Path) -> str:
    from ready_tools import default_heavy_place

    return default_heavy_place(repo)


def default_remote(repo: Path, argv: Sequence[str], log: Path) -> int:
    from ready_tools import default_remote_checks

    return default_remote_checks(repo, argv, log)


def write_friction(text: str, **fields: object) -> None:
    try:
        import events

        events.friction("check_failed", text, tool="ready-repeat-red", **fields)  # type: ignore[arg-type]
    except (ImportError, ValueError) as exc:  # why: a record, never a reason make ready stops
        print(f"make ready: friction event not written: {exc}", file=sys.stderr)


@dataclass
class Deps:
    gh: Gh = run_gh
    slug: Callable[[Path], str] = repo_slug
    tracked: Callable[[Path], list[str]] = tracked_tests
    run_here: Callable[[Path, Sequence[str]], tuple[int, str]] = run_test_here
    remote_free: Callable[[Path], str] = remote_place  # why: "" when a Windows slot is free and the tree can go
    remote: Callable[[Path, Sequence[str], Path], int] = default_remote
    log_dir: Path = Path("/tmp/hart-ready")
    environ: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    friction: Callable[..., object] = write_friction


@dataclass(frozen=True)
class Case:
    repo: Path
    view: PrView
    branch: str
    red: Red
    say: Callable[[str], None]
    deps: Deps

    def forced(self) -> bool:
        return self.deps.environ.get(FORCE_ENV, "") in FORCE_ON

    def record(self, text: str, **fields: object) -> None:
        v = self.view
        self.deps.friction(
            f"make ready {GATE}: PR #{v.number}: {text}", pr=v.number, head=v.oid, branch=self.branch, **fields
        )

    def refuse(self, where: str, names: Sequence[str], hint: str) -> ReadyError:
        text = f"{len(names)} test(s) that failed in {self.red.url} still fail {where}: {', '.join(names)}"
        self.record(text, where=where)
        return ReadyError(f"{GATE}: PR #{self.view.number}: {text}; {hint}")

    def no_linux(self, why: str) -> None:
        if not self.forced():
            raise ReadyError(
                f"{GATE}: no Linux run of the tests that failed in {self.red.url}: {why}; run make ready again "
                f"when a remote slot is free, or make ready {FORCE_ENV}=1 to push anyway (logged){UNSENT_HINT if 'untracked' in why else ''}"
            )
        self.say(f"{GATE}: {FORCE_ENV}=1: pushing without a Linux pass ({why}); written to the friction log")
        self.record(f"{FORCE_ENV}=1 pushed without a Linux pass ({why})", forced=1)


def run_on_mac(case: Case) -> None:
    still = []
    for test in case.red.tests:
        python = HOPS_PY if test.path.startswith(HOPS) and (case.repo / HOPS_PY).exists() else sys.executable
        code, out = case.deps.run_here(case.repo, test.argv(python))
        if code != 0:
            still.append(test.label)
            case.say(f"{GATE}: {test.label} fails on the Mac (exit {code}):\n" + "\n".join(out.splitlines()[-15:]))
    if still:
        raise case.refuse("on the Mac", still, "fix them and run make ready again; nothing was pushed")


def run_on_linux(case: Case) -> None:
    case.say(f"{GATE}: all {len(case.red.tests)} pass on the Mac; running them on Linux (make remote, Windows WSL)")
    if busy := case.deps.remote_free(case.repo):
        case.no_linux(busy)
        return
    import capacity

    case.deps.log_dir.mkdir(parents=True, exist_ok=True)
    log = case.deps.log_dir / f"repeat-red-{case.branch.replace('/', '-')}-{time.strftime('%H%M%S')}.log"
    code = case.deps.remote(case.repo, capacity.make_remote_argv(["bash", "-c", remote_script(case.red.tests)]), log)
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    failed = [m["label"] for m in FAILED_LINE.finditer(text)]
    if failed:
        raise case.refuse("on Linux (Windows WSL)", failed, f"they pass on the Mac; log: {log}")
    if code != 0:
        case.no_linux(f"the Linux run ended exit {code} with no test named; log: {log}")
        return
    case.say(f"{GATE}: all {len(case.red.tests)} pass on Linux (log: {log})")


def find_red(repo: Path, view: PrView, say: Callable[[str], None], deps: Deps) -> Red | None:
    try:
        red = red_run(deps.slug(repo), view.oid, deps.gh, deps.tracked(repo))
    except (CiPassError, HiddenWord, ValueError) as exc:
        say(f"{GATE}: PR #{view.number}'s failed check could not be read ({exc}); going on")
        return None
    if red is None:
        say(
            f"{GATE}: PR #{view.number}'s check is {view.check.lower()} but GitHub lists no failed {WORKFLOW} run for {view.oid[:12]}; going on"
        )
        return None
    if red.unmatched:
        say(f"{GATE}: no test file here for {', '.join(red.unmatched)} (removed or renamed); not rerun")
    if not red.tests:
        jobs = ", ".join(red.jobs) or "no job"
        say(f"{GATE}: {red.url} failed in {jobs} with no test names (a guard, a timeout or a check job); going on")
        return None
    return red


def pending(repo: Path, view: PrView | None, deps: Deps | None = None) -> str:
    # why: lane ready-failures; a start refusal also says which tests the gate would run once the others are fixed
    if view is None or view.state != "OPEN" or view.check.upper() not in RED or not view.oid:
        return ""
    red = find_red(repo, view, lambda _line: None, deps or Deps())
    if red is None:
        return ""
    return (
        f"{GATE}: not run yet; PR #{view.number}'s last check failed {len(red.tests)} test(s) it will rerun: "
        + ", ".join(t.label for t in red.tests)
    )


def gate(repo: Path, view: PrView | None, branch: str, say: Callable[[str], None], deps: Deps | None = None) -> None:
    deps = deps or Deps()
    if view is None or view.state != "OPEN":
        return
    if view.check.upper() not in RED or not view.oid:
        say(f"{GATE}: PR #{view.number}'s last check is {view.check.lower() or 'not reported'}; nothing to rerun")
        return
    red = find_red(repo, view, say, deps)
    if red is None:
        return
    say(
        f"{GATE}: {red.url} failed {len(red.tests)} test(s); running them before the push: "
        + ", ".join(t.label for t in red.tests)
    )
    case = Case(repo, view, branch, red, say, deps)
    run_on_mac(case)
    run_on_linux(case)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The failed tests one check.yml run's job logs name; runs no test.")
    ap.add_argument("--run", type=int, required=True, metavar="RUN_ID")
    args = ap.parse_args(argv)
    repo = hartlib.root.REPO_ROOT
    try:
        red = red_jobs(repo_slug(repo), args.run, f"run {args.run}", run_gh, tracked_tests(repo))
    except (CiPassError, HiddenWord, ValueError) as exc:
        print(f"{GATE}: run {args.run} could not be read: {exc}", file=sys.stderr)
        return 3
    print(f"failed jobs: {', '.join(red.jobs) or 'none'}")
    for test in red.tests:
        print(test.label)
    for ident in red.unmatched:
        print(f"no file here: {ident}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
