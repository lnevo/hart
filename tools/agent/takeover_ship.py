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
from typing import Any, Literal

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
TITLE = re.compile(r"^\S+: (.+) takes over as coordinator$")
GH_TIMEOUT = 60


class ShipError(Exception):
    pass


def topic(slug: str, at: datetime) -> str:
    return f"takeover-{slug}-{at:{STAMP}}"


def stamp_of(branch: str, slug: str) -> str:
    m = re.fullmatch(re.escape(f"{BRANCH_PREFIX}{slug}-") + r"(\d{8}-\d{6})", branch)
    return m.group(1) if m else ""


@dataclass(frozen=True)
class TakeoverPr:
    stamp: str
    state: Literal["OPEN", "MERGED", "CLOSED"]
    name: str


def title(slug: str, name: str) -> str:
    return f"{slug}: {name} takes over as coordinator"


def body(slug: str, name: str, at: datetime, earlier: list[int]) -> str:
    lines = [
        f"Lane Takeover-{at:%Y%m%d%H%M%S} of wiki/projects/{slug}.md: {name} takes over as coordinator.",
        "",
        f"`make takeover PROJECT={slug}` ran in the main checkout at {at:%Y-%m-%d %H:%M}. Its background job "
        f"(tools/agent/takeover_ship.py) wrote the page's `Coordinator:` line here and arms auto-merge with land.py.",
        "",
        "Two takeovers that race: the later one wins. This job closes every open takeover PR of the project with an "
        "earlier stamp once this PR is open; a later one, open or merged, closes this PR instead. An earlier one that "
        "merged first is merged into this branch with this PR's line kept.",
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


def default_resync(tree: Path, rel: str, rewrite: Callable[[str], str]) -> bool:
    # why: an earlier takeover that merged while this job ran changed the same line; unmerged, this PR never lands
    import ready  # why: imported here, so the tests load no git helpers they do not run

    try:
        ready.git(tree, "fetch", "-q", "origin", "main")
        base = ready.git(tree, "merge-base", "HEAD", "origin/main")
        if subprocess.run(["git", "diff", "--quiet", base, "origin/main", "--", rel], cwd=tree).returncode == 0:
            return False
        subprocess.run(["git", "merge", "--no-ff", "--no-commit", "origin/main"], cwd=tree, capture_output=True)
        stuck = set(ready.git_paths(tree, "diff", "--name-only", "--diff-filter=U")) - {rel}
        if stuck:
            subprocess.run(["git", "merge", "--abort"], cwd=tree, capture_output=True)
            raise ShipError(f"merging origin/main conflicts outside the page ({' '.join(sorted(stuck))}); aborted")
        (tree / rel).write_text(rewrite(ready.run(tree, "git", "show", f"origin/main:{rel}")), encoding="utf-8")
        msg = f"Merge origin/main: keep this takeover's Coordinator line in {rel}"
        ready.commit(tree, [rel], msg, ready.read_attribution(tree))
        ready.push(tree, ready.git(tree, "rev-parse", "--abbrev-ref", "HEAD"))
    except ready.ReadyError as err:
        raise ShipError(f"bringing origin/main into {tree} failed: {err}") from err
    return True


@dataclass
class Steps:
    gh: Callable[[list[str]], str] = default_gh
    worktree: Callable[[str], Path] = default_worktree
    ready: Callable[[Path, str, Path, str], str] = default_ready
    land: Callable[[int], int] = default_land
    resync: Callable[[Path, str, Callable[[str], str]], bool] = default_resync


STATES: dict[str, Literal["OPEN", "MERGED", "CLOSED"]] = {"OPEN": "OPEN", "MERGED": "MERGED", "CLOSED": "CLOSED"}


def takeover_prs(slug: str, steps: Steps) -> dict[int, TakeoverPr]:
    try:
        found = json.loads(
            steps.gh(["pr", "list", "--state", "all", "--limit", "200", "--json", "number,headRefName,state,title"])
        )
    except ValueError as err:
        raise ShipError(f"gh pr list gave no JSON: {err}") from err
    if not isinstance(found, list):
        raise ShipError("gh pr list gave JSON that is not a list")
    out: dict[int, TakeoverPr] = {}
    for p in found:
        if isinstance(p, dict) and (s := stamp_of(str(p.get("headRefName") or ""), slug)):
            m = TITLE.match(str(p.get("title") or ""))
            state = STATES.get(str(p.get("state") or "").upper(), "CLOSED")
            out[int(p["number"])] = TakeoverPr(s, state, m.group(1) if m else "")
    return out


def close(number: int, winner: int, winner_name: str, slug: str, steps: Steps) -> None:
    who = winner_name or "a later session"
    text = f"Superseded by #{winner}: {who} took over {slug} later (make takeover); the later takeover wins."
    steps.gh(["pr", "close", str(number), "--comment", text])


def superseded(number: int, others: dict[int, TakeoverPr], slug: str, mine_stamp: str, steps: Steps) -> bool:
    later = sorted((p.stamp, n) for n, p in others.items() if p.stamp > mine_stamp and p.state in ("OPEN", "MERGED"))
    if not later:
        return False
    winner = later[-1][1]
    close(number, winner, others[winner].name, slug, steps)
    print(f"PR #{number} closed: #{winner} is a later takeover of {slug}; nothing landed", flush=True)
    return True


def run(slug: str, name: str, at: datetime, steps: Steps | None = None) -> int:
    steps = steps or Steps()
    mine_stamp = f"{at:{STAMP}}"
    rel = f"{lanes.PROJECTS}/{slug}.md"
    earlier = sorted(n for n, p in takeover_prs(slug, steps).items() if p.state == "OPEN" and p.stamp < mine_stamp)
    tree = steps.worktree(topic(slug, at))
    print(f"worktree {tree}", flush=True)
    page = tree / rel

    def line(text: str) -> str:
        return lanes.set_coordinator_line(text, name, at)

    page.write_text(line(page.read_text(encoding="utf-8")), encoding="utf-8")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(body(slug, name, at, earlier))
    try:
        out = steps.ready(tree, title(slug, name), Path(f.name), rel)
    finally:
        Path(f.name).unlink(missing_ok=True)
    m = PR_LINE.search(out)
    if not m:
        raise ShipError("make ready printed no PR number; see the lines above")
    number = int(m.group(1))
    print(f"takeover PR #{number}", flush=True)
    others = {n: p for n, p in takeover_prs(slug, steps).items() if n != number}
    if superseded(number, others, slug, mine_stamp, steps):
        return 0
    for n in sorted(n for n, p in others.items() if p.state == "OPEN" and p.stamp <= mine_stamp):
        try:
            close(n, number, name, slug, steps)
        except ShipError as err:  # why: an earlier PR that merged or closed since the list still lets this PR land
            print(f"#{n} not closed ({err}); landing #{number} anyway", flush=True)
            continue
        print(f"closed #{n}: an earlier takeover of {slug}, superseded by #{number}", flush=True)
    if steps.resync(tree, rel, line):
        print(f"origin/main changed {rel} since this branch began: merged it, this PR's line kept", flush=True)
        others = {n: p for n, p in takeover_prs(slug, steps).items() if n != number}
        if superseded(number, others, slug, mine_stamp, steps):  # why: the merge must not write over a later one
            return 0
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
