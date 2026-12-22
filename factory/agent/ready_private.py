"""make ready's plan checks on the Mac (D1220-9fd5 A): docs/pipeline-map/checks-and-remote.md"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from ready_text import ReadyError
from ready_tools import PY, git_paths, lines

# why: D1220-9fd5 A; the jobs come from changed_kind's private boxes (private_sources), never a list kept here
PRIVATE_JOBS = (
    PY,
    "-c",
    "import changed_kind as c; d = c.load_declarations(); s = c.private_sources(d); "
    "print(*sorted(j for j, x in d.jobs.items() if x.script in s), sep='\\n')",
)
JOB_LINES = (PY, "factory/pipeline/manifest.py", "jobs", "check")  # why: check.sh's own "<job> <command>" lines
SEARCH_PATH = {PRIVATE_JOBS: "factory/ci"}
# why: the test files that skip where the plan is absent (GitHub), found by that skip, not by name
PLAN_SKIP = re.compile(r"""@unittest\.skipUnless\(\s*[\w.]+\.exists\(\),\s*"the owner's plan""")
# why: plan_lengths.py and levels_svg.py exit 0 without the plan file; their words are the only sign of it (F17: no
# why: silent pass), with the plan tests' skip; factory names no layout path to look for the file itself (boundaries)
SKIPPED_JOB = re.compile(r"\bSKIPPED\b|no plan file")
SKIPPED_TEST = re.compile(r"\.\.\. skipped ['\"].*\bplan\b")  # why: unittest -v prints the reason's repr
# why: D1222 desk 14:51: an Agent-tool worktree is made without make wt, so the schematic-maps submodule is missing
# why: and every plan check fails (#3057, 43 s); worktrees.py submodules checks out CHECK_SUBMODULES where missing
SUBMODULES = (PY, "factory/agent/worktrees.py", "submodules")
SUBMODULE_TIMEOUT = 200  # why: init_submodule allows 90 s a git call: one update and one repack
STEP_TIMEOUT = 900  # why: the five steps took 1 to 4 s each on the Mac; a hung one must not hold make ready
AGAIN = "REMOTE=1 runs the full check.sh on Windows instead"


def out_of(repo: Path, argv: tuple[str, ...], what: str) -> str:
    env = {**os.environ, "PYTHONPATH": str(repo / SEARCH_PATH[argv])} if argv in SEARCH_PATH else None
    try:
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env, timeout=STEP_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ReadyError(f"plan checks: {what} could not be read: {exc}; {AGAIN}") from exc
    if done.returncode != 0:
        tail = (done.stdout + done.stderr).strip()[-2000:]
        raise ReadyError(f"plan checks: {what} could not be read ({done.returncode}); {AGAIN}:\n{tail}")
    return done.stdout


def job_argv(name: str, argv: Sequence[str]) -> list[str]:
    # why: check.sh's run_check: python3 or env VAR=... python3 runs under this venv's python, bash as is
    words = list(argv)
    at = next((i for i, w in enumerate(words) if words[0] == "env" and i and "=" not in w), 0)
    if words[at : at + 1] == ["python3"]:
        return [*words[:at], PY, *words[at + 1 :]]
    if words[:1] == ["bash"]:
        return words
    raise ReadyError(f"plan checks: job {name} runs {shlex.join(words)}, not python3, env ... python3 or bash")


def job_steps(repo: Path) -> list[tuple[str, list[str]]]:
    names = lines(out_of(repo, PRIVATE_JOBS, "the jobs that read private files"))
    if not names:
        raise ReadyError(f"plan checks: changed_kind names no job that reads a private file; {AGAIN}")
    found = {words[0]: words[1:] for words in map(shlex.split, lines(out_of(repo, JOB_LINES, "check.sh's jobs")))}
    if missing := [n for n in names if n not in found]:
        raise ReadyError(f"plan checks: check.sh has no job {', '.join(missing)}; {AGAIN}")
    return [(n, job_argv(n, found[n])) for n in names]


def test_steps(repo: Path) -> list[tuple[str, list[str]]]:
    files = [
        rel
        for rel in git_paths(repo, "ls-files", "--", "*test_*.py")
        if PLAN_SKIP.search((repo / rel).read_text(encoding="utf-8", errors="replace"))
    ]
    if not files:
        raise ReadyError(f"plan checks: no test file skips without the plan ({PLAN_SKIP.pattern}); {AGAIN}")
    unit = (PY, "-m", "unittest", "discover", "-b", "-v")
    return [(f"plan test {rel}", [*unit, "-s", str(Path(rel).parent), "-p", Path(rel).name]) for rel in files]


def run_step(repo: Path, name: str, argv: Sequence[str], skipped: re.Pattern[str]) -> str:
    # why: '' when the step passed, else why not; SCHEMATIC_REQUIRED=1 makes a missing plugin a failure, not a skip
    env = {**os.environ, "SCHEMATIC_REQUIRED": "1"}
    try:
        done = subprocess.run(list(argv), cwd=repo, capture_output=True, text=True, env=env, timeout=STEP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"{name}: stopped after {STEP_TIMEOUT} s"
    except OSError as exc:
        return f"{name}: did not start: {exc}"
    out = (done.stdout + done.stderr).strip()
    if done.returncode != 0:
        return f"{name} failed ({done.returncode}):\n{out[-3000:]}"
    if hit := skipped.search(out):
        return f"{name} skipped a check ({hit.group(0)!r}): is the plan file on this Mac? {AGAIN}:\n{out[-3000:]}"
    return ""


# why: a failed checkout is said, and the plan checks then name what is missing
def submodules(repo: Path, say: Callable[[str], None]) -> None:
    try:
        done = subprocess.run(
            [*SUBMODULES, str(repo)], cwd=repo, capture_output=True, text=True, timeout=SUBMODULE_TIMEOUT
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        say(f"plan checks: the submodules could not be checked out: {exc}")
        return
    if done.returncode != 0:
        say(f"plan checks: the submodules could not be checked out: {(done.stderr or done.stdout).strip()[-500:]}")


def plan_checks(repo: Path, say: Callable[[str], None]) -> None:
    submodules(repo, say)
    steps = [(n, a, SKIPPED_JOB) for n, a in job_steps(repo)] + [(n, a, SKIPPED_TEST) for n, a in test_steps(repo)]
    say(f"plan checks on the Mac: {', '.join(n for n, _, _ in steps)}")
    if failed := [why for n, a, skip in steps if (why := run_step(repo, n, a, skip))]:
        raise ReadyError(f"plan checks: {len(failed)} of {len(steps)} failed; no PR opens:\n\n" + "\n\n".join(failed))
    say(f"plan checks: {len(steps)} passed with the plan file")
