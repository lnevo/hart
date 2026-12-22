#!/usr/bin/env hart-python
"""The job-timings check (R75): docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/audit")
from ratchet_base import BaseError, resolve, texts

ROOT = hartlib.root.REPO_ROOT
JOBS = "factory/ci/job_timings.toml"
# why: a code line calling step_timings.sh's functions or run_progress (the log's two writers) times a job; a comment does not
TIMED = re.compile(r"^(?!\s*#).*?(?:\bstep_timings_\w+|\brun_progress\.\w)", re.M)
# why: so does a call of a row writer of tools/hosts/deploy/timing.sh (the deploy scripts' wrapper of step_timings.sh:
# why: deploy_phase, deploy_phase_end, deploy_row, deploy_whole): the word as a command, at the start of a line or after
# why: ; { ( & | then do else, with no # before it on the line. An assignment, a definition, a quoted word, a comment
# why: or sourcing timing.sh alone writes no row.
DEPLOY_CALL = re.compile(
    r"^[^#\n]*?(?:^|[;{(&|]|\bthen|\bdo|\belse)\s*deploy_(?:phase|phase_end|row|whole)(?=[ \t;]|$)", re.M
)

FIELDS = {"name", "script", "when", "untimed"}


class JobsError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    name: str
    script: str
    when: str
    untimed: str = ""


@dataclass(frozen=True)
class Jobs:
    jobs: tuple[Job, ...]
    unprofiled: tuple[str, ...]


def parse(text: str, where: str) -> Jobs:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise JobsError(f"{where}: {err}") from err
    extra = set(data) - {"job", "unprofiled"}
    if extra:
        raise JobsError(f"{where}: unknown keys {sorted(extra)}")
    raw, names = data.get("job", []), data.get("unprofiled", [])
    if not isinstance(raw, list) or not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise JobsError(f"{where}: job is a list of tables and unprofiled a list of names")
    jobs = []
    for entry in raw:
        if not isinstance(entry, dict) or not {"name", "script", "when"} <= set(entry) <= FIELDS:
            raise JobsError(
                f"{where}: each [[job]] has name, script, when and an optional untimed, nothing else: {entry!r}"
            )
        if not all(isinstance(v, str) and v.strip() for v in entry.values()):
            raise JobsError(f"{where}: a [[job]] field is empty or not text: {entry!r}")
        jobs.append(Job(entry["name"], entry["script"], entry["when"], entry.get("untimed", "")))
    return Jobs(tuple(jobs), tuple(names))


def untimed(root: Path, jobs: Jobs) -> tuple[list[str], list[str]]:
    out, problems = [], []
    for job in jobs.jobs:
        try:
            text = (root / job.script).read_text(encoding="utf-8", errors="replace")
        except OSError:
            problems.append(f"{job.name}: no file {job.script}")
            continue
        # why: a job whose run takes a path of its script that writes no row (the portal cron) is untimed whatever
        # why: the script's text holds; marking it keeps it on unprofiled, which only shrinks
        if job.untimed or not (TIMED.search(text) or DEPLOY_CALL.search(text)):
            out.append(job.name)
    return out, problems


def problems(root: Path, base: str) -> list[str]:
    try:
        now_text = (root / JOBS).read_text(encoding="utf-8")
    except OSError as err:
        raise JobsError(f"cannot read {JOBS}: {err}") from err
    now = parse(now_text, JOBS)
    try:
        old_text = texts(root, base, [JOBS])[JOBS]
    except BaseError as err:
        raise JobsError(str(err)) from err
    names = [j.name for j in now.jobs]
    out = [f"{n}: listed more than once" for n in sorted({n for n in names if names.count(n) > 1})]
    out += [
        f"{n}: listed more than once in unprofiled" for n in sorted(set(now.unprofiled)) if now.unprofiled.count(n) > 1
    ]
    missing, found = untimed(root, now)
    out += found
    listed = set(now.unprofiled)
    out += [
        f"{n}: records no step timings (R75); time its steps with step_timings.sh or run_progress"
        for n in missing
        if n not in listed
    ]
    out += [f"{n}: in unprofiled but no [[job]] has that name" for n in sorted(listed - set(names))]
    out += [
        f"{n}: records step timings now; take it off unprofiled" for n in sorted(listed & set(names) - set(missing))
    ]
    # why: the file is new at the base of the PR that adds it; the list may only shrink from then on
    if old_text is not None:
        before = set(parse(old_text, f"{JOBS} at {base[:12]}").unprofiled)
        out += [f"{n}: added to unprofiled; the list only shrinks (R75)" for n in sorted(listed - before)]
    return out


def main() -> int:
    try:
        base = resolve(ROOT)
    except BaseError as err:
        print(f"FAIL {err}")
        return 2
    try:
        found = problems(ROOT, base)
    except JobsError as err:
        print(f"FAIL {err}")
        return 1
    for line in found:
        print(f"FAIL {line}")
    if not found:
        print(f"OK: {JOBS} lists every job; none untimed beyond the unprofiled list since {base[:12]}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
