#!/usr/bin/env python3
"""make takeover from the main checkout ships the Coordinator line itself (wiki/projects/process-reset.md, P-L46)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/ops", root=hartlib.root.find_root(__file__))
import lanes  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_JOB_LOGS") or Path.home() / ".cache/hart/jobs")
BRANCH_PREFIX = "agent/claude/takeover-"
STAMP = "%Y%m%d-%H%M%S"
PR_LINE = re.compile(r"^PR #(\d+) ", re.M)
GH_TIMEOUT = 60


class ShipError(Exception):
    pass


def topic(slug: str, at: datetime) -> str:
    return f"takeover-{slug}-{at:{STAMP}}"


def stamp_of(branch: str, slug: str) -> str:
    m = re.fullmatch(re.escape(f"{BRANCH_PREFIX}{slug}-") + r"(\d{8}-\d{6})", branch)
    return m.group(1) if m else ""


def body(slug: str, name: str, at: datetime, earlier: list[int]) -> str:
    lines = [
        f"Lane Takeover-{at:%Y%m%d%H%M%S} of wiki/projects/{slug}.md: {name} takes over as coordinator.",
        "",
        f"`make takeover PROJECT={slug}` ran in the main checkout at {at:%Y-%m-%d %H:%M}. Its background job "
        f"(tools/agent/takeover_ship.py) wrote the page's `Coordinator:` line here and arms auto-merge with land.py.",
        "",
        "Two takeovers that race: the later one wins. This job closes every open takeover PR of the project with an "
        "earlier stamp once this PR is open; a later one still open closes this PR instead.",
    ]
    if earlier:
        lines += ["", "Supersedes " + ", ".join(f"#{n}" for n in earlier) + ": closed once this PR is open."]
    return "\n".join(lines) + "\n"


def default_gh(args: list[str]) -> str:
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as err:
        raise ShipError(f"gh {' '.join(args[:2])} failed: {err}") from err
    if done.returncode != 0:
        raise ShipError(f"gh {' '.join(args[:2])} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def default_worktree(name: str) -> Path:
    import worktrees  # why: imported here, so lanes.py and the tests load no git helpers they do not run

    try:
        return worktrees.new(name, "claude")
    except Exception as err:  # why: WorktreeError or a git failure; either stops the job before any write
        raise ShipError(f"make wt's worktree {name} was not made: {err}") from err


def default_ready(tree: Path, title: str, body_file: Path, files: str) -> str:
    cmd = [sys.executable, str(tree / "tools/agent/ready.py"), "--title", title, "--body-file", str(body_file)]
    done = subprocess.run([*cmd, "--files", files], cwd=tree, capture_output=True, text=True)
    out = done.stdout + done.stderr
    print(out.rstrip(), flush=True)
    if done.returncode != 0:
        raise ShipError(f"make ready failed in {tree} (exit {done.returncode}); fix it there and run make ready again")
    return out


def default_land(number: int) -> int:
    return subprocess.run([sys.executable, str(ROOT / "tools/agent/land.py"), str(number)], cwd=ROOT).returncode


@dataclass
class Steps:
    gh: Callable[[list[str]], str] = default_gh
    worktree: Callable[[str], Path] = default_worktree
    ready: Callable[[Path, str, Path, str], str] = default_ready
    land: Callable[[int], int] = default_land


def takeover_prs(slug: str, steps: Steps) -> dict[int, str]:
    try:
        found = json.loads(
            steps.gh(["pr", "list", "--state", "open", "--limit", "200", "--json", "number,headRefName"])
        )
    except ValueError as err:
        raise ShipError(f"gh pr list gave no JSON: {err}") from err
    return {
        int(p["number"]): s
        for p in found
        if isinstance(p, dict) and (s := stamp_of(str(p.get("headRefName") or ""), slug))
    }


def close(number: int, winner: int, steps: Steps) -> None:
    steps.gh(["pr", "close", str(number), "--comment", f"Superseded by #{winner}: a later takeover of the project."])


def run(slug: str, name: str, at: datetime, steps: Steps | None = None) -> int:
    steps = steps or Steps()
    mine_stamp = f"{at:{STAMP}}"
    rel = f"{lanes.PROJECTS}/{slug}.md"
    earlier = sorted(n for n, s in takeover_prs(slug, steps).items() if s < mine_stamp)
    tree = steps.worktree(topic(slug, at))
    print(f"worktree {tree}", flush=True)
    page = tree / rel
    page.write_text(lanes.set_coordinator_line(page.read_text(encoding="utf-8"), name, at), encoding="utf-8")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(body(slug, name, at, earlier))
    try:
        out = steps.ready(tree, f"{slug}: {name} takes over as coordinator", Path(f.name), rel)
    finally:
        Path(f.name).unlink(missing_ok=True)
    m = PR_LINE.search(out)
    if not m:
        raise ShipError("make ready printed no PR number; see the lines above")
    number = int(m.group(1))
    print(f"takeover PR #{number}", flush=True)
    others = {n: s for n, s in takeover_prs(slug, steps).items() if n != number}
    later = sorted(n for n, s in others.items() if s > mine_stamp)
    if later:
        close(number, later[-1], steps)
        print(f"PR #{number} closed: #{later[-1]} is a later takeover of {slug}; nothing landed", flush=True)
        return 0
    for n in sorted(n for n, s in others.items() if s <= mine_stamp):
        try:
            close(n, number, steps)
        except ShipError as err:  # why: an earlier PR that merged or closed since the list still lets this PR land
            print(f"#{n} not closed ({err}); landing #{number} anyway", flush=True)
            continue
        print(f"closed #{n}: an earlier takeover of {slug}, superseded by #{number}", flush=True)
    code = steps.land(number)
    print(f"land.py {number} exit {code}" + ("; make land-wait PR=" + str(number) + " waits" if code == 0 else ""))
    return code


def start(
    slug: str, name: str, at: datetime, log_dir: Path = LOG_DIR, spawn: Callable[..., Any] = subprocess.Popen
) -> str:
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"{topic(slug, at)}.log"
    with log.open("w", encoding="utf-8") as out:
        out.write(f"takeover of {slug} by {name} at {at.isoformat()}\n")
        out.flush()
        args = ["run", "--project", slug, "--name", name, "--at", at.isoformat()]
        proc = spawn(
            [sys.executable, str(Path(__file__).resolve()), *args],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return (
        f"  page line: a background job (PID {proc.pid}) makes worktree {topic(slug, at)}, writes it, ships it with "
        f"make ready and lands it; log: {log}"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="the background job (lanes.py takeover starts it)")
    r.add_argument("--project", required=True)
    r.add_argument("--name", required=True)
    r.add_argument("--at", required=True, help="the coordinator event's time, ISO 8601")
    args = ap.parse_args(argv)
    try:
        at = datetime.fromisoformat(args.at).astimezone()
        code = run(lanes.require_project(args.project), args.name, at)
    except (ValueError, OSError, lanes.LaneError, ShipError) as err:
        print(f"takeover_ship: {err}", flush=True)
        return 1
    print(f"takeover of {args.project} ended with exit {code}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
