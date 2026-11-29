#!/usr/bin/env python3
"""The run page's view of a tools/check.sh run in GitHub Actions: a table of its jobs and an annotation per failure.

    job_summary.py JOBS RESULTS --wall SECONDS

JOBS is check.sh's job folder (<n>.time holds job n's seconds, <n>.log its output); RESULTS has one line per queued
job in queue order, "<name>\\t<passed|failed|skipped>", so line n is job n. check.sh's collect() calls this at its end,
in CI only. With GITHUB_STEP_SUMMARY set, it appends a Markdown table to that file (failed jobs first, then passed,
the skipped ones as one count line, then the totals and the wall time SECONDS), and prints one
`::error title=check.sh job <name> failed::<lines>` workflow command per failed job, with the first lines of its log
that name a failure (or its last lines when none does). Without GITHUB_STEP_SUMMARY it writes nothing. A summary file
it cannot write is said on stderr and the annotations still print; it exits 0. Unusable input (a RESULTS line that is
not a name and a status, no JOBS folder) exits 2 with the reason; check.sh says so on stderr and goes on.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

STATUSES = ("failed", "passed", "skipped")
# a line that names a failure (whole words: not error_count); the annotation takes the first MAX_LINES of them
FAILURE = re.compile(r"\b(?:FAIL\w*|ERROR|Error|error|errors|STOP|Traceback|not current|stale)\b")
# a count of none ("0 errors", "failures=0") names no failure
NO_FAILURE = re.compile(r"\b0 (?:errors?|failures?|failed)\b|\b(?:errors|failures|failed)=0\b", re.IGNORECASE)
MAX_LINES = 3
MAX_CHARS = 300
STAMPS_HEAD = "--- stamps ("     # check.sh appends a job's stamp lines under this heading, after its own output


class SummaryInputError(Exception):
    """The job folder or the results file cannot be used."""


class Job(NamedTuple):
    n: int                   # its place in the queue: <n>.log, <n>.time
    name: str
    status: str
    seconds: int | None      # None: no <n>.time (a skipped job, or one killed before it finished)


def read_jobs(jobs: Path, results: Path) -> list[Job]:
    """The queued jobs, in queue order, with their seconds."""
    if not jobs.is_dir():
        raise SummaryInputError(f"{jobs}: no such job folder")
    try:
        lines = results.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise SummaryInputError(f"{results}: cannot read the results ({e})") from e
    out = []
    for n, line in enumerate(line for line in lines if line):
        name, sep, status = line.rpartition("\t")
        if not sep or not name or status not in STATUSES:
            raise SummaryInputError(f"{results}: line {n + 1} is not '<name>\\t<{'|'.join(STATUSES)}>': {line!r}")
        out.append(Job(n, name, status, read_seconds(jobs / f"{n}.time")))
    return out


def read_seconds(path: Path) -> int | None:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not text.isdigit():
        raise SummaryInputError(f"{path}: {text!r} is not a number of seconds")
    return int(text)


def names_failure(line: str) -> bool:
    """Whether the line names a failure once its counts of none are taken out ("3 errors, 0 failed" still does)."""
    return bool(FAILURE.search(NO_FAILURE.sub("", line)))


def failure_lines(log: str) -> list[str]:
    """The lines of a failed job's log that say why: the first ones that name a failure in its own output, else in
    its stamp lines (a declaration audit fails a job there), else the last lines of its own output."""
    lines = [line.strip() for line in log.splitlines()]
    cut = next((i for i, line in enumerate(lines) if line.startswith(STAMPS_HEAD)), len(lines))
    own = [line for line in lines[:cut] if line]
    picked = ([line for line in own if names_failure(line)]
              or [line for line in lines[cut:] if names_failure(line)]
              or own[-MAX_LINES:])
    return [line if len(line) <= MAX_CHARS else line[:MAX_CHARS - 3] + "..." for line in picked[:MAX_LINES]]


def escape_data(text: str) -> str:
    """A workflow command's message, as GitHub's toolkit escapes it (escapeData)."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    """A workflow command's property value, such as title= (the toolkit's escapeProperty)."""
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def annotation(job: Job, log: str) -> str:
    lines = failure_lines(log) or ["(no output)"]
    return f"::error title={escape_property(f'check.sh job {job.name} failed')}::{escape_data(chr(10).join(lines))}"


def cell(text: str) -> str:
    """Text for one Markdown table cell."""
    return " ".join(text.split()).replace("|", "\\|")


def summary(jobs: list[Job], wall: int) -> str:
    counts = {s: sum(1 for j in jobs if j.status == s) for s in STATUSES}
    head = ", ".join(f"{counts[s]} {s}" for s in STATUSES)
    out = [f"### check.sh: {head}", ""]
    shown = [j for s in ("failed", "passed") for j in jobs if j.status == s]
    if shown:
        out += ["| Job | Result | Seconds |", "|---|---|---:|"]
        for j in shown:
            result = "**failed**" if j.status == "failed" else j.status
            out.append(f"| {cell(j.name)} | {result} | {'?' if j.seconds is None else j.seconds} |")
        out.append("")
    skipped = [j.name for j in jobs if j.status == "skipped"]
    if skipped:
        out += [f"<details><summary>{len(skipped)} jobs skipped</summary>", "",
                ", ".join(cell(n) for n in skipped), "", "</details>", ""]
    summed = sum(j.seconds or 0 for j in jobs)
    out.append(f"{len(jobs)} jobs: {head}; {summed} s of job time summed; check.sh wall time {wall} s "
               f"({wall // 60}:{wall % 60:02d}).")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("jobs", type=Path)
    ap.add_argument("results", type=Path)
    ap.add_argument("--wall", type=int, required=True, help="check.sh's run time so far, in seconds")
    args = ap.parse_args(argv)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if not target:
        return 0
    try:
        jobs = read_jobs(args.jobs, args.results)
        logs = {j.n: read_log(args.jobs / f"{j.n}.log") for j in jobs if j.status == "failed"}
    except SummaryInputError as e:
        print(f"job_summary.py: {e}", file=sys.stderr)
        return 2
    try:
        with open(target, "a", encoding="utf-8") as f:
            f.write(summary(jobs, args.wall))
    except OSError as e:
        print(f"job_summary.py: cannot write the step summary {target} ({e}); the annotations still follow",
              file=sys.stderr)
    for j in jobs:
        if j.status == "failed":
            print(annotation(j, logs[j.n]))
    return 0


def read_log(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""      # a job killed before it wrote any output; annotation() says "(no output)"
    except OSError as e:
        raise SummaryInputError(f"{path}: cannot read the job's log ({e})") from e


if __name__ == "__main__":
    sys.exit(main())
