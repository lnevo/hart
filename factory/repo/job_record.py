#!/usr/bin/env hart-python
"""One record per job: a JSON file in ~/.cache/hart/jobs/ (wiki/projects/rerail.md, "W3a to W3c")."""

from __future__ import annotations

import argparse
import fcntl
import functools
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple, ParamSpec

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1]
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent")
import session_registry  # noqa: E402

Job = dict[str, Any]
P = ParamSpec("P")
BLANK: Job = {
    **dict.fromkeys(("id", "project", "lane", "title"), ""),
    "who": {},
    **dict.fromkeys(("state", "started", "ended", "due"), ""),
    "blocked_on": {},
    "pr": 0,
    **dict.fromkeys(("branch", "kind"), ""),
    "size": 0,
    "updated": "",
}
OPEN, ENDED = ("running", "review"), ("merged", "closed", "ended")
BLOCKS = ("owner", "ci", "review", "other")
REMOTE = ("cloud", "windows")
REMOTE_LOST = timedelta(hours=12)
LOCK_WAIT, SYNC_EVERY, GH_TIMEOUT = 5.0, 300, 30
# why: medians of the 200 PRs merged 12-22 to 12-26, from PR open to merge only; the build before the PR is not in them
PR_OPEN_TO_MERGE_MINUTES = {
    "": (10, 5, 12, 19),
    "docs": (3, 3, 3, 3),
    "site": (8, 8, 8, 8),
    "railroad": (5, 5, 5, 5),
    "process": (15, 6, 14, 19),
}
DOCS, SITE, RAILROAD = ("docs/", "wiki/", "archive/"), ("www/",), ("jmri/", "cats/", "ops/")
NAME = r"([A-Za-z0-9][\w-]*(?:\.[\w-]+)*)"
LANE_LINE = re.compile(rf"(?:\A\s*Lane:?|^[ \t]*Lane:)[ \t]+{NAME}[ \t]+of[ \t]+(?:wiki/projects/)?([\w-]+)", re.M)
GH_LIST = ("gh", "pr", "list", "--state", "all", "--limit", "100", "--json")
GH_FIELDS = "number,state,headRefName,body,createdAt,mergedAt,closedAt,additions,deletions"


class JobError(Exception):
    pass


class Shipped(NamedTuple):
    number: int
    branch: str
    title: str
    body: str
    base: str
    paths: Collection[str]


def quiet(fn: Callable[P, None]) -> Callable[P, None]:
    @functools.wraps(fn)
    def safe(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            fn(*args, **kwargs)
        except (OSError, ValueError, LookupError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
            text = " ".join(str(exc).split())[:200]
            print(f"warning: the job record was not written ({type(exc).__name__}: {text})", file=sys.stderr)

    return safe


def folder() -> Path:
    return Path(os.environ.get("HART_JOBS_DIR") or Path.home() / ".cache/hart/jobs")


def now() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


def local(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone()


def link(branch: str) -> str:
    # why: make ready renames worktree-agent-<id> to agent/claude/agent-<id>, and the folder is agent-<id>
    return branch.removeprefix("worktree-").removeprefix("agent/claude/")


def job_id(project: str, lane: str, branch: str) -> str:
    name = f"{project}--{lane}" if project and lane else link(branch)
    ident = re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip(".-")[:120]
    if not ident:
        raise ValueError("a job needs a project and lane, or a branch")
    return ident


def lane_of(text: str) -> tuple[str, str]:
    found = LANE_LINE.search(text or "")
    return (found.group(2), found.group(1)) if found else ("", "")


def usual(kind: str, size: int) -> timedelta:
    step = 0 if not size else 1 if size <= 50 else 2 if size <= 300 else 3
    return timedelta(minutes=PR_OPEN_TO_MERGE_MINUTES[kind][step])


def kind_of(paths: Iterable[str]) -> str:
    kinds = Counter(
        "docs" if p.startswith(DOCS) or p.endswith((".md", ".txt"))
        else "site" if p.startswith(SITE) else "railroad" if p.startswith(RAILROAD) else "process"
        for p in paths
    )  # fmt: skip
    docs = kinds.pop("docs", 0)
    return kinds.most_common(1)[0][0] if kinds else "docs" if docs else ""


def read(path: Path) -> Job:
    job = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(job, dict) or job.get("id") != path.stem or job.get("state") not in OPEN + ENDED:
        raise ValueError("not a job record")
    if wrong := [k for k, v in BLANK.items() if k in job and type(job[k]) is not type(v)]:
        raise ValueError(f"not a job record: bad {', '.join(wrong)}")
    for key in ("started", "due", "updated"):
        local(job.get(key, ""))
    return BLANK | job


def read_all() -> tuple[list[Job], list[str]]:
    jobs, bad = [], []
    for path in sorted(folder().glob("*.json")):
        try:
            jobs.append(read(path))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            bad.append(f"{path.name}: {exc}")
    return jobs, bad


def write(job: Job) -> None:
    path = folder() / f"{job['id']}.json"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(job, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def change(ident: str, edit: Callable[[Job | None], Job | None]) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    path, until = folder() / f"{ident}.json", time.monotonic() + LOCK_WAIT
    with open(folder() / f".{ident}.lock", "w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() > until:
                    raise TimeoutError(f"{ident} stayed locked for {LOCK_WAIT:.0f} s") from exc
                time.sleep(0.02)
        try:
            old = read(path)
        except FileNotFoundError:
            old = None
        except ValueError:
            os.replace(path, path.with_suffix(".bad"))
            old = None
        new = edit(old)
        if new is None and old is not None:
            path.unlink()
        elif new is not None and new != old:
            write(new | {"updated": now().isoformat()})


def fresh(ident: str, old: Job | None) -> Job:
    """The open record to change: `old`, or a new one after an ended `old` is kept under its end time."""
    if old and old["state"] in OPEN:
        return old
    if old:
        digits = re.sub(r"\D", "", old["ended"] or old["updated"])
        write(old | {"id": f"{ident}.{digits[:14]}"})
    began = now()
    due = (began + usual("", 0)).isoformat()
    return BLANK | {"id": ident, "state": "running", "started": began.isoformat(), "due": due}


def matching(
    jobs: list[Job], *, pr: int = 0, branches: Iterable[str] = (), lane: tuple[str, str] = ("", "")
) -> list[Job]:
    """The open jobs of this PR, then of this project and lane, then of these branches or worktree folders."""
    links, key = {link(b) for b in branches if b}, tuple(x.lower() for x in lane)
    tests: tuple[Callable[[Job], bool], ...] = (
        lambda j: bool(pr) and j["pr"] == pr,
        lambda j: all(key) and (j["project"].lower(), j["lane"].lower()) == key,
        lambda j: bool(j["branch"]) and link(j["branch"]) in links,
    )
    found: list[Job] = []
    for test in tests:
        found += [j for j in jobs if j["state"] in OPEN and j not in found and test(j)]
    return found


def own_who() -> dict[str, str]:
    try:
        entry = session_registry.own_entry()
    except session_registry.RegistryError:
        return {}
    return {"session": str(entry.get("sessionId") or ""), "name": str(entry.get("name") or "")}


def filled(job: Job, **values: str) -> Job:
    return job | {k: v for k, v in values.items() if v and not job[k]}


@quiet
def start(
    branch: str,
    lane: tuple[str, str] = ("", ""),
    title: str = "",
    who: dict[str, str] | None = None,
    restart: bool = True,
) -> None:
    """A job is launched, or launched again. restart=False: the news is late, so an ended job stays ended."""
    hits = matching(read_all()[0], branches=[branch], lane=lane)
    ident = hits[0]["id"] if hits else job_id(*lane, branch)

    def edit(old: Job | None) -> Job:
        if old and not restart and (old["pr"] or old["state"] in ENDED):
            return old
        job = filled(fresh(ident, old), project=lane[0], lane=lane[1], title=" ".join(title.split()))
        who_now = job["who"] | (own_who() if who is None else who)
        return job | {"who": who_now, "branch": branch or job["branch"], "state": "running", "blocked_on": {}}

    change(ident, edit)


@quiet
def ready(repo: Path, pr: Shipped) -> None:
    """make ready pushed: the job has a PR and is in review."""
    number, branch, title, body, base, paths = pr
    lane, jobs = lane_of(body), read_all()[0]
    hits = [j for j in matching(jobs, pr=number, branches=[branch, repo.name], lane=lane) if j["pr"] in (0, number)]
    ident = hits[0]["id"] if hits else job_id(*lane, branch)
    if not hits and any(j["id"] == ident and j["state"] in OPEN for j in jobs):
        ident = job_id("", "", branch)  # why: another open PR of the same lane holds that record
    rows = [r.split("\t") for r in git(repo, "diff", "--numstat", base, "HEAD").splitlines()]
    size, kind = sum(int(n) for r in rows for n in r[:2] if n.isdigit()), kind_of(paths)

    def edit(old: Job | None) -> Job:
        job = filled(fresh(ident, old), project=lane[0], lane=lane[1], title=title)
        due = job["due"] if job["pr"] else (now() + usual(kind, size)).isoformat()
        began = min([job["started"], *(j["started"] for j in hits)], key=local)
        new = {"pr": number, "branch": branch, "state": "review", "kind": kind, "size": size, "due": due}
        return job | new | {"who": own_who() | job["who"], "started": began, "blocked_on": {}}

    change(ident, edit)
    for other in hits[1:]:
        if not other["lane"]:
            change(other["id"], lambda old: None)


@quiet
def end(*branches: str) -> None:
    """The worktree of this branch or folder is gone. A job with a PR goes on: GitHub says when that ends."""
    for job in matching(read_all()[0], branches=branches):
        if not job["pr"]:
            change(job["id"], functools.partial(finish, state="ended", when=now()))


def finish(old: Job | None, *, state: str, when: datetime) -> Job | None:
    if old is None or old["state"] in ENDED:
        return old
    return old | {"state": state, "ended": when.isoformat(), "blocked_on": {}}


def pr_of(job: Job, prs: list[Job]) -> Job | None:
    def same(p: Job) -> bool:
        if job["pr"]:
            return bool(p["number"] == job["pr"])
        if p.get("createdAt") and local(p["createdAt"]) < local(job["started"]):
            return False
        lane = tuple(x.lower() for x in lane_of(p.get("body") or ""))
        ours = (job["project"].lower(), job["lane"].lower())
        return (all(ours) and lane == ours) or (bool(job["branch"]) and link(p["headRefName"]) == link(job["branch"]))

    return max((p for p in prs if same(p)), key=lambda p: p["number"], default=None)


@quiet
def from_github(prs: list[Job]) -> None:
    """Fill each open job's PR, and its merged or closed end, from GitHub's facts."""
    for job in read_all()[0]:
        if job["state"] not in OPEN or not (pr := pr_of(job, prs)):
            continue

        def edit(old: Job | None, pr: Job = pr) -> Job | None:
            if old is None or old["state"] in ENDED:
                return old
            size = old["size"] or pr.get("additions", 0) + pr.get("deletions", 0)
            new = old | {"pr": pr["number"], "branch": old["branch"] or pr["headRefName"], "size": size}
            if not old["pr"]:
                opened = local(pr["createdAt"]) if pr.get("createdAt") else now()
                new |= {"state": "review", "due": (opened + usual(old["kind"], size)).isoformat()}
            if pr["state"] not in ("MERGED", "CLOSED"):
                return new
            at = pr.get("mergedAt") or pr.get("closedAt")
            return finish(new, state=pr["state"].lower(), when=local(at) if at else now())

        change(job["id"], edit)


@quiet
def sync() -> None:
    stamp = folder() / ".sync"
    recent = stamp.exists() and time.time() - stamp.stat().st_mtime < SYNC_EVERY
    if recent or not any(j["state"] in OPEN for j in read_all()[0]):
        return
    stamp.touch()
    root = hartlib.root.REPO_ROOT
    listed = subprocess.run(
        [*GH_LIST, GH_FIELDS], cwd=root, capture_output=True, text=True, timeout=GH_TIMEOUT, check=True
    )
    from_github(json.loads(listed.stdout))


def condition(job: Job, live: Collection[str] | None, trees: Collection[str], at: datetime) -> str:
    """ "lost", "no lander" or "", from the running sessions (None: not known) and the worktree folders and branches."""
    if job["state"] in ENDED:
        return ""
    if job["who"].get("agent") in REMOTE:
        return "lost" if not job["pr"] and at - local(job["updated"]) > REMOTE_LOST else ""
    session = job["who"].get("session")
    if live is None or session in live:
        return ""
    if job["pr"]:
        return "no lander" if session else ""
    return "" if link(job["branch"]) in {link(t) for t in trees} else "lost"


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30, check=True)
    return done.stdout.strip()


def worktrees(main: Path) -> set[str]:
    rows = [line.partition(" ") for line in git(main, "worktree", "list", "--porcelain").splitlines()]
    branches = {value.removeprefix("refs/heads/") for key, _, value in rows if key == "branch"}
    return branches | {Path(value).name for key, _, value in rows if key == "worktree"}


def here() -> tuple[str, str]:
    """The branch and folder name of the worktree this runs in."""
    try:
        top = Path(git(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
        branch = git(top, "branch", "--show-current")
    except (OSError, subprocess.SubprocessError) as exc:
        raise JobError(f"this is not a git worktree ({exc})") from exc
    if top == main_checkout(top).resolve():
        raise JobError("this is the main checkout; run it in the job's worktree")
    return branch or top.name, top.name


@quiet
def block(why: str, kind: str) -> None:
    branch, name = here()
    hits = matching(read_all()[0], branches=[branch, name])
    ident = hits[0]["id"] if hits else job_id("", "", branch)
    reason = {"why": " ".join(why.split()), "kind": kind} if why.strip() else {}
    change(ident, lambda old: filled(fresh(ident, old), branch=branch) | {"blocked_on": reason})


def show() -> None:
    jobs, bad = read_all()
    live, trees, at = session_registry.running_sessions(), worktrees(main_checkout()), now()
    still = [j for j in jobs if j["state"] in OPEN]
    for j in sorted(still, key=lambda j: j["due"]):
        state = condition(j, live, trees, at) or (f"blocked: {j['blocked_on']['kind']}" if j["blocked_on"] else "")
        pr = f" (PR {j['pr']})" if j["pr"] else ""
        print(f"{j['id']:<28} {state or j['state']:<16} due {local(j['due']):%H:%M}  {j['title']}{pr}")
    print(f"{len(still)} open, {len(jobs) - len(still)} ended")
    for name in bad:
        print(f"bad record skipped: {name}")


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description=__doc__)
    sub = top.add_subparsers(dest="cmd", required=True)
    begin = sub.add_parser("start", usage='make job-start PROJECT=<slug> LANE=<id> WHAT="..." [WHERE=cloud|windows]')
    for name in ("project", "lane", "what"):
        begin.add_argument(f"--{name}", required=True)
    begin.add_argument("--where", choices=REMOTE)
    stuck = sub.add_parser("blocked", usage='make blocked WHY="..." KIND=owner|ci|review|other (WHY="" clears it)')
    stuck.add_argument("--why", required=True)
    stuck.add_argument("--kind", choices=BLOCKS, default="other")
    sub.add_parser("sync")
    sub.add_parser("show")
    args = top.parse_args(argv)
    try:
        if args.cmd == "start":
            lane = lane_of(f"Lane: {args.lane} of {args.project}")
            if lane != (args.project.removeprefix("wiki/projects/"), args.lane):
                raise JobError(f"PROJECT and LANE are plain ids, not {args.project!r} and {args.lane!r}")
            branch = "" if args.where else here()[0]
            who = {"agent": args.where} if args.where else None
            start(branch, lane, args.what, who)
        elif args.cmd == "blocked":
            block(args.why, args.kind)
        else:
            {"sync": sync, "show": show}[args.cmd]()
    except JobError as exc:
        print(f"job record: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
