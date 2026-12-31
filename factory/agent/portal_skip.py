#!/usr/bin/env hart-python
"""Skip the status portal's minute build when its inputs did not change: wiki/pipelines/factory-status.md."""

from __future__ import annotations

import argparse
import fcntl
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
from context_monitor import read_dict  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SAMPLING = "portal-sample.lock"
STATE = "portal-inputs.json"  # why: triage of #2928 finding 8; in the shared cache of --repo, as step timings
SKIP = 3  # why: the exit that tells deploy_hartrailroad.sh --portal to skip the build this minute
NETWORK = 4  # why: the exit that tells it to send the network data alone, which the build only copies
# why: under the portal's 5-minute stale mark (ADR-040 point 5); GitHub's PR states, host load and the layout lamps
# why: are read live and seen by no input below, so a build runs at least this often
MAX_AGE_S = 180
MAX_AGE_ENV = "HART_PORTAL_MAX_AGE"
NO_SAMPLE_ENV = "HART_PORTAL_NO_SAMPLE"
GIT_TIMEOUT = 20
# why: what the pages show of git: the remote tips (a push, a fetch, a merge) and which worktrees and branches there are.
# why: a commit that is not pushed shows on no page, so local tips and each worktree's HEAD are left out
GIT_READS = (
    ("refs", ("for-each-ref", "--format=%(refname) %(objectname)", "refs/remotes")),
    ("worktrees", ("worktree", "list", "--porcelain")),
)

Run = Callable[..., "subprocess.CompletedProcess[str]"]


def watched() -> dict[str, list[Path]]:
    # why: the files the status build reads that change with agent work, each from the env name it reads them by
    home = Path.home() / ".cache/hart"
    env = os.environ.get
    jobs = Path(env("HART_API_JOBS_DIR") or home / "api-jobs")
    return {
        "events": sorted(events.events_dir().glob("*.jsonl")),
        "netdata": [Path(env("HART_NETDATA") or Path.home() / "dev/net/out/netdata.json")],
        "api-jobs": [Path(env("HART_API_LEDGER") or jobs / "ledger.tsv"), *sorted(jobs.glob("*/result.json"))],
        "hook-blocks": sorted((home / "hooks").glob("blocks*.jsonl")),
    }


# why: what the statusline and the sample command post is no input: a session's context reading (kind context, and a
# why: lead's note, source statusline) waits for the next build, and a host-load sample is logged each minute
NO_INPUT = ('"kind": "sample"', '"kind": "context"', '"source": "statusline"')


def stat_line(path: Path) -> str:
    try:
        s = path.stat()
    except OSError:  # why: a missing file, or one that went, is one line
        return f"{path} gone"
    return f"{path} {s.st_size} {s.st_mtime_ns}"


def event_lines(day: Path) -> list[str]:
    try:
        lines = day.read_text(encoding="utf-8", errors="replace").splitlines()
        return [ln for ln in lines if not any(mark in ln for mark in NO_INPUT)]
    except OSError as err:
        return [f"unreadable {err}"]


def run_git(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=GIT_TIMEOUT)


def digest(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def fingerprint(repo: Path, files: dict[str, list[Path]], git: Run = run_git) -> dict[str, str]:
    # why: one hash per input; OSError or SubprocessError when git cannot say, and check() then builds
    found: dict[str, str] = {}
    for name, args in GIT_READS:
        done = git(repo, args)
        if done.returncode != 0:
            raise OSError(f"git {args[0]} failed: {done.stderr.strip()[:200]}")
        found[name] = digest([ln for ln in done.stdout.splitlines() if not ln.startswith("HEAD ")])
    for name, its in files.items():
        lines = [stat_line(p) for p in its]
        if name == "events" and its:
            lines[-1:] = [str(its[-1]), *event_lines(its[-1])]
        found[name] = digest(lines)
    return found


def log_sample(repo: Path) -> None:
    # why: beside each minute's run, built or skipped: the Windows box can take 40 s to answer
    hartlib.root.use("factory/status")
    import work_load

    lock = paths.cache_dir(SAMPLING, repo)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("w") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # why: the last minute's sample still goes on; samples never pile up
            return
        try:
            events.append("sample", **work_load.sample(repo))
        except (OSError, subprocess.SubprocessError) as err:
            print(f"portal: sample not written: {err}", file=sys.stderr)


def read_state(path: Path) -> dict | None:
    data = read_dict(path)
    ok = isinstance(data.get("at"), (int, float)) and isinstance(data.get("inputs"), dict)
    return data if ok else None


def max_age() -> float:
    try:
        return float(os.environ.get(MAX_AGE_ENV, MAX_AGE_S))
    except ValueError:
        return MAX_AGE_S


def check(repo: Path, state: Path, now: float, git: Run = run_git) -> tuple[int, str]:
    # why: SKIP or NETWORK only when the last recorded build saw the same inputs, or all but the network data, and is
    # why: under max_age(); any doubt builds
    pending = state.with_name(state.name + ".pending")
    pending.unlink(missing_ok=True)  # why: done() then records only this run's inputs, never an earlier run's
    try:
        files = watched()
        inputs = fingerprint(repo, files, git)
    except (OSError, subprocess.SubprocessError) as err:
        return 0, f"portal: inputs not read ({err}); building"
    try:
        pending.write_text(json.dumps({"at": now, "inputs": inputs}), encoding="utf-8")
    except OSError as err:
        return 0, f"portal: inputs not saved ({err}); building"
    last = read_state(state)
    if last is None or not 0 <= now - float(last["at"]) < max_age():
        return 0, ""
    changed = {name for name in inputs if inputs[name] != last["inputs"].get(name)}
    ago = f"the build {round(now - float(last['at']))} s ago"
    if not changed:
        return SKIP, f"portal: inputs unchanged since {ago}, build skipped this minute"
    if changed == {"netdata"} and files["netdata"][0].is_file():
        # why: the last build's time stays, so the next one is due when it was
        pending.write_text(json.dumps({"at": last["at"], "inputs": inputs}), encoding="utf-8")
        return NETWORK, f"portal: only the network data changed since {ago}, build skipped this minute"
    return 0, ""


def done(state: Path) -> str:
    # why: after a good upload: the inputs check saved before it become the last build's
    pending = state.with_name(state.name + ".pending")
    if read_state(pending) is None:
        return "portal: no saved inputs to record"
    os.replace(pending, state)
    return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("cmd", choices=("check", "done", "sample"))
    ap.add_argument("--state", type=Path, default=None, help="default: STATE in the shared cache of --repo")
    ap.add_argument("--repo", type=Path, default=ROOT, help="the checkout the cron builds from (default this one)")
    args = ap.parse_args(argv)
    if args.cmd == "sample":
        # why: a test sets it so no load probe (an ssh to Windows) runs
        if os.environ.get(NO_SAMPLE_ENV) != "1":
            log_sample(args.repo)
        return 0
    args.state = args.state or paths.cache_dir(STATE, args.repo)
    args.state.parent.mkdir(parents=True, exist_ok=True)
    if args.cmd == "done":
        line, code = done(args.state), 0
    else:
        code, line = check(args.repo, args.state, time.time())
    if line:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
