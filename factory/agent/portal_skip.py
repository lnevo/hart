#!/usr/bin/env hart-python
"""Skip the status portal's minute build when its inputs did not change: wiki/pipelines/factory-status.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
STATE = "portal-inputs.json"  # why: triage of #2928 finding 8; in the shared cache of --repo, as step timings
SKIP = 3  # why: the exit that tells deploy_hartrailroad.sh --portal to skip the build this minute
# why: under the portal's 5-minute stale mark (ADR-040 point 5); GitHub's PR states, host load and the layout lamps
# why: are read live and seen by no input below, so a build runs at least this often
MAX_AGE_S = 180
MAX_AGE_ENV = "HART_PORTAL_MAX_AGE"
NO_SAMPLE_ENV = "HART_PORTAL_NO_SAMPLE"
GIT_TIMEOUT = 20
# why: git's view of every lane: branch and remote tips (a commit, a fetch, a merge) and the worktree list
GIT_READS = (
    ("refs", ("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/remotes")),
    ("worktrees", ("worktree", "list", "--porcelain")),
)

Run = Callable[..., "subprocess.CompletedProcess[str]"]


def watched(repo: Path) -> dict[str, Path]:
    # why: the local files the work page reads that change with agent work: events, progress notes,
    # why: the network data, the API jobs and ledger, the hook blocks, the report cards' daily run and the rc dumps,
    # why: each from the env name the status build reads it by (headquarters.py, history.py)
    # why: step-timings.tsv is no input: the status build never reads it and make ready appends to it about every minute
    home = Path.home() / ".cache/hart"
    env = os.environ.get
    return {
        "events": events.events_dir(),
        "progress": repo / ".claude/progress",
        "netdata": Path(env("HART_NETDATA") or Path.home() / "dev/net/out/netdata.json"),
        "api-jobs": Path(env("HART_API_JOBS_DIR") or home / "api-jobs"),
        "api-ledger": Path(env("HART_API_LEDGER") or home / "api-jobs/ledger.tsv"),
        "hook-blocks": home / "hooks/blocks.jsonl",
        "report-cards": Path(env("HART_CARDS_DAILY") or home / "report-cards"),
        "rc-dumps": Path(env("HART_RC_DUMPS") or home / "rc/dumps/data"),
    }


# why: the report cards' daily.log takes a "not due" line every minute and no page reads it
SKIPPED_SUFFIXES = (".log",)
# why: work.py logs a host-load sample each minute (check() logs it on a skip), so sample lines are no input
SAMPLE = '"kind": "sample"'


def one_stat(path: Path) -> str:
    try:
        s = path.stat()
    except OSError:  # why: a file that went, or a broken link, is one line; the rest of its folder still counts
        return "gone"
    return f"{s.st_size} {s.st_mtime_ns}"


# why: report-cards/files/ holds the per-file ruff measure cache (about 100000 files); no page reads it, and walking it cost 2.4 s a minute
SKIPPED_TOP = {"report-cards": "files"}


def _walk(path: Path, skip_top: str) -> list[Path]:
    # why: every file under path, as rglob gave them, without the top folder skip_top
    if not skip_top:
        return [p for p in path.rglob("*") if not p.is_dir()]
    found: list[Path] = []
    for top, dirs, names in os.walk(path):
        if top == str(path):
            dirs[:] = [d for d in dirs if d != skip_top]
        found += [Path(top, n) for n in names]
    return found


def stat_line(path: Path, skip_top: str = "") -> str:
    # why: a folder by every file under it (names, sizes and times), less SKIPPED_SUFFIXES and its top folder skip_top; a missing path is a line
    if not path.is_dir():
        return one_stat(path) if path.exists() or path.is_symlink() else "missing"
    try:
        found = sorted(p for p in _walk(path, skip_top) if p.suffix not in SKIPPED_SUFFIXES)
    except OSError as err:
        return f"unreadable {err}"
    return "\n".join(f"{p.relative_to(path)} {one_stat(p)}" for p in found)


def events_line(folder: Path) -> str:
    # why: the newest day file by its lines less the samples, every other file as stat_line has it
    days = sorted(folder.glob("*.jsonl")) if folder.is_dir() else []
    if not days:
        return stat_line(folder)
    try:
        text = days[-1].read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        return f"unreadable {err}"
    kept = "\n".join(line for line in text.splitlines() if SAMPLE not in line)
    older = "\n".join(f"{p.name} {one_stat(p)}" for p in days[:-1])
    friction = stat_line(events.friction_dir(folder))
    return f"{days[-1].name}\n{kept}\n{older}\n{friction}"


def run_git(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=GIT_TIMEOUT)


def fingerprint(repo: Path, files: dict[str, Path], git: Run = run_git) -> dict[str, str]:
    # why: one hash per input; OSError or SubprocessError when git cannot say, and check() then builds
    found: dict[str, str] = {}
    for name, args in GIT_READS:
        done = git(repo, args)
        if done.returncode != 0:
            raise OSError(f"git {args[0]} failed: {done.stderr.strip()[:200]}")
        found[name] = hashlib.sha256(done.stdout.encode()).hexdigest()
    for name, path in files.items():
        line = events_line(path) if name == "events" else stat_line(path, SKIPPED_TOP.get(name, ""))
        found[name] = hashlib.sha256(line.encode()).hexdigest()
    return found


def log_sample(repo: Path) -> None:
    # why: the load history (one sample a minute, work_load.sample) keeps its minutes when the build is skipped
    hartlib.root.use("factory/status")
    import work_load

    events.append("sample", **work_load.sample(repo))


def read_state(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = isinstance(data, dict) and isinstance(data.get("at"), (int, float)) and isinstance(data.get("inputs"), dict)
    return data if ok else None


def max_age() -> float:
    try:
        return float(os.environ.get(MAX_AGE_ENV, MAX_AGE_S))
    except ValueError:
        return MAX_AGE_S


def check(
    repo: Path, state: Path, now: float, git: Run = run_git, sample: Callable[[Path], None] | None = None
) -> tuple[int, str]:
    # why: exit SKIP only when the last recorded build saw the same inputs and is under max_age(); any doubt builds
    pending = state.with_name(state.name + ".pending")
    pending.unlink(missing_ok=True)  # why: done() then records only this run's inputs, never an earlier run's
    try:
        inputs = fingerprint(repo, watched(repo), git)
    except (OSError, subprocess.SubprocessError) as err:
        return 0, f"portal: inputs not read ({err}); building"
    try:
        pending.write_text(json.dumps({"at": now, "inputs": inputs}), encoding="utf-8")
    except OSError as err:
        return 0, f"portal: inputs not saved ({err}); building"
    last = read_state(state)
    if last is None or last["inputs"] != inputs:
        return 0, ""
    age = now - float(last["at"])
    if age < 0 or age >= max_age():
        return 0, ""
    line = f"portal: inputs unchanged since the build {round(age)} s ago, build skipped this minute"
    try:
        (sample or log_sample)(repo)
    except (OSError, ImportError, subprocess.SubprocessError) as err:
        line += f" (host-load sample not written: {err})"
    return SKIP, line


def done(state: Path) -> str:
    # why: after a good upload (or none needed): the inputs check saved before that build become the last build's
    pending = state.with_name(state.name + ".pending")
    if read_state(pending) is None:
        return "portal: no saved inputs to record"
    os.replace(pending, state)
    return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("cmd", choices=("check", "done"))
    ap.add_argument("--state", type=Path, default=None, help="default: STATE in the shared cache of --repo")
    ap.add_argument("--repo", type=Path, default=ROOT, help="the checkout the cron builds from (default this one)")
    args = ap.parse_args(argv)
    args.state = args.state or paths.cache_dir(STATE, args.repo)
    args.state.parent.mkdir(parents=True, exist_ok=True)
    if args.cmd == "done":
        line, code = done(args.state), 0
    else:
        # why: build.py's --no-sample for the skip path; a test sets it so no load probe (an ssh to Windows) runs
        quiet = os.environ.get(NO_SAMPLE_ENV) == "1"
        code, line = check(args.repo, args.state, time.time(), sample=(lambda _r: None) if quiet else log_sample)
    if line:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
