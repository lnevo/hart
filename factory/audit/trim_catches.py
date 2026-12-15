#!/usr/bin/env hart-python
"""Catches per check step for repo-trim F0: wiki/projects/repo-trim.md, "F0 to F3"."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import NamedTuple
from datetime import date, datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/audit")
import manifest_base
import timings
import trim_factory

CACHE = Path.home() / ".cache/hart/trim/f0"
# why: check.sh prints "--- <job> FAILED (<s>s)" per failed job, "EARLY FAILURE: <job> FAILED" for one that ends early
FAIL_LINE = re.compile(r"(?:--- |EARLY FAILURE: )(\S+)[^\n]*? FAILED \(")
TIMESTAMP = re.compile(r"^\S+Z ")
OLD_HEAD = re.compile(r"--- ([\w.-]+)")
OLD_FAIL = re.compile(
    r"^(?:FAIL\b|FAILED|CHECK FAILED|ERROR\b|Traceback|STOP:)|is out of date|\b[1-9]\d* problem\(s\)|\bnot current\b"
)
GUARDS = "guards"
STATIC = "static"
PAGES = 10


@dataclass(frozen=True)
class Run:
    id: int
    branch: str
    sha: str
    created: str
    conclusion: str
    prs: tuple[int, ...]


def run_out(argv: list[str], cwd: Path) -> str | None:
    p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    return p.stdout if p.returncode == 0 else None


def gh(path: str, cwd: Path, raw: bool = False) -> str | None:
    argv = ["gh", "api", *(["--allow-escape-sequences"] if raw else []), path]
    for attempt in range(3):
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
        if p.returncode == 0:
            return p.stdout
        if "rate limit" not in p.stderr.lower():
            return None
        time.sleep(30 * (attempt + 1))
    return None


# why: the runs API answers at most 1,000 runs per filtered query, so the window goes a week at a time
def windows(today: date, days: int, width: int = 7) -> list[tuple[str, str]]:
    out, end = [], today
    start_all = today - timedelta(days=days)
    while end > start_all:
        start = max(start_all, end - timedelta(days=width - 1))
        out.append((start.isoformat(), end.isoformat()))
        end = start - timedelta(days=1)
    return out


def slim(r: dict) -> dict:
    return {
        "id": r["id"], "name": r.get("name"), "branch": r.get("head_branch") or "", "sha": r.get("head_sha") or "",
        "created": r.get("created_at") or "", "conclusion": r.get("conclusion") or "",
        "prs": [p["number"] for p in r.get("pull_requests") or []],
    }  # fmt: skip


# why: a red run on main is a catch too when the next push to main fixes a file the step reads (F2)
MAIN = "main"
QUERIES = ("event=pull_request", f"event=push&branch={MAIN}")


def fetch_runs(root: Path, days: int) -> list[dict]:
    seen: dict[int, dict] = {}
    for query in QUERIES:
        for a, b in windows(date.today(), days):
            fetch_window(root, f"{query}&created={a}..{b}", seen)
    return sorted(seen.values(), key=lambda r: r["created"])


def fetch_window(root: Path, query: str, seen: dict[int, dict]) -> None:
    for page in range(1, PAGES + 1):
        body = gh(f"repos/{{owner}}/{{repo}}/actions/runs?{query}&per_page=100&page={page}", root)
        rows = json.loads(body).get("workflow_runs", []) if body else []
        seen.update((r["id"], slim(r)) for r in rows)
        if len(rows) < 100:
            break


def collect(root: Path, cache: Path, days: int) -> None:
    (cache / "jobs").mkdir(parents=True, exist_ok=True)
    (cache / "logs").mkdir(exist_ok=True)
    runs = fetch_runs(root, days)
    (cache / "runs.json").write_text(json.dumps(runs, indent=1) + "\n", encoding="utf-8")
    for r in runs:
        if r["name"] != "check" or r["conclusion"] != "failure":
            continue
        jobs_file = cache / "jobs" / f"{r['id']}.json"
        if not jobs_file.is_file():
            body = gh(f"repos/{{owner}}/{{repo}}/actions/runs/{r['id']}/jobs?per_page=100", root)
            if body is None:
                continue
            jobs_file.write_text(body, encoding="utf-8")
        jobs = json.loads(jobs_file.read_text(encoding="utf-8")).get("jobs", [])
        for j in log_jobs(jobs):
            log = cache / "logs" / f"{j['id']}.txt"
            if not log.is_file():
                body = gh(f"repos/{{owner}}/{{repo}}/actions/jobs/{j['id']}/logs", root, raw=True)
                if body is not None:
                    log.write_text(body, encoding="utf-8")


# why: shard jobs run check.sh and `check` only sums them up; an older run's one `check` job ran check.sh itself
def log_jobs(jobs: list[dict]) -> list[dict]:
    sharded = any(str(j.get("name", "")).startswith("check shard") for j in jobs)
    ran = (lambda n: n.startswith("check shard")) if sharded else (lambda n: n == "check")
    return [j for j in jobs if j.get("conclusion") == "failure" and ran(str(j.get("name", "")))]


def failed_steps(log: str) -> set[str]:
    names = set(FAIL_LINE.findall(log))
    if not names:
        return old_failed_steps(log)
    if STATIC in names and (inside := old_failed_steps(static_block(log))):
        names = names - {STATIC} | inside
    return names


# why: the static job ran its steps under "--- <step>" heads up to "--- stamps (static):" with no per-step result
def static_block(log: str) -> str:
    start = log.find(f"--- {STATIC} FAILED (")
    end = log.find(f"--- stamps ({STATIC}):", start)
    return "" if start < 0 else log[log.find("\n", start) + 1 : end if end > 0 else len(log)]


# why: an older check.sh printed "--- <job>" heads and no FAILED line; a section with a failure line failed
def old_failed_steps(log: str) -> set[str]:
    out, job = set(), ""
    for line in log.splitlines():
        text = TIMESTAMP.sub("", line, count=1)
        if m := OLD_HEAD.fullmatch(text):
            job = m.group(1)
        elif job and OLD_FAIL.search(text):
            out.add(job)
    return out


def run_failures(cache: Path, run_id: int) -> set[str] | None:
    jobs_file = cache / "jobs" / f"{run_id}.json"
    if not jobs_file.is_file():
        return None
    jobs = json.loads(jobs_file.read_text(encoding="utf-8")).get("jobs", [])
    logged = log_jobs(jobs)
    out = {str(j.get("name")) for j in jobs if j.get("conclusion") == "failure" and j not in logged}
    out -= {"check"}
    for j in logged:
        log = cache / "logs" / f"{j['id']}.txt"
        if log.is_file():
            out |= failed_steps(log.read_text(encoding="utf-8", errors="replace"))
    return out or None


# why: checks.toml leaves out the code a script imports, so the files beside the script stand for it
def step_reads(step: dict, quiet: bool = True) -> list[str]:
    cmd = [w for w in step.get("cmd", []) if isinstance(w, str) and "/" in w and w.endswith((".py", ".sh"))]
    inputs = [
        i if isinstance(i, str) else i.get("path", "") for i in (*step.get("inputs", []), *step.get("outputs", []))
    ]
    programs = [g for v in (step.get("programs") or {}).values() for g in v]
    near = [w.rsplit("/", 1)[0] + "/*" for w in cmd]
    hidden = step.get("quiet_inputs", []) if quiet else []
    return [p for p in (*cmd, *near, *inputs, *hidden, *programs) if p]


def reads(globs: Iterable[str], path: str) -> bool:
    return any(manifest_base.glob_regex(g).fullmatch(path) or path.startswith(g.rstrip("/") + "/") for g in globs)


def branch_changes(root: Path, a: str, b: str) -> list[str] | None:
    # why: first parent and no merges leave out main merged into the branch, which is not the branch's fix
    cmd = ["git", "log", "--first-parent", "--no-merges", "--name-only", "--format=", f"{a}..{b}"]
    out = run_out(cmd, root)
    if out is None:
        body = gh(f"repos/{{owner}}/{{repo}}/compare/{a}...{b}", root)
        return [f["filename"] for f in json.loads(body).get("files", [])] if body else None
    return [p for p in out.splitlines() if p]


class Steps(NamedTuple):
    pr: dict[str, list[str]]
    main: dict[str, list[str]]


def catches(
    runs: list[Run],
    failures: Callable[[int], set[str] | None],
    reads_by_step: dict[str, list[str]] | Steps,
    changes: Callable[[str, str], list[str] | None],
    moved: dict[str, str],
) -> dict:
    steps, main_steps = reads_by_step if isinstance(reads_by_step, Steps) else (reads_by_step, reads_by_step)
    by_branch: dict[str, list[Run]] = {}
    for r in sorted(runs, key=lambda r: r.created):
        by_branch.setdefault(r.branch, []).append(r)
    out: dict[str, dict] = {}
    unread: list[int] = []
    for branch, rs in by_branch.items():
        done: set[tuple[str, str]] = set()
        # why: the next run on main follows any later merge, so a scanner's quiet_inputs (every .py) would match it
        own = main_steps if branch == MAIN else steps
        for i, r in enumerate(rs):
            if r.conclusion != "failure":
                continue
            names = failures(r.id)
            if names is None:
                unread.append(r.id)
                continue
            nxt = next((x for x in rs[i + 1 :] if x.sha != r.sha), None)
            files = None if nxt is None else changes(r.sha, nxt.sha)
            files = [trim_factory.today_name(p, moved) for p in files or []]
            for n in names - {x for s, x in done if s == r.sha}:
                done.add((r.sha, n))
                row = out.setdefault(n, {"failures": 0, "catches": 0, "prs": []})
                row["failures"] += 1
                if n in own and files and any(reads(own[n], p) for p in files):
                    row["catches"] += 1
                    row["prs"].append(r.prs[0] if r.prs else branch)
    return {"steps": out, "unread_runs": sorted(unread)}


def local_catches(log: Path | None, since: str = "") -> dict[str, dict[str, int]]:
    """Failed runs per step in the local step-timings log, by where they ran (ready, static, check.sh; older lines: unknown)."""
    out: dict[str, dict[str, int]] = {}
    if log is None or not log.is_file():
        return out
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        cols = line.split("\t")
        if len(cols) < 5 or cols[1] != "check" or cols[4] != "failed" or cols[0] < since:
            continue
        via = cols[7] if len(cols) == 8 and cols[7] else "unknown"
        row = out.setdefault(cols[2], {})
        row[via] = row.get(via, 0) + 1
    return out


def load_steps(root: Path, quiet: bool = True) -> dict[str, list[str]]:
    rows = tomllib.loads((root / "factory/pipeline/checks.toml").read_text(encoding="utf-8")).get("step", [])
    return {s["name"]: step_reads(s, quiet) for s in rows}


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--offline", action="store_true", help="read the cache only; fetch nothing")
    args = ap.parse_args(argv)
    if not args.offline:
        collect(root, args.cache, args.days)
    rows = json.loads((args.cache / "runs.json").read_text(encoding="utf-8"))
    runs = [Run(r["id"], r["branch"], r["sha"], r["created"], r["conclusion"], tuple(r["prs"]))
            for r in rows if r["name"] == "check"]  # fmt: skip
    result = catches(runs, lambda i: run_failures(args.cache, i), Steps(load_steps(root), load_steps(root, quiet=False)),
                     lambda a, b: branch_changes(root, a, b), trim_factory.renames(root, args.days + 7))  # fmt: skip
    result |= {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"), "days": args.days,
        "local_failures": local_catches(timings.default_log(), (date.today() - timedelta(days=args.days)).isoformat()),
        "runs": len(runs), "failed_runs": sum(r.conclusion == "failure" for r in runs),
    }  # fmt: skip
    (args.cache / "catches.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{args.cache / 'catches.json'}: {len(result['steps'])} job names, {len(result['unread_runs'])} runs unread")
    return 0


if __name__ == "__main__":
    sys.exit(main())
