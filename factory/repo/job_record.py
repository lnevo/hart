#!/usr/bin/env hart-python
"""One record per job: a JSON file in ~/.cache/hart/jobs/ (archive/history/wiki/projects/rerail.md, "W3a to W3c")."""

from __future__ import annotations

import argparse
import fcntl
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1]
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent", "factory", root=hartlib.root.find_root(__file__))  # why: build copy
import session_registry  # noqa: E402

Job = dict[str, Any]
if TYPE_CHECKING:  # why: a hook runs orient.py on Python 3.9, which has no ParamSpec
    from typing import ParamSpec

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
    **dict.fromkeys(("queued", "next", "to", "retries"), ""),
    **dict.fromkeys(("order", "remote"), 0),
}
WAITING, OPEN, ENDED = "queued", ("running", "review"), ("merged", "closed", "ended")
BLOCKS = ("owner", "ci", "review", "other")
REMOTE = ("cloud", "windows")
REMOTE_LOST = timedelta(hours=12)
IDLE_END, LOOK_MOST = timedelta(hours=3), 20.0
BEFORE_PR = timedelta(minutes=60)  # why: a guess for the build before the PR; set it from a week of records
LOCK_WAIT = 5.0
RECHECK = timedelta(minutes=15)  # why: GitHub checks or scans main again after a fix; past this, the fix did not work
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
# why: the line holds nothing else, so prose such as "Lane: W2 of rerail landed" names no lane
LANE_LINE = re.compile(
    rf"(?:\A\s*Lane:?|^[ \t]*Lane:)[ \t]+{NAME}[ \t]+of[ \t]+(?:wiki/projects/)?([\w-]+)(?:\.md)?\.?[ \t\r]*$", re.M
)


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
        except JobError:
            raise
        except Exception as exc:  # noqa: BLE001  # why: a record never stops the command that ships or tidies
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
    parts = [project, lane] if project and lane else [link(branch)]
    name = "--".join(parts).lower()
    ident = re.sub(r"[^a-z0-9._-]+", "-", name).strip(".-")
    if not ident:
        raise ValueError("a job needs a project and lane, or a branch")
    if ident != name or len(ident) > 120 or any("--" in part for part in parts):
        # why: a/b and a-b, or a branch a--b and the lane b of a, are different jobs
        ident = f"{ident[:100]}-{hashlib.sha256(chr(0).join(parts).lower().encode()).hexdigest()[:8]}"
    return ident


def lane_of(text: str) -> tuple[str, str]:
    found = LANE_LINE.search(text or "")
    return (found.group(2), found.group(1)) if found else ("", "")


def plain_lane(project: str, lane: str) -> tuple[str, str]:
    """The project and lane someone typed, as a Lane line gives them; both empty is fine for make wt."""
    got = lane_of(f"Lane: {lane} of {project}")
    if (project or lane) and got != (project.removeprefix("wiki/projects/").removesuffix(".md"), lane):
        raise JobError(f"PROJECT and LANE are plain ids, not {project!r} and {lane!r}")
    return got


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
    if not isinstance(job, dict) or job.get("id") != path.stem or job.get("state") not in (WAITING, *OPEN, *ENDED):
        raise ValueError("not a job record")
    if wrong := [k for k, v in BLANK.items() if k in job and type(job[k]) is not type(v)]:
        raise ValueError(f"not a job record: bad {', '.join(wrong)}")
    if job.get("blocked_on") and job["blocked_on"].get("kind") not in BLOCKS:
        raise ValueError("not a job record: bad blocked_on")
    if job.get("kind", "") not in PR_OPEN_TO_MERGE_MINUTES or type(job.get("who", {}).get("session", "")) is not str:
        raise ValueError("not a job record: bad kind or session")
    unstarted = bool(job.get("queued")) and not job.get("started") and job["state"] in (WAITING, "ended")
    needed = ("queued", "updated") if unstarted else ("started", "due", "updated")
    for key in (*needed, *(["ended"] if job.get("ended") else [])):
        local(job.get(key, ""))
    return BLANK | job


def read_all() -> tuple[list[Job], list[str]]:
    """The jobs that were started; one that waits, or was closed while it waited, is only in records()."""
    jobs, bad = records()
    return [j for j in jobs if j["started"]], bad


def records() -> tuple[list[Job], list[str]]:
    jobs, bad = [], []
    for path in sorted(p for p in folder().glob("*.json") if p.is_file()):
        try:
            jobs.append(read(path))
        except FileNotFoundError:
            continue
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            bad.append(f"{path.name}: {exc}")
    return jobs, bad


def write(job: Job) -> None:
    path = folder() / f"{job['id']}.json"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(job, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def locked() -> Iterator[None]:
    """The one lock of the folder: which record a job has is looked up and written inside it. Slow work stays outside."""
    folder().mkdir(parents=True, exist_ok=True)
    until = time.monotonic() + LOCK_WAIT
    with open(folder() / ".lock", "w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() > until:
                    raise TimeoutError(f"the job records stayed locked for {LOCK_WAIT:.0f} s") from exc
                time.sleep(0.02)
        yield


def load(ident: str) -> Job | None:
    path = folder() / f"{ident}.json"
    if not path.is_file():
        return None
    try:
        return read(path)
    except (ValueError, OverflowError, RecursionError):
        os.replace(path, path.with_suffix(".bad"))
        return None


def save(job: Job) -> None:
    if job != load(job["id"]):
        write(job | {"updated": now().isoformat()})


class Lead(NamedTuple):
    """Who leads a project, or one part of it. A file each in leads/ beside the jobs, which records() does not read."""

    project: str
    name: str
    since: str
    session: str = ""
    part: str = ""

    def words(self, who: str) -> str:
        return f"{who} ({self.part})" if self.part else who

    def of(self, ids: Collection[str], names: Collection[str] = ()) -> bool:
        # why: by the session id alone when the record holds one; a name changes, and a later session may reuse it
        return self.session in ids if self.session else self.name in names

    def path(self) -> Path:
        return folder() / "leads" / f"{job_id(self.project, self.part, self.project)}.json"


def leads() -> list[Lead]:
    found = []
    for path in sorted((folder() / "leads").glob("*.json")):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
            lead = Lead(*(str(rec.get(key) or "") for key in Lead._fields))
            local(lead.since)
        except (OSError, ValueError, AttributeError):
            continue
        found.append(lead)
    return found


def take_lead(new: Lead) -> Lead | None:
    """Write the lead of a project or part, in place of the older one, which is returned."""
    with locked():
        old = next((x for x in leads() if x.path() == new.path()), None)
        if old and local(old.since) > local(new.since):
            raise JobError(f"{old.name} took {new.words(new.project)} over later, at {old.since}")
        new.path().parent.mkdir(exist_ok=True)
        write({"id": f"leads/{new.path().stem}"} | new._asdict())
    return old


def end_leads(project: str) -> None:
    with locked():
        for lead in leads():
            if lead.project == project:
                lead.path().unlink(missing_ok=True)


def fresh(base: str) -> Job:
    """A new record, under an id no other record has: each keeps the id it was given."""
    ident, n = base, 1
    while load(ident):
        n += 1
        ident = f"{base}.{n}"
    return BLANK | {"id": ident} | begun()


def begun() -> Job:
    at = now()
    return {"state": "running", "started": at.isoformat(), "due": (at + BEFORE_PR).isoformat(), "order": 0}


def lane_key(job: Job) -> tuple[str, str]:
    return job["project"].lower(), job["lane"].lower()


def matching(
    jobs: list[Job], *, pr: int = 0, branches: Iterable[str] = (), lane: tuple[str, str] = ("", "")
) -> list[Job]:
    """The open job of this PR, then those without a PR: of this lane here, of these branches or folders with no lane,
    of this lane elsewhere, of these branches with another lane."""
    links, key = {link(b) for b in branches if b}, tuple(x.lower() for x in lane)

    def on_lane(j: Job) -> bool:
        return not j["pr"] and all(key) and lane_key(j) == key

    def on_branch(j: Job) -> bool:
        return not j["pr"] and bool(j["branch"]) and link(j["branch"]) in links

    tests: tuple[Callable[[Job], bool], ...] = (
        lambda j: bool(pr) and j["pr"] == pr,
        lambda j: on_lane(j) and (on_branch(j) or not (j["branch"] or j["who"].get("agent") in REMOTE)),
        lambda j: on_branch(j) and not any(lane_key(j)),
        on_lane,
        on_branch,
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
    job_named: str = "",
    new_tree: bool = False,
) -> None:
    """A job is launched, or launched again. restart=False: the news is late, so an ended job stays ended.
    new_tree=True: the worktree was just made, so an open job of the same branch name is an older attempt."""
    who_now = own_who() if who is None else who
    with locked():
        jobs = read_all()[0]
        same = [j for j in jobs if branch and link(j["branch"]) == link(branch)]
        if not restart and any(j["pr"] or j["state"] in ENDED for j in same):
            return
        if new_tree:
            for old in matching(same, branches=[branch]):
                save(finish(old, "ended", now()))
            jobs = read_all()[0]
        if job_named:
            job = named(job_named, jobs, branch)
            double = matching(jobs, branches=[branch])
            if not all(lane) and not all(lane_key(job)):
                lane = next(((j["project"], j["lane"]) for j in double if all(lane_key(j))), lane)
        else:
            hits, double = not_elsewhere(matching(jobs, branches=[branch], lane=lane), branch), []
            job = hits[0] if hits else fresh(job_id(*lane, branch))
        job = filled(job, project=lane[0], lane=lane[1], title=" ".join(title.split()))
        new = {"who": job["who"] | who_now, "branch": branch or job["branch"], "state": "running", "blocked_on": {}}
        save(job | new)
        for other in same_job(double, job, {link(branch)}):
            drop(other)


def claim(topic: str, title: str) -> str:
    """Give the job of this topic to the session that asks, and return "", or say who has it. A job whose session ended,
    or that is past due with no PR and no word on what blocks it, goes to the one that asks."""
    who, live = own_who(), session_registry.running_sessions()
    with locked():
        jobs = [j for j in read_all()[0] if j["branch"] and link(j["branch"]) == topic]
        for job in jobs:
            if job["state"] == "merged" and now() - local(job["ended"]) < RECHECK:
                return f"PR #{job['pr']} just merged the fix and GitHub checks main again"
        held = [j for j in jobs if j["state"] in OPEN]
        for job in held:
            stalled = not job["pr"] and not job["blocked_on"] and now() > local(job["due"])
            runs = live is None or job["who"].get("session") in live or job["who"].get("agent") in REMOTE
            if runs and not stalled:
                name = "this session" if job["who"].get("session") == who.get("session") else job["who"].get("name")
                return f"{name or 'another session'} has the fix, job {job['id']}" + f", PR #{job['pr']}" * bool(
                    job["pr"]
                )
        if who:  # why: with no session to name, the next one that asks gets it
            job = held[0] if held else fresh(topic)
            save(job | ({} if job["pr"] else begun()) | {"who": who, "branch": f"agent/claude/{topic}", "title": title})
    return ""


def not_elsewhere(jobs: list[Job], branch: str) -> list[Job]:
    """Without the jobs of other worktrees that still exist, nor for a worktree those that run on another machine: a
    launch by lane takes over only one whose worktree is gone."""
    jobs = [j for j in jobs if j["branch"] or not branch or j["who"].get("agent") not in REMOTE]
    away = [j for j in jobs if j["branch"] and link(j["branch"]) != link(branch)]
    live = {link(t) for t in worktrees(main_checkout())} if away else set()
    return [j for j in jobs if j not in away or link(j["branch"]) not in live]


def same_job(jobs: list[Job], job: Job, links: Collection[str]) -> list[Job]:
    """The other records of this job's worktree, but none that names another lane."""
    own = [("", ""), lane_key(job)]
    return [j for j in jobs if j["id"] != job["id"] and link(j["branch"]) in links and lane_key(j) in own]


def drop(job: Job) -> None:
    """Another record has this job's worktree. One that came from the queue keeps its record, ended."""
    if job["queued"]:
        save(finish(job, "ended", now()))
    else:
        (folder() / f"{job['id']}.json").unlink()


def named(ident: str, jobs: list[Job], branch: str) -> Job:
    """The record to start for the job someone named: its own, or a new one when that attempt ended, has a PR or runs
    on another branch."""
    old = known(ident)
    if old["state"] == WAITING:
        return old | begun()
    if old["state"] in OPEN and not old["pr"] and link(old["branch"]) in ("", link(branch)):
        return old
    for j in jobs:
        if j["retries"] == ident and j["state"] in OPEN and not j["pr"] and link(j["branch"]) == link(branch):
            return j
    kept = ("project", "lane", "title", "queued", "next", "to")
    return fresh(re.sub(r"\.\d+$", "", ident)) | {k: old[k] for k in kept} | {"retries": ident}


def known(ident: str) -> Job:
    job = load(ident) if re.fullmatch(r"[a-z0-9._-]+", ident) else None
    if not job:
        raise JobError(f"no job {ident!r}; make jobs lists them")
    return job


def waiting(jobs: list[Job]) -> list[Job]:
    return sorted((j for j in jobs if j["state"] == WAITING), key=lambda j: (j["order"], j["queued"], j["id"]))


def waiting_lines(jobs: list[Job]) -> list[str]:
    out = []
    for n, j in enumerate(waiting(jobs), 1):
        more = [f"to {j['to']}"] * bool(j["to"]) + [f"JOB {j['remote']}"] * bool(j["remote"])
        more += [f"next: {j['next']}"] * bool(j["next"])
        out.append(f"{j['id']:<28} {f'waiting {n}':<16} {'; '.join([j['title'], *more])}")
    return out


def place(job: Job, at: int) -> int:
    """Put a waiting job at this place among them, 0 for the end."""
    line = [j for j in waiting(records()[0]) if j["id"] != job["id"]]
    line.insert(at - 1 if at else len(line), job)
    for n, j in enumerate(line, 1):
        save(j | {"order": n})
    return [j["id"] for j in line].index(job["id"]) + 1


def add(what: str, lane: tuple[str, str], more: Job, at: int) -> str:
    title = " ".join(what.split())
    words = "-".join(re.findall(r"[a-z0-9]+", title.lower())[:6])
    if not words:
        raise JobError("WHAT says what the job is, in one line")
    with locked():
        times = {"state": WAITING, "queued": now().isoformat(), "started": "", "due": ""}
        job = fresh(job_id(*lane, words)) | times | {"project": lane[0], "lane": lane[1], "title": title} | more
        return f"{job['id']} waits at place {place(job, at)}"


def change(ident: str, at: int | None) -> str:
    """Move a waiting job to a place, or close it (None); a remote job with no PR can be closed too."""
    with locked():
        job = known(ident)
        remote = job["state"] in OPEN and job["who"].get("agent") in REMOTE and not job["pr"]
        if job["state"] != WAITING and not (at is None and remote):
            raise JobError(f"{ident} is not waiting: {job['state']}")
        if at is not None:
            return f"{ident} waits at place {place(job, at)}"
        save(finish(job, "ended", now()) | {"order": 0})
        return f"{ident} closed"


@quiet
def ready(repo: Path, pr: Shipped) -> None:
    """make ready pushed: the job has a PR and is in review."""
    number, branch, title, body, base, paths = pr
    lane, links = pr_lane({"body": body}), {link(branch), link(repo.name)}
    rows = [r.split("\t") for r in git(repo, "diff", "--numstat", base, "HEAD").splitlines()]
    size, kind, who = sum(int(n) for r in rows for n in r[:2] if n.isdigit()), kind_of(paths), own_who()
    with locked():
        jobs = read_all()[0]
        if any(j["pr"] == number and j["state"] in ENDED for j in jobs):
            return  # why: a late repeat must not hand a merged PR to the next job of its lane
        hits = matching(jobs, pr=number, branches=links, lane=lane)
        job = filled(hits[0] if hits else fresh(job_id(*lane, branch)), project=lane[0], lane=lane[1], title=title)
        double = same_job(hits, job, links)
        due = job["due"] if job["pr"] else (now() + usual(kind, size)).isoformat()
        began = min([job["started"], *(j["started"] for j in double)], key=local)
        new = {"pr": number, "branch": branch, "state": "review", "kind": kind, "size": size, "due": due}
        save(job | new | {"who": who | job["who"], "started": began, "blocked_on": {}})
        for other in double:
            drop(other)


@quiet
def end(*branches: str) -> None:
    """The worktree of this branch or folder is gone. A job with a PR goes on: GitHub says when that ends."""
    with locked():
        for job in matching(read_all()[0], branches=branches):
            save(finish(job, "ended", now()))


def finish(job: Job, state: str, when: datetime) -> Job:
    return job | {"state": state, "ended": when.isoformat(), "blocked_on": {}}


def pr_lane(pr: Job) -> tuple[str, str]:
    """The project and lane a PR's body names, for the records and the portal: its first line in either form, then any
    line of its own."""
    import proposed  # noqa: PLC0415  # why: the Agent hook starts a job and does not need it

    body = str(pr.get("body") or "").strip()
    first = lane_of(body.partition("\n")[0])
    return first if all(first) else proposed.pr_lane({"body": body}) or lane_of(body)


def names_other(pr: Job, job: Job) -> bool:
    """The PR's Lane line names another lane than the job's, so the branch does not make it the job's."""
    lane = tuple(x.lower() for x in pr_lane(pr))
    return all(lane) and all(lane_key(job)) and lane != lane_key(job)


def pr_of(job: Job, prs: list[Job], held: Collection[int]) -> Job | None:
    """The job's PR by its number. A job without one takes a PR opened after its start that no record holds: that of
    its branch, or of its lane while it has no branch."""

    def same(p: Job) -> bool:
        if job["pr"]:
            return bool(p["number"] == job["pr"])
        if p["number"] in held or not p.get("createdAt") or local(p["createdAt"]) < local(job["started"]):
            return False
        if job["branch"]:
            return link(p["headRefName"]) == link(job["branch"]) and not names_other(p, job)
        lane = tuple(x.lower() for x in pr_lane(p))
        return all(lane) and lane == lane_key(job)

    return max((p for p in prs if same(p)), key=lambda p: p["number"], default=None)


def with_prs(jobs: list[Job], prs: list[Job]) -> list[Job]:
    """The jobs with each open one's PR, and its merged or closed end, from GitHub's facts. A fork's PR is no job's."""
    held, out = {j["pr"] for j in jobs}, []
    ours = [p for p in prs if not p.get("isCrossRepository")]

    def others(p: Job) -> bool:
        """The PR is of the branch of an open job, so it is not matched by its lane."""
        same = (j for j in jobs if j["state"] in OPEN and j["branch"] and link(j["branch"]) == link(p["headRefName"]))
        return any(not names_other(p, j) for j in same)

    for job in jobs:
        mine = ours if job["branch"] or job["pr"] else [p for p in ours if not others(p)]
        if job["state"] not in OPEN or not (pr := pr_of(job, mine, held)):
            out.append(job)
            continue
        held.add(pr["number"])
        size = job["size"] or pr.get("additions", 0) + pr.get("deletions", 0)
        new = job | {"pr": pr["number"], "branch": job["branch"] or pr["headRefName"], "size": size}
        if not job["pr"]:
            new |= {"state": "review", "due": (local(pr["createdAt"]) + usual(job["kind"], size)).isoformat()}
        if pr["state"] in ("MERGED", "CLOSED"):
            at = pr.get("mergedAt") or pr.get("closedAt")
            new = finish(new, pr["state"].lower(), local(at) if at else now())
        out.append(new)
    return out


@quiet
def from_github(prs: list[Job]) -> None:
    """Write what GitHub's facts change in the open jobs."""
    with locked():
        jobs = read_all()[0]
        for job, new in zip(jobs, with_prs(jobs, prs), strict=True):
            if new != job:
                save(new)


def pr_facts(read: bool = False) -> list[Job] | None:
    """The PRs the portal saved; with none new enough, GitHub's when read is set (1 to 60 seconds), or else None."""
    hartlib.root.use("factory/status", root=hartlib.root.find_root(__file__))  # why: the copy make land runs lacks it
    import github_prs  # noqa: PLC0415
    from work_model import DAYS  # noqa: PLC0415

    root = str(hartlib.root.REPO_ROOT)
    found: list[Job] | None = github_prs.latest(now(), DAYS, root) if read else github_prs.cached(now())
    return found


@quiet
def sync() -> None:
    if not any(j["state"] in OPEN for j in read_all()[0]):
        return
    if (prs := pr_facts(read=True)) is not None:
        from_github(prs)
        end_stale(main_checkout())


def condition(job: Job, live: Collection[str] | None, trees: Collection[str], at: datetime) -> str:
    """ "lost", "no lander" or "", from the running sessions (None: not known) and the worktree folders and branches."""
    if job["state"] not in OPEN:
        return ""
    if job["who"].get("agent") in REMOTE:
        return "lost" if not job["pr"] and at - local(job["updated"]) > REMOTE_LOST else ""
    session = job["who"].get("session")
    if live is None or session in live:
        return ""
    if job["pr"]:
        return "no lander" if session else ""
    return "" if link(job["branch"]) in {link(t) for t in trees} else "lost"


def over(job: Job, places: Mapping[str, Path], at: datetime) -> bool:
    """A job of this Mac with no lane and no PR, IDLE_END past due, whose worktree is gone or as long untouched."""
    if job["state"] != "running" or job["pr"] or job["blocked_on"] or job["lane"] or not job["branch"]:
        return False
    if job["who"].get("agent") in REMOTE or at - max(local(job["due"]), local(job["updated"])) <= IDLE_END:
        return False
    place = places.get(job["branch"]) or {link(n): p for n, p in places.items()}.get(link(job["branch"]))
    return place is None or idle(place, at)


def idle(place: Path, at: datetime) -> bool:
    import ship_locks  # noqa: PLC0415

    try:
        gitdir = Path(git(place, "rev-parse", "--absolute-git-dir"))
        last: float = ship_locks.newest(place, gitdir, time.monotonic() + LOOK_MOST)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return at.timestamp() - last > IDLE_END.total_seconds()


@quiet
def end_stale(main: Path) -> None:
    """End the jobs that no PR and no removal by the sweep will end: a review's worktree has no branch, so it stays."""
    jobs = [j for j in read_all()[0] if j["state"] in OPEN]
    if not (places := worktree_places(main)):
        return
    done = [j for j in jobs if over(j, places, now())]
    with locked():
        for job in done:
            if load(job["id"]) == job:
                save(finish(job, "ended", now()))


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30, check=True)
    return done.stdout.strip()


def worktrees(main: Path) -> set[str]:
    return set(worktree_places(main))


def worktree_places(main: Path) -> dict[str, Path]:
    """Each live worktree's path, by its folder name and by its branch."""
    import ship_locks  # noqa: PLC0415  # why: a code copy that an older portal build made does not hold it

    listed = git(main, "worktree", "list", "--porcelain").split("\n\n")
    trees = [dict(line.partition(" ")[::2] for line in tree.splitlines()) for tree in listed]
    trees = [t for t in trees if "worktree" in t and "prunable" not in t and not ship_locks.held(t["worktree"])]
    branches = {t["branch"].removeprefix("refs/heads/"): Path(t["worktree"]) for t in trees if "branch" in t}
    return branches | {Path(t["worktree"]).name: Path(t["worktree"]) for t in trees}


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
    reason = {"why": " ".join(why.split()), "kind": kind, "at": now().isoformat()} if why.strip() else {}
    with locked():
        links = {link(branch), link(name)}
        hits = [j for j in read_all()[0] if j["state"] in OPEN and link(j["branch"]) in links]
        if not hits and not reason:  # why: nothing to clear; a new record would show as a running job
            return
        # why: a job in review is the usual one to be blocked; beside a newer run of its lane, the newer run is meant
        job = min(hits, key=lambda j: bool(j["pr"])) if hits else fresh(job_id("", "", branch))
        save(filled(job, branch=branch) | {"blocked_on": reason})


def blocked_why(job: Job) -> str:
    """Why the job is blocked and when that was written: nothing checks the reason again."""
    reason = job["blocked_on"]
    why = str(reason.get("why") or reason.get("kind") or "")
    return f"{why} (as of {local(reason['at']):%m-%d %H:%M})" if why and reason.get("at") else why


def show() -> None:
    every, bad = records()  # why: one read, so a job that starts meanwhile is in one of the two lists
    prs = pr_facts()
    jobs, line = with_prs([j for j in every if j["started"]], prs or []), waiting_lines(every)
    states = {p["number"]: " draft" if p.get("isDraft") else f" {p['state'].lower()}" for p in prs or []}
    live, trees, at = session_registry.running_sessions(), worktrees(main_checkout()), now()
    still = [j for j in jobs if j["state"] in OPEN]
    for j in sorted(still, key=lambda j: j["due"]):
        state = condition(j, live, trees, at) or (f"blocked: {j['blocked_on']['kind']}" if j["blocked_on"] else "")
        pr = f" (PR {j['pr']}{states.get(j['pr'], '')})" if j["pr"] else ""
        print(f"{j['id']:<28} {state or j['state']:<16} due {local(j['due']):%H:%M}  {j['title']}{pr}")
    for row in line:
        print(row)
    print(f"{len(still)} open, {len(line)} waiting, {len(jobs) - len(still)} ended")
    if prs is None:
        print("PR facts are not current: no PR list saved in the last 5 minutes")
    for name in bad:
        print(f"bad record skipped: {name}")


def count(text: str) -> int:
    if not (text.isascii() and text.isdigit() and int(text)):
        raise argparse.ArgumentTypeError(f"{text!r} is not a number from 1")
    return int(text)


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description=__doc__)
    sub = top.add_subparsers(dest="cmd", required=True)
    begin = sub.add_parser(
        "start", usage='make job-start PROJECT=<slug> LANE=<id> WHAT="..." [JOB=<id>] [WHERE=cloud|windows]'
    )
    for name in ("project", "lane", "what"):
        begin.add_argument(f"--{name}", required=True)
    begin.add_argument("--job", default="")
    begin.add_argument("--where", choices=REMOTE)
    stuck = sub.add_parser("blocked", usage='make blocked WHY="..." KIND=owner|ci|review|other (WHY="" clears it)')
    stuck.add_argument("--why", required=True)
    stuck.add_argument("--kind", choices=BLOCKS, default="other")
    new = sub.add_parser(
        "add",
        usage='make job-add WHAT="..." [PROJECT= LANE=] [NEXT="..."] [TO=<role or person>] [REMOTE=<n>] [AT=<place>]',
    )
    new.add_argument("--what", required=True)
    for name in ("project", "lane", "next", "to"):
        new.add_argument(f"--{name}", default="")
    new.add_argument("--remote", type=count, default=0)
    new.add_argument("--at", type=count, default=0)
    move = sub.add_parser("move", usage="make job-move JOB=<id> AT=<place>")
    move.add_argument("--at", type=count, required=True)
    shut = sub.add_parser("close", usage="make job-close JOB=<id>")
    for one in (move, shut):
        one.add_argument("--job", required=True)
    sub.add_parser("sync")
    sub.add_parser("show")
    args = top.parse_args(argv)
    try:
        if args.cmd == "start":
            lane = plain_lane(args.project, args.lane)
            branch = "" if args.where else here()[0]
            who = {"agent": args.where} if args.where else None
            start(branch, lane, args.what, who, job_named=args.job)
        elif args.cmd == "add":
            more = {k: " ".join(getattr(args, k).split()) for k in ("next", "to")} | {"remote": args.remote}
            print(add(args.what, plain_lane(args.project, args.lane), more, args.at))
        elif args.cmd in ("move", "close"):
            print(change(args.job, args.at if args.cmd == "move" else None))
        elif args.cmd == "blocked":
            block(args.why, args.kind)
        else:
            {"sync": sync, "show": show}[args.cmd]()
    except (JobError, TimeoutError) as exc:
        print(f"job record: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
