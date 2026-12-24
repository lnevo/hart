# why: make ready2's plan checks on the Mac: the jobs that read the owner's plan file, which GitHub does not have

from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path

import timing_rows
from ship_base import MAKE_VARS, PY, ShipError, run, say

# why: the jobs come from changed_kind's private boxes, never a list kept here
JOBS = (
    PY,
    "-c",
    "import changed_kind as c; d = c.load_declarations(); s = c.private_sources(d); "
    "print(*sorted(j for j, x in d.jobs.items() if x.script in s), sep='\\n')",
)
JOB_LINES = (PY, "factory/pipeline/manifest.py", "jobs", "check")  # why: check.sh's own "<job> <command>" lines
# why: the test files that skip where the plan is absent are found by that skip, not by name
PLAN_SKIP = re.compile(r"""@unittest\.skipUnless\(\s*[\w.]+\.exists\(\),\s*"the owner's plan""")
# why: two jobs exit 0 without the plan file and only say so; a skip is a failure here (no silent pass)
SKIPPED_JOB = re.compile(r"\bSKIPPED\b|no plan file")
SKIPPED_TEST = re.compile(r"\.\.\. skipped ['\"].*\bplan\b")  # why: unittest -v prints the reason's repr


def clean_env(**extra: str) -> dict[str, str]:
    # why: make puts its command-line values in the environment; check.sh and CI do not have them
    return {**{k: v for k, v in os.environ.items() if k not in MAKE_VARS}, **extra}


def lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def job_argv(name: str, words: list[str]) -> list[str]:
    # why: check.sh's run_check: python3 or env VAR=... python3 runs under this venv's python, bash as is
    at = next((i for i, w in enumerate(words) if words[0] == "env" and i and "=" not in w), 0)
    if words[at : at + 1] == ["python3"]:
        return [*words[:at], PY, *words[at + 1 :]]
    if words[:1] == ["bash"]:
        return words
    raise ShipError(f"plan checks: job {name} runs {shlex.join(words)}, not python3, env ... python3 or bash")


def steps(repo: Path) -> list[tuple[str, list[str], re.Pattern[str]]]:
    names = lines(run(repo, *JOBS, env=clean_env(PYTHONPATH=str(repo / "factory/ci"))))
    if not names:
        raise ShipError("plan checks: changed_kind names no job that reads a private file")
    found = {w[0]: w[1:] for w in map(shlex.split, lines(run(repo, *JOB_LINES)))}
    if missing := [n for n in names if n not in found]:
        raise ShipError(f"plan checks: check.sh has no job {', '.join(missing)}")
    files = [
        f
        for f in run(repo, "git", "ls-files", "-z", "--", "*test_*.py").split("\0")
        if f and PLAN_SKIP.search((repo / f).read_text(encoding="utf-8", errors="replace"))
    ]
    if not files:
        raise ShipError(f"plan checks: no test file skips without the plan ({PLAN_SKIP.pattern})")
    unit = (PY, "-m", "unittest", "discover", "-b", "-v")
    tests = [(f"plan test {f}", [*unit, "-s", str(Path(f).parent), "-p", Path(f).name], SKIPPED_TEST) for f in files]
    return [(n, job_argv(n, found[n]), SKIPPED_JOB) for n in names] + tests


def why_not(repo: Path, name: str, argv: list[str], skipped: re.Pattern[str]) -> str:
    # why: '' when the step passed; SCHEMATIC_REQUIRED=1 makes a missing plugin a failure, not a skip
    try:
        done = subprocess.run(
            argv, cwd=repo, capture_output=True, text=True, env=clean_env(SCHEMATIC_REQUIRED="1"), timeout=900
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{name}: did not finish: {exc}"
    out = (done.stdout + done.stderr).strip()
    if done.returncode != 0:
        return f"{name} failed ({done.returncode}):\n{out[-3000:]}"
    hit = skipped.search(out)  # why: the whole output, not its tail: a skip line can be early in a long -v run
    return f"{name} skipped a check ({hit.group(0)!r}): is the plan file on this Mac?\n{out[-3000:]}" if hit else ""


def plan_checks(repo: Path, init: Callable[[], None]) -> None:
    # why: raises before the body edit and the push, so a failure changes nothing on GitHub
    with timing_rows.timed("ready-step", "plan-checks"):
        init()
        todo = steps(repo)
        say(f"plan checks on the Mac: {', '.join(n for n, _, _ in todo)}")
        if failed := [w for n, a, s in todo if (w := why_not(repo, n, a, s))]:
            raise ShipError(f"plan checks: {len(failed)} of {len(todo)} failed; no PR opens:\n\n" + "\n\n".join(failed))
        say(f"plan checks: {len(todo)} passed with the plan file")
