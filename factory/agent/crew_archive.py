#!/usr/bin/env hart-python
"""Moves the comments of PR #2780 (the Engineers' record) that nobody needs any more to ARCHIVE, then deletes them there."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import clear_engineer as crew  # noqa: E402
import engineer  # noqa: E402

ARCHIVE = Path.home() / ".local/share/hart/crew-channel-archive/pr2780-comments.jsonl"
COMMENTS = f"repos/{engineer.OWNER}/{engineer.REPO}/issues"
KEEP = timedelta(days=2)
MOST = 200  # why: with PAUSE this ends well inside housekeeping's 600 s for a step
PAUSE = 1.2  # why: GitHub's secondary rate limit asks for a second or more between writes
BAD = (OSError, ValueError, LookupError, TypeError, subprocess.SubprocessError)

Run = Callable[..., Any]
Raw = dict[str, Any]  # why: a comment as the REST API gives it; it is archived whole


def gh(run: Run, *args: str) -> str:
    done = run(["gh", "api", *args], capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise OSError(f"gh exit {done.returncode}: {done.stderr.strip()[:200]}")
    text: str = done.stdout
    return text


def shaped(raw: Raw) -> Raw:
    # why: clear_engineer reads comments in the shape of GitHub's GraphQL
    return {"id": raw["id"], "author": raw["user"], "body": raw["body"] or "", "createdAt": raw["created_at"]}


def open_jobs(comments: list[Raw]) -> set[int]:
    """The jobs with no JOB n RESULT, or with a brief, an order or an ACK after the last one."""
    asked: dict[int, str] = {}
    done: dict[int, str] = {}
    for c in comments:
        line, at = crew.first_line(c), c["createdAt"]
        results = {crew.result_job(name, c) for name in engineer.NAMES if crew.concerns(name, c)} - {None}
        for job in results:
            done[job] = max(at, done.get(job, ""))
        for job in crew.jobs_in(line):
            asked.setdefault(job, "")
        own = crew.JOB.search(line)  # why: "JOB 94 ACK: JOB 88 is finished" does not open JOB 88 again
        if own and not results and (crew.AN_ORDER.search(line) or crew.ACK.search(line)):
            for job in crew.jobs_in(own[0]):
                asked[job] = max(at, asked[job])
    return {job for job, at in asked.items() if job not in done or at > done[job]}


def old_ones(live: list[Raw], archived: list[Raw], now: datetime) -> list[Raw]:
    """The comments to move, oldest first."""
    comments = [shaped(raw) for raw in live]
    needed = {c["id"] for name in engineer.NAMES if (c := crew.newest(name, comments))}
    # why: a job's RESULT may have gone in an earlier run, before a later comment that names the job
    still_open = open_jobs(comments + [shaped(raw) for raw in archived])
    needed |= {c["id"] for c in comments if still_open.intersection(crew.jobs_in(crew.first_line(c)))}
    before = f"{now - KEEP:%Y-%m-%dT%H:%M:%SZ}"
    old = [raw for raw in live if raw["id"] not in needed and max(raw["created_at"], raw["updated_at"]) < before]
    return sorted(old, key=lambda raw: raw["created_at"])


def read_archive(path: Path) -> list[Raw]:
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding="utf-8").split("\n"):
        try:
            raw = json.loads(line)
            shaped(raw), raw["updated_at"]
        except (ValueError, LookupError, TypeError):
            continue  # why: a line cut off by a crash is not in the archive; its comment is written again
        found.append(raw)
    return found


def version(raw: Raw) -> tuple[int, str]:
    return raw["id"], raw["updated_at"]  # why: a comment edited since it was archived is archived again


def save(path: Path, comments: list[Raw]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        # why: the leading newline ends a line that a crash cut off; read_archive passes over an empty line
        out.write("\n" + "".join(json.dumps(raw) + "\n" for raw in comments))
        out.flush()
        os.fsync(out.fileno())


def prune(now: datetime, dry: bool, run: Run = subprocess.run, archive: Path = ARCHIVE) -> bool:
    gone = 0
    try:
        pages = json.loads(gh(run, "--paginate", "--slurp", f"{COMMENTS}/2780/comments?per_page=100"))
        live = [raw for page in pages for raw in page]
        archived = read_archive(archive)
        old = old_ones(live, archived, now)
        batch = old[:MOST]
        if dry:
            print(
                f"PR #2780: would archive and delete {len(batch)} comments (of {len(old)} old ones, at most {MOST} a"
                f" run), keep {len(live) - len(old)}"
            )
            return True
        if not batch:
            return True
        have = {version(raw) for raw in archived}
        if new := [raw for raw in batch if version(raw) not in have]:
            save(archive, new)
            have = {version(raw) for raw in read_archive(archive)}
        for raw in batch:
            if version(raw) not in have:
                raise ValueError(f"comment {raw['id']} is not in {archive}")
            gh(run, "-X", "DELETE", f"{COMMENTS}/comments/{raw['id']}")
            gone += 1
            time.sleep(PAUSE)
    except BAD as err:
        print(f"PR #2780: stopped after {gone} deleted, the next run goes on ({type(err).__name__}: {err})")
        return False
    print(f"PR #2780: archived and deleted {gone} comments, {len(old) - gone} old ones left for the next run")
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="say how many would go, change nothing")
    return 0 if prune(datetime.now(UTC), ap.parse_args(argv).dry_run) else 1


if __name__ == "__main__":
    sys.exit(main())
