#!/usr/bin/env hart-python
"""make takeover from the main checkout ships the Lead line itself (wiki/projects/process-reset.md, P-L46)."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, ContextManager, Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", root=hartlib.root.find_root(__file__))
import home_projects  # noqa: E402
import lanes  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_JOB_LOGS") or Path.home() / ".cache/hart/jobs")
BRANCH_PREFIX = "agent/claude/takeover-"
STAMP = "%Y%m%d-%H%M%S"
PR_LINE = re.compile(r"^PR #(\d+) ", re.M)
TITLE = re.compile(r"^\S+: (.+) takes over as (?:lead|coordinator)$")  # why: a takeover PR opened before ML-L1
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
    return f"{slug}: {name} takes over as lead"


def body(slug: str, name: str, at: datetime, earlier: list[int], lane_at: datetime | None = None) -> str:
    lines = [
        f"Lane Takeover-{lane_at or at:%Y%m%d%H%M%S} of wiki/projects/{slug}.md: {name} takes over as lead.",
        "",
        f"`make takeover PROJECT={slug}` ran in the main checkout at {at:%Y-%m-%d %H:%M}. Its background job "
        f"(factory/agent/takeover_ship.py) wrote the page's `Lead:` line here and arms auto-merge with land.py.",
        "",
        "Run again while this PR is open, the job opens no new PR: it updates this one when the new run names "
        "another lead, and names it otherwise. With none open, it opens a PR only when origin/main's page names "
        "another lead.",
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


def git_root(*args: str) -> str:
    try:
        done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=GH_TIMEOUT, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as err:
        raise ShipError(f"git {' '.join(args[:2])} failed: {err}") from err
    if done.returncode != 0:
        raise ShipError(f"git {' '.join(args[:2])} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def default_branch_tree(branch: str) -> Path:
    import worktree_mirrors
    import worktrees

    try:
        trees = worktrees.worktrees(ROOT)
    except Exception as err:  # why: GitCommandError; the job stops before any write
        raise ShipError(f"git worktree list failed: {err}") from err
    for t in trees:
        if t.branch == branch:
            return Path(t.path)
    path = ROOT / ".claude/worktrees" / branch.removeprefix("agent/claude/")
    if path.exists():
        raise ShipError(f"{path} exists but is not on {branch}; remove it or check {branch} out there")
    git_root("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    if git_root("branch", "--list", branch).strip() and git_root("rev-list", f"origin/{branch}..{branch}").strip():
        # why: -B below resets the local branch to origin's tip; commits only it holds would drop off
        raise ShipError(f"local {branch} holds commits origin/{branch} lacks; push or drop them, then run again")
    git_root("worktree", "add", "-q", "-B", branch, str(path), f"origin/{branch}")
    worktree_mirrors.link_mirrors(path, ROOT)
    worktrees.init_check_submodules(path, ROOT)
    return path


def default_main_lead(rel: str, slug: str) -> str:
    git_root("fetch", "-q", "origin", "main")
    text = git_root("show", f"origin/main:{rel}")
    try:
        lead = lanes.page_coordinator(text, slug)
    except ValueError as err:
        raise ShipError(f"the Lead line of {rel} on origin/main does not read: {err}") from err
    return lead.name if lead else ""


@contextlib.contextmanager
def default_lock(slug: str) -> Iterator[None]:
    # why: #2182 and #2183 came from two runs 20 s apart; the second job waits here, then finds the first one's PR
    import fcntl  # why: here, so the tests and Windows load the module without it

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"takeover-{slug}.lock"
    with path.open("a", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"another takeover job of {slug} runs ({path}); waiting for it to end", flush=True)
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def default_ready(tree: Path, title: str, body_file: Path, files: str) -> str:
    cmd = [sys.executable, str(tree / "factory/agent/ready.py"), "--title", title, "--body-file", str(body_file)]
    done = subprocess.run([*cmd, "--files", files], cwd=tree, capture_output=True, text=True)
    out = done.stdout + done.stderr
    print(out.rstrip(), flush=True)
    if done.returncode != 0:
        raise ShipError(f"make ready failed in {tree} (exit {done.returncode}); fix it there and run make ready again")
    return out


def default_land(number: int) -> int:
    return subprocess.run([sys.executable, str(ROOT / "factory/agent/land.py"), str(number)], cwd=ROOT).returncode


def default_resync(tree: Path, rel: str, name: str, at: datetime) -> bool:
    # why: a process of its own, like ready.py, so the py39 code the hooks load never imports ready.py
    script = Path(__file__).resolve().with_name("takeover_resync.py")
    cmd = [sys.executable, str(script), str(tree), rel, "--name", name, "--at", at.isoformat()]
    done = subprocess.run(cmd, cwd=tree, capture_output=True, text=True)
    out = (done.stdout + done.stderr).strip()
    if done.returncode != 0 or out.splitlines()[-1:] not in (["merged"], ["unchanged"]):
        raise ShipError(f"bringing origin/main into {tree} failed (exit {done.returncode}): {out}")
    return out.splitlines()[-1] == "merged"


@dataclass
class Steps:
    gh: Callable[[list[str]], str] = default_gh
    worktree: Callable[[str], Path] = default_worktree
    ready: Callable[[Path, str, Path, str], str] = default_ready
    land: Callable[[int], int] = default_land
    resync: Callable[[Path, str, str, datetime], bool] = default_resync
    lock: Callable[[str], ContextManager[None]] = default_lock
    main_lead: Callable[[str, str], str] = default_main_lead
    branch_tree: Callable[[str], Path] = default_branch_tree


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
    with steps.lock(slug):
        return ship(slug, name, at, steps)


def open_takeover(found: dict[int, TakeoverPr]) -> int | None:
    # why: an open PR older than a merged one is stale; the new PR closes it rather than updating it
    merged = max((p.stamp for p in found.values() if p.state == "MERGED"), default="")
    live = sorted((p.stamp, n) for n, p in found.items() if p.state == "OPEN" and p.stamp > merged)
    return live[-1][1] if live else None


def close_stale(found: dict[int, TakeoverPr], slug: str, steps: Steps) -> None:
    # why: with no PR to open, nothing else closes an open PR older than the merged lead; its merge would revert it
    merged = max(((p.stamp, n) for n, p in found.items() if p.state == "MERGED"), default=None)
    if merged is None:
        return
    for n in sorted(n for n, p in found.items() if p.state == "OPEN" and p.stamp < merged[0]):
        try:
            close(n, merged[1], found[merged[1]].name, slug, steps)
        except ShipError as err:
            print(f"#{n} not closed ({err}); close it by hand: #{merged[1]} merged later", flush=True)
            continue
        print(f"closed #{n}: older than the merged takeover #{merged[1]}", flush=True)


class Target(NamedTuple):
    reuse: int | None
    stamp: str
    lane_at: datetime
    tree: Path
    earlier: list[int]


def target(slug: str, name: str, at: datetime, found: dict[int, TakeoverPr], steps: Steps) -> Target | None:
    rel = f"{lanes.PROJECTS}/{slug}.md"
    reuse = open_takeover(found)
    if reuse is None:
        if steps.main_lead(rel, slug) == name:
            print(f"origin/main's {rel} already names {name} as lead and no takeover PR is open; no PR", flush=True)
            close_stale(found, slug, steps)
            return None
        stamp = f"{at:{STAMP}}"
        return Target(None, stamp, at, steps.worktree(topic(slug, at)), earlier_open(found, stamp))
    stamp, held = found[reuse].stamp, found[reuse].name
    if held == name:
        print(f"takeover PR #{reuse} of {rel} is already open and names {name} as lead; no new PR", flush=True)
        return None
    print(f"takeover PR #{reuse} is open with lead {held or '(no name in its title)'}: updating it", flush=True)
    lane_at = datetime.strptime(stamp, STAMP).astimezone()
    tree = steps.branch_tree(f"{BRANCH_PREFIX}{slug}-{stamp}")
    return Target(reuse, stamp, lane_at, tree, earlier_open(found, stamp))


def earlier_open(found: dict[int, TakeoverPr], stamp: str) -> list[int]:
    return sorted(n for n, p in found.items() if p.state == "OPEN" and p.stamp < stamp)


def publish(slug: str, name: str, at: datetime, to: Target, steps: Steps) -> int:
    rel = f"{lanes.PROJECTS}/{slug}.md"
    print(f"worktree {to.tree}", flush=True)
    page = to.tree / rel
    page.write_text(lanes.set_coordinator_line(page.read_text(encoding="utf-8"), name, at), encoding="utf-8")
    files = rel
    try:  # why: clean-merges CM-5b; the Active projects line is generated, so the takeover PR carries its rewrite
        if home_projects.write(to.tree):
            files += f" {home_projects.HOME}"
    except home_projects.HomeError as err:
        raise ShipError(str(err)) from err
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(body(slug, name, at, to.earlier, to.lane_at))
    try:
        out = steps.ready(to.tree, title(slug, name), Path(f.name), files)
    finally:
        Path(f.name).unlink(missing_ok=True)
    m = PR_LINE.search(out)
    if not m:
        raise ShipError("make ready printed no PR number; see the lines above")
    number = int(m.group(1))
    if to.reuse is not None:
        if number != to.reuse:
            raise ShipError(f"make ready in {to.tree} names PR #{number}, not the takeover PR #{to.reuse} it updates")
        steps.gh(["pr", "edit", str(number), "--title", title(slug, name)])
    print(f"takeover PR #{number}", flush=True)
    return number


def ship(slug: str, name: str, at: datetime, steps: Steps) -> int:
    rel = f"{lanes.PROJECTS}/{slug}.md"
    found = takeover_prs(slug, steps)
    to = target(slug, name, at, found, steps)
    if to is None:
        return 0
    tree, mine_stamp = to.tree, to.stamp
    number = publish(slug, name, at, to, steps)
    others = {n: p for n, p in takeover_prs(slug, steps).items() if n != number}
    if superseded(number, others, slug, mine_stamp, steps):
        return 0
    # why: resync runs before any close, so a failed resync leaves the earlier takeover PRs open
    if steps.resync(tree, rel, name, at):
        print(f"origin/main changed {rel} since this branch began: merged it, this PR's line kept", flush=True)
        others = {n: p for n, p in takeover_prs(slug, steps).items() if n != number}
        if superseded(number, others, slug, mine_stamp, steps):  # why: the merge must not write over a later one
            return 0
    for n in sorted(n for n, p in others.items() if p.state == "OPEN" and p.stamp <= mine_stamp):
        try:
            close(n, number, name, slug, steps)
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
    r.add_argument("--at", required=True, help="the takeover event's time, ISO 8601")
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
