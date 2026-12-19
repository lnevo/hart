#!/usr/bin/env hart-python
"""Each unit suite in one process, in a random order: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import os
import random
import signal
import subprocess
import sys
import time
import unittest
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/agent")
import map_draw_gate
import run_progress
import unit_decls
from git_cmd import _text as text
from unit_env import unit_env

SUITES = tuple(unit_decls.TEST_FOLDERS)
NOT_RUN = {
    "archive/code/wiring-refresh/tests": "archived code; check.sh does not run it",
}
# why: check.sh runs this suite on ops/hart-ops/.venv's Python, which has numpy, scipy and docx
HART_OPS = "ops/hart-ops/tests"
HART_OPS_IMPORTS = "import numpy, scipy, docx, pytesseract"
# why: the module's name here is the one a suite folder's loader gives (top_level_dir is the folder)
MAP_DRAW_MODULE = "test_pipeline_map_draw"
# why: the parent names the test modules a run leaves out; each suite process reads it
SKIP_ENV = "HART_RANDOM_ORDER_SKIP"
# why: a hung suite fails with its replay line instead of holding the runner
SUITE_TIMEOUT = 1200.0


class Outcome(NamedTuple):
    suite: str
    code: int | None  # why: None is skipped; below 0 is the signal that killed it
    seconds: float
    output: str


def head_seed(root: Path = ROOT) -> int | None:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        return int(sha[:8], 16)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None


def _tests(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _tests(item)
        else:
            yield item


def shuffled(suite: unittest.TestSuite, seed: int) -> unittest.TestSuite:
    modules: dict[str, dict[type, list[unittest.TestCase]]] = {}
    for test in _tests(suite):
        cls = type(test)
        modules.setdefault(cls.__module__, {}).setdefault(cls, []).append(test)
    rng = random.Random(seed)
    order: list[unittest.TestCase] = []
    names = sorted(modules)
    rng.shuffle(names)
    for name in names:
        classes = sorted(modules[name], key=lambda c: c.__qualname__)
        rng.shuffle(classes)
        for cls in classes:
            tests = sorted(modules[name][cls], key=lambda t: t.id())
            rng.shuffle(tests)
            order.extend(tests)
    return unittest.TestSuite(order)


def skipped_modules(
    env: Mapping[str, str], gate: Callable[[Mapping[str, str]], tuple[bool, str]] = map_draw_gate.decide
) -> dict[str, str]:
    """Test modules a local run leaves out, with the reason. CI runs every module, as the nightly job always has;
    check.sh's own gate decides for the pull request there."""
    if env.get("CI"):
        return {}
    run, why = gate(env)
    return {} if run else {MAP_DRAW_MODULE: why}


def run_one(folder: str, seed: int) -> int:
    loaded = unittest.defaultTestLoader.discover(folder, pattern="test*.py", top_level_dir=folder)
    skip = set(filter(None, os.environ.get(SKIP_ENV, "").split(",")))
    tests = shuffled(unittest.TestSuite(t for t in _tests(loaded) if type(t).__module__ not in skip), seed)
    print(f"{folder}: {tests.countTestCases()} tests, seed {seed}", flush=True)
    result = unittest.TextTestRunner(stream=sys.stdout, buffer=True, verbosity=1).run(tests)
    return 0 if result.wasSuccessful() else 1


def interpreter(suite: str, root: Path = ROOT) -> str | None:
    if suite != HART_OPS:
        return sys.executable
    venv = root / "ops/hart-ops/.venv/bin/python"
    for py in (str(venv), sys.executable):
        if (py == sys.executable or venv.is_file()) and subprocess.run(
            [py, "-c", HART_OPS_IMPORTS], capture_output=True, check=False
        ).returncode == 0:
            return py
    return None


def coverage_rc(folder: Path, source: Path = ROOT, contexts: bool = False, branch: bool = False) -> Path:
    rc = folder / "coveragerc"
    # why: per-test contexts let the redundant-test list name the tests behind a line
    per_test = "dynamic_context = test_function\n" if contexts else ""
    # why: factory/ci/trim_coverage.py compares branch coverage too when both of its runs recorded it
    per_test += "branch = true\n" if branch else ""
    rc.write_text(
        "[run]\n"
        f"data_file = {folder / '.coverage'}\n"
        "parallel = true\n"
        "relative_files = true\n"
        "patch = subprocess\n"
        "core = sysmon\n"
        f"{per_test}"
        # why: with branch on Python 3.13 coverage warns no-sysmon on stderr in every run, and tests read stderr
        "disable_warnings = no-data-collected, module-not-imported, module-not-measured, couldnt-parse, no-sysmon\n"
        f"source = {source}\n"
        "omit =\n    external/*\n    reference/*\n    archive/*\n",
        encoding="utf-8",
    )
    return rc


def command(suite: str, seed: int, py: str, rc: Path | None) -> list[str]:
    me = str(Path(__file__).resolve())
    head = [py, "-m", "coverage", "run", f"--rcfile={rc}", me] if rc else [py, me]
    return [*head, "--seed", str(seed), "--one", suite]


def run_suite(
    suite: str,
    seed: int,
    rc: Path | None,
    root: Path = ROOT,
    timeout: float = SUITE_TIMEOUT,
    skip: Sequence[str] = (),
) -> Outcome:
    py = interpreter(suite, root)
    if py is None:
        return Outcome(suite, None, 0.0, f"skipped: no Python here has {HART_OPS_IMPORTS[7:]} (ops/hart-ops/.venv)\n")
    env = unit_env(os.environ)
    env["JMRI_LAYOUT"] = "hart"
    env[SKIP_ENV] = ",".join(skip)
    start = time.monotonic()
    try:
        done = subprocess.run(
            command(suite, seed, py, rc),
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,  # why: the return code is read and reported per suite
        )
    except subprocess.TimeoutExpired as e:
        return Outcome(suite, 1, time.monotonic() - start, f"{text(e.output)}\ntimed out after {timeout:.0f}s\n")
    except OSError as e:
        return Outcome(suite, 1, time.monotonic() - start, f"could not start: {e}\n")
    return Outcome(suite, done.returncode, time.monotonic() - start, done.stdout)


def state(code: int | None) -> str:
    if code is None:
        return "skipped"
    if code == 0:
        return "passed"
    if code > 0:
        return f"FAILED (exit {code})"
    try:
        return f"FAILED (killed by {signal.Signals(-code).name})"
    except ValueError:
        return f"FAILED (killed by signal {-code})"


def report(outcomes: Sequence[Outcome], seed: int, github: bool) -> int:
    failed = [o for o in outcomes if o.code is not None and o.code != 0]
    skipped = [o for o in outcomes if o.code is None]
    for o in outcomes:
        if github:
            print(f"::group::{o.suite} ({o.seconds:.0f}s, {state(o.code)})")
        print(f"--- {o.suite} ({o.seconds:.0f}s) {state(o.code)}")
        print(o.output, end="" if o.output.endswith("\n") else "\n")
        if github:
            print("::endgroup::")
    for o in failed:
        replay = f"python3 factory/ci/random_order.py --seed {seed} {o.suite}"
        print(f"{o.suite} failed in random order; replay: {replay}")
        if github:
            print(f"::warning title=random order::{o.suite} failed in the order of seed {seed}; replay: {replay}")
    for o in skipped:
        print(f"{o.suite} {o.output.strip()}")
        if github:
            print(f"::warning title=random order::{o.suite} {o.output.strip()}")
    passed = len(outcomes) - len(failed) - len(skipped)
    print(
        f"{passed} of {len(outcomes)} suites passed, {len(failed)} failed, {len(skipped)} skipped"
        f" in the order of seed {seed}"
    )
    # why: the GitHub job installs every suite's packages, so a skip there is a broken install
    return 1 if failed or (github and skipped) else 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("suites", nargs="*", metavar="SUITE", help="suite folders (default: SUITES)")
    ap.add_argument("--seed", type=int, help="the order's seed (default: from HEAD)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2, help="suites side by side")
    ap.add_argument("--coverage", type=Path, metavar="DIR", help="run under coverage.py, data in DIR")
    ap.add_argument("--contexts", action="store_true", help="with --coverage: record which test ran each line (slower)")
    ap.add_argument("--branch", action="store_true", help="with --coverage: record branch coverage as well")
    ap.add_argument("--timeout", type=float, default=SUITE_TIMEOUT, help="seconds a suite may run")
    ap.add_argument("--one", metavar="SUITE", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.contexts and not args.coverage:
        ap.error("--contexts needs --coverage DIR")
    if args.branch and not args.coverage:
        ap.error("--branch needs --coverage DIR")
    if args.one:
        return run_one(args.one, args.seed if args.seed is not None else 0)
    unknown = [s for s in args.suites if not (ROOT / s).is_dir()]
    if unknown:
        ap.error(f"no such suite folder: {', '.join(unknown)}")
    seed = args.seed if args.seed is not None else head_seed()
    if seed is None:
        seed = random.SystemRandom().randrange(2**32)
    suites = args.suites or list(SUITES)
    print(f"random order: seed {seed}, {len(suites)} suites (--seed {seed} replays this order)", flush=True)
    rc = None
    if args.coverage:
        args.coverage.mkdir(parents=True, exist_ok=True)
        rc = coverage_rc(args.coverage.resolve(), contexts=args.contexts, branch=args.branch)
    skip = skipped_modules(os.environ)
    for module, why in skip.items():
        print(f"random order: {module} left out: {why} (MAP_DRAW=1 runs it)", flush=True)
    tally = Tally(suites, max(1, args.jobs), "-coverage" if rc else "")
    with ThreadPoolExecutor(max_workers=tally.jobs) as pool:
        futures = {pool.submit(run_suite, s, seed, rc, timeout=args.timeout, skip=tuple(skip)): s for s in suites}
        for future in as_completed(futures):
            tally.done(future.result())
    tally.record()
    outcomes = [tally.outcomes[s] for s in suites]
    return report(outcomes, seed, os.environ.get("GITHUB_ACTIONS") == "true")


class Tally:
    # why: lane P1 (wiki/projects/repo-trim.md); a progress line on stderr as each suite ends, so a run that captures
    # why: stdout (trim_coverage.py's measure) still shows it, and an ETA from the suites' past times
    def __init__(self, suites: Sequence[str], jobs: int, mode: str, root: Path = ROOT) -> None:
        self.jobs, self.mode = jobs, mode
        self.guess = {s: run_progress.estimate_tests(root / s) for s in suites}
        self.ran: dict[str, int] = {}
        self.outcomes: dict[str, Outcome] = {}
        self.history = run_progress.past("unit")
        self.say = lambda text: print(text, file=sys.stderr, flush=True)

    def step(self, suite: str) -> str:
        return run_progress.slug(suite) + self.mode

    def line(self) -> str:
        pending = [s for s in self.guess if s not in self.outcomes]
        done = sum(self.ran.values())
        total = done + sum(self.guess[s] for s in pending)
        known = [self.history.get(self.step(s)) for s in pending]
        left = None
        if all(k is not None for k in known):
            secs = [k for k in known if k is not None]
            left = max(sum(secs) / self.jobs, max(secs, default=0.0))
        suites = run_progress.count(len(self.outcomes), len(self.guess), "suites")
        tests = run_progress.count(done, total, "tests", about=bool(pending))
        share = run_progress.pct(done, total) if pending else 100
        end = run_progress.eta(left) if pending else "done"
        return f"{run_progress.PREFIX} random order {suites}, {tests} ({share}%); {end}"

    def done(self, outcome: Outcome) -> None:
        self.outcomes[outcome.suite] = outcome
        ran = run_progress.tests_ran(outcome.output)
        self.ran[outcome.suite] = self.guess[outcome.suite] if ran is None else ran
        self.say(self.line())

    def record(self) -> None:
        if os.environ.get("CI"):  # why: as step_timings.sh: the log holds this machine's runs, not CI's
            return
        for o in self.outcomes.values():
            result = "skipped" if o.code is None else "ok" if o.code == 0 else "failed"
            run_progress.record("unit", self.step(o.suite), o.seconds, result)


if __name__ == "__main__":
    sys.exit(main())
