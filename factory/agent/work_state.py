"""The work state make orient, make note and the status portal render (wiki/projects/repo-trim.md, seam 1)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(
    "factory/agent", "factory/repo", "factory/status", root=hartlib.root.find_root(__file__)
)  # why: build copy
from decisions import PROJECT_FOLDERS  # noqa: E402
import events  # noqa: E402
import gh_gate  # noqa: E402
import github_prs  # noqa: E402
import lane_truth  # noqa: E402
from lane_eta import eta_at  # noqa: E402,F401  # why: the one ETA reader, which the portal reads through this module
import orient_pages  # noqa: E402
import proposed  # noqa: E402
import session_registry  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PROJECTS = Path("wiki/projects")
ARCHIVED = Path(PROJECT_FOLDERS[1])  # why: decisions.py names the archive folder, so one file reaches into archive/
# why: P-L16, U-fix-forward, G7, G6b, and capitals-only E, SW, D (case-sensitive in re.I), so "Lane changes" is prose
ID = r"(?:[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+|[A-Z](?=[A-Za-z]*\d)[A-Za-z0-9]+|(?-i:[A-Z]{1,4}))"
LANE_LINE = re.compile(
    r"\ALane:?[ \t]+(" + ID + r")\b(?:(?!\bof\b)[^\n])*\bof "
    r"(?:wiki/projects/([a-z0-9][\w-]*)\.md\b|([a-z0-9][\w-]*?)(?:\.md)?(?=[:;,)]|\.(?:\s|$)|[ \t]+\(|[ \t]*(?:\n|$)))"
)
LANE_SLUG_FIRST = re.compile(r"\ALane:[ \t]+([a-z0-9][\w-]*)[ \t]+(" + ID + r")\b(?!-)")
LANES_HEADING = re.compile(r"^## Lanes\b")
# why: a row may put a title after the id, "| G1 Catalogue fix |"
LANE_ROW = re.compile(r"^\|\s*(" + ID + r")(?![\w-])[^|]*\|", re.I)
GH_TIMEOUT = 30
CACHE_MAX_AGE = timedelta(minutes=5)  # why: the portal's cron refreshes its PR cache every minute
PORTAL_DAYS = 14  # why: work_model.DAYS, how far back the portal cache reads; far more than MERGED_LIMIT merged PRs
OPEN_LIMIT = 1000  # why: every open PR, so an old open lane does not drop out
MERGED_LIMIT = 200
PR_FIELDS = "number,title,state,isDraft,body,mergedAt,headRefName,createdAt,updatedAt"
RECENT = timedelta(days=1)
ENDED = lane_truth.ENDED


class LaneError(Exception):
    pass


State = Literal["running", "blocked", "open", "in review", "merged"]


@dataclass
class Lane:
    project: str
    id: str
    state: State = "running"
    prs: list[int] = field(default_factory=list)
    merged_at: str = ""
    eta: str = ""


@dataclass(frozen=True)
class Coordinator:
    name: str
    since: datetime
    source: Literal["page", "event"]
    session: str = ""


def slugs(root: Path = ROOT) -> list[str]:
    return sorted(p.stem for p in (root / PROJECTS).glob("*.md"))


def page_text(slug: str, root: Path = ROOT) -> str:
    return (root / PROJECTS / f"{slug}.md").read_text(encoding="utf-8")


def pages_with_status(status: str, root: Path = ROOT) -> dict[str, str]:
    out = {}
    for slug in slugs(root):
        try:
            text = page_text(slug, root)
        except (OSError, UnicodeDecodeError):
            continue
        if orient_pages.parse_page(f"{slug}.md", text).status == status:
            out[slug] = text
    return out


def active(root: Path = ROOT) -> dict[str, str]:
    return pages_with_status("active", root)


def done_slugs(root: Path = ROOT) -> set[str]:
    return set(pages_with_status("done", root))


def page_lane_ids(text: str) -> set[str]:
    out: set[str] = set()  # why: casefolded like lane_key, so a page row matches its PR's Lane line
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(LANES_HEADING.match(line))
        elif inside and (m := LANE_ROW.match(line)):
            out.add(m.group(1).casefold())
    return out


def project_page(name: str, root: Path = ROOT) -> bool:
    if not (root / PROJECTS).is_dir():
        return True  # why: the status build's code-only copy has no wiki; its lanes come from the pages it reads
    slug = events.project_slug(name)
    return any((root / folder / f"{slug}.md").is_file() for folder in (PROJECTS, ARCHIVED))


def lead_running(coord: Coordinator, running: Mapping[str, int]) -> bool:
    # why: by the event's session id alone, since /rename changes a name and a later session may reuse it
    return coord.session in running if coord.session else coord.name in running


def is_lead(coord: Coordinator, name: str, session: str) -> bool:
    return coord.session in session_registry.lineage(session) if coord.session else coord.name == name


def page_coordinator(text: str, slug: str) -> Coordinator | None:
    page = orient_pages.parse_page(f"{slug}.md", text)
    if not page.coordinators:
        return None
    c = page.coordinators[0]
    return Coordinator(c.name, datetime.strptime(c.since, "%Y-%m-%d %H:%M").astimezone(), "page")


def coordinator(slug: str, text: str, evs: Iterable[dict[str, Any]]) -> Coordinator | None:
    best = page_coordinator(text, slug)
    for ev in evs:
        if ev.get("kind") != "coordinator" or ev.get("project") != slug or not ev.get("name"):
            continue
        try:
            at = datetime.fromisoformat(ev["at"]).astimezone()
        except (TypeError, ValueError):
            continue
        if best is None or at >= best.since:
            best = Coordinator(str(ev["name"]), at, "event", str(ev.get("session") or ""))
    return best


def coordinator_events(folder: Path | None = None) -> list[dict[str, Any]]:
    # why: every age, since a takeover from the main checkout is recorded only in its event
    return list(events.read(date.min, folder, kinds=("coordinator",)))


def pr_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    body = str(pr.get("body") or "").lstrip()
    if m := LANE_LINE.match(body):
        return m.group(2) or m.group(3), m.group(1)
    m = LANE_SLUG_FIRST.match(body)  # why: lane briefs give "Lane: <slug> <id>" as the Lane line
    return (m.group(1), m.group(2)) if m and project_page(m.group(1)) else None


def listed_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    # why: a closed PR names no lane
    return pr_lane(pr) if pr.get("state") in ("OPEN", "MERGED") else None


def gh_list(state: str, limit: int, fields: str = PR_FIELDS) -> list[str]:
    return ["gh", "pr", "list", "--state", state, "--limit", str(limit), "--json", fields]


class PRList(list):  # type: ignore[type-arg]
    notes: list[str]

    def __init__(self, prs: list[dict[str, Any]], notes: list[str]) -> None:
        super().__init__(prs)
        self.notes = notes


def newest(prs: Iterable[dict[str, Any]], state: str, limit: int) -> list[dict[str, Any]]:
    keep = [p for p in prs if isinstance(p, dict) and p.get("state") == state and "number" in p]
    return sorted(keep, key=lambda p: int(p["number"]), reverse=True)[:limit]


def cached_list(path: Path, run: Callable[..., Any], now: datetime) -> list[dict[str, Any]] | None:
    # why: the portal's PR cache when fresh, else moved on by github_prs.read; None means the caller reads in full
    cache = github_prs.load_cache(path)
    try:
        fresh = timedelta(0) <= now - datetime.fromisoformat(str(cache.get("at"))) <= CACHE_MAX_AGE
    except (TypeError, ValueError):
        fresh = False
    if fresh and isinstance(cache.get("open"), list) and isinstance(cache.get("prs"), list):
        opened, merged = cache["open"], cache["prs"]
    else:
        found = github_prs.read(gh_gate.run if run is subprocess.run else run, now, PORTAL_DAYS, str(ROOT), path)
        if found is None:
            return None
        opened, merged = found, found
    open_prs, merged_prs = newest(opened, "OPEN", OPEN_LIMIT), newest(merged, "MERGED", MERGED_LIMIT)
    if len(merged_prs) < MERGED_LIMIT:
        return None
    fields = PR_FIELDS.split(",")
    return [{k: p[k] for k in fields if k in p} for p in open_prs + merged_prs]


def pull_requests(run: Callable[..., Any] = subprocess.run, cache: Path | None = None) -> list[dict[str, Any]] | str:
    # why: a fake `run` in a test reads gh directly unless it names a cache
    path = cache or (github_prs.CACHE if run is subprocess.run else None)
    cached = cached_list(path, run, events.now()) if path else None
    if cached is not None:
        capped = [
            f"Lanes: only the newest {limit} {state} PRs were read; older {state} lanes are not shown"
            for state, limit in (("open", OPEN_LIMIT), ("merged", MERGED_LIMIT))
            if sum(p["state"] == state.upper() for p in cached) >= limit
        ]
        return PRList(adopted(cached), capped)
    found: list[dict[str, Any]] = []
    notes: list[str] = []
    for state, limit in (("open", OPEN_LIMIT), ("merged", MERGED_LIMIT)):
        try:
            done = run(gh_list(state, limit), cwd=ROOT, capture_output=True, text=True, timeout=GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as err:
            return f"gh did not run: {err}"
        prs = read_prs(done.returncode, done.stdout, done.stderr)
        if isinstance(prs, str):
            return prs
        if len(prs) >= limit:
            notes.append(f"Lanes: only the newest {limit} {state} PRs were read; older {state} lanes are not shown")
        found += prs
    return PRList(adopted(found), notes)


def all_pages(root: Path = ROOT) -> dict[str, str]:
    pages: dict[str, str] = {}
    for slug in slugs(root):
        try:
            pages[slug] = page_text(slug, root)
        except (OSError, UnicodeDecodeError):
            continue
    return pages


def adopted(prs: list[dict[str, Any]], root: Path = ROOT) -> list[dict[str, Any]]:
    # why: D1214-d939: an Unowned PR whose proposed topic a page adopts is that page's lane
    return proposed.adopt(prs, all_pages(root), pr_lane)


def read_prs(code: int | None, stdout: str, stderr: str) -> list[dict[str, Any]] | str:
    if code != 0:
        last = (stderr or "").strip().splitlines()
        return f"gh pr list failed: {last[-1] if last else f'exit {code}'}"
    return pr_json(stdout)


def pr_json(stdout: str) -> list[dict[str, Any]] | str:
    # why: gh pr list's JSON, or why it is not a PR list
    try:
        prs = json.loads(stdout or "[]")
    except ValueError:
        return "gh pr list printed something that is not JSON"
    if not isinstance(prs, list) or any(not isinstance(p, dict) or "number" not in p for p in prs):
        return "gh pr list printed an unexpected shape"
    return prs


def limit_notes(prs: list[dict[str, Any]] | str) -> list[str]:
    return list(getattr(prs, "notes", []))


def prs_cache() -> Path:
    return Path(os.environ.get("HART_LANE_PRS") or Path.home() / ".cache" / "hart" / "lanes" / "prs.json")


def lane_prs(prs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for pr in prs:
        if named := listed_lane(pr):
            merged = str(pr.get("mergedAt") or "")
            out.append({"number": pr["number"], "state": pr["state"], "merged_at": merged, "lane": list(named)})
    return out


def save_prs(prs: list[dict[str, Any]] | str, now: datetime | None = None) -> None:
    # why: the ETA hook and orient --short read lane PRs from this file, since they make no network call
    if isinstance(prs, str):
        return
    path = prs_cache()
    data = {"at": (now or events.now()).isoformat(timespec="seconds"), "prs": lane_prs(prs)}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # why: a lost cache only leaves an ETA warning standing until the next read


def cached_prs() -> list[dict[str, Any]]:
    try:
        prs = json.loads(prs_cache().read_text(encoding="utf-8"))["prs"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [p for p in prs if isinstance(p, dict)] if isinstance(prs, list) else []


def foreign(owner: tuple[str, str] | None, key: tuple[str, str], number: int) -> bool:
    # why: "W3 merged #2098" on W4's note names another lane's PR, which ends W3, not W4 (HK-L7). A PR counts as
    # another lane's only when it carries a distinct lane: not U-<pr> of unowned for an unowned lane (the per-PR row
    # of a PR with no Lane line, which review lanes such as T3 review) and not a parent whose id prefixes the lane's
    # (U-audit-S1 for its review lane U-audit-S1-2)
    if owner is None or owner == key:
        return False
    if owner == lane_key(events.UNOWNED, f"U-{number}"):
        return key[0] != events.UNOWNED
    return not (owner[0] == key[0] and key[1].startswith(f"{owner[1]}-"))


def event_links(
    evs: Iterable[dict[str, Any]], owners: dict[int, tuple[str, str]] | None = None
) -> list[tuple[tuple[str, str], int | None]]:
    # why: a review lane's notes (T3, U-audit-S1-2) name no PR the list ties to them; a lane event with a pr, a
    # "merged #N" note or a merge's lane_open ties the lane to that PR; None marks a lane_open of "unknown"
    out: list[tuple[tuple[str, str], int | None]] = []
    owners = owners or {}
    for ev in evs:
        slug, lane = events.eta_lane(ev)
        if not (slug and lane):
            continue
        key = lane_key(slug, lane)
        numbers: set[int | None] = {ev["pr"]} if isinstance(ev.get("pr"), int) else set()
        if ev.get("kind") == "note":
            named = {int(n) for n in lane_truth.MERGED_NOTE.findall(str(ev.get("text") or ""))}
            numbers |= {n for n in named if not foreign(owners.get(n), key, n)}
        if ev.get("kind") == "merge" and (still := str(ev.get("lane_open") or "")):
            numbers |= {int(n) for n in re.findall(r"#(\d+)", still)} or {None}
        out += [(key, n) for n in numbers]
    return out


def merge_events(evs: Iterable[dict[str, Any]]) -> tuple[dict[int, datetime], dict[int, tuple[str, str]]]:
    landed: dict[int, datetime] = {}  # why: a PR the saved list holds as open may have merged since
    owners: dict[int, tuple[str, str]] = {}  # why: the lane each PR carries, from its Lane line or its merge
    for ev in evs:
        if ev.get("kind") != "merge" or not isinstance(ev.get("pr"), int):
            continue
        slug, lane = events.eta_lane(ev)
        if slug and lane:
            owners[ev["pr"]] = lane_key(slug, lane)
        if (at := event_at(ev)) is not None:
            landed[ev["pr"]] = max(at, landed.get(ev["pr"], at))
    return landed, owners


def merged_lanes(prs: Iterable[dict[str, Any]], evs: Iterable[dict[str, Any]]) -> dict[tuple[str, str], datetime]:
    evs = list(evs)
    landed, owners = merge_events(evs)
    opened: set[tuple[str, str]] = set()
    out: dict[tuple[str, str], datetime] = {}
    when: dict[int, datetime | None] = {}  # why: each listed PR's merge time, None while open
    for pr in prs:
        try:
            key, number, state = lane_key(*pr["lane"]), pr["number"], pr["state"]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        at = landed.get(number) if isinstance(number, int) else None
        if at is None and state == "MERGED" and (merged := gh_time(str(pr.get("merged_at")))) is not None:
            at = merged.astimezone()
        if isinstance(number, int):
            when[number] = at
            owners[number] = key
        if at is None:
            opened.add(key)
        else:
            out[key] = max(at, out.get(key, at))
    for key, number in event_links(evs, owners):
        # why: a PR neither merged today nor in the list counts as open, so an unknown PR keeps the ETA
        if (at := landed.get(number, when.get(number)) if number is not None else None) is None:
            opened.add(key)
        else:
            out[key] = max(at, out.get(key, at))
    return {k: at for k, at in out.items() if k not in opened}


def pr_lanes(prs: list[dict[str, Any]]) -> dict[tuple[str, str], Lane]:
    lanes: dict[tuple[str, str], Lane] = {}  # why: keyed by lane_key, so P-L28 and p-l28 are one lane
    for pr in sorted(prs, key=lambda p: p["number"]):
        named = listed_lane(pr)
        if not named:
            continue
        ln = lanes.setdefault(lane_key(*named), Lane(*named))
        ln.prs.append(pr["number"])
        if pr["state"] == "OPEN":
            ln.state = "open" if pr.get("isDraft") else "in review"
        elif ln.state not in ("open", "in review"):
            ln.state, ln.merged_at = "merged", str(pr.get("mergedAt") or "")
    return lanes


def event_key(ev: dict[str, Any], branches: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    lane = str(ev.get("lane") or "")
    named = (str(ev.get("project") or ""), lane if events.plain_lane(lane) else "")  # why: an old "S1b 2" is no lane
    branch = str(ev.get("branch") or "")
    kind = ev.get("kind")
    if all(named):
        key = lane_key(*named)
        if kind == "worktree" and branch:
            branches[branch] = key
        return key
    if kind in ("worktree", "lane") and branch in branches:
        return branches[branch]
    return None


def apply_lane_event(lanes: dict[tuple[str, str], Lane], key: tuple[str, str], ev: dict[str, Any]) -> None:
    named = (str(ev.get("project") or ""), str(ev.get("lane") or ""))
    status = str(ev.get("status") or "running")
    known = lanes.get(key)
    if known is not None and known.prs:
        return
    if status in ENDED:
        lanes.pop(key, None)
    elif status in ("running", "blocked") and all(named) and events.plain_lane(named[1]):
        lanes.setdefault(key, Lane(*named)).state = "blocked" if status == "blocked" else "running"


@dataclass
class LaneWalk:
    prs: list[dict[str, Any]]
    lanes: dict[tuple[str, str], Lane]
    etas: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)  # why: the ETA and its note's time
    branches: dict[str, tuple[str, str]] = field(default_factory=dict)  # why: the sweep logs a removal by branch only
    ended: set[tuple[str, str]] = field(default_factory=set)
    logged: dict[tuple[str, str], set[int]] = field(default_factory=dict)  # why: a lane's PR numbers

    def take(self, key: tuple[str, str], ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        if kind == "note" and ev.get("eta"):
            self.etas[key] = (str(ev["eta"]), str(ev["at"]))  # why: a note may come before the lane's first event
            # why: a lane workflow agent's harness worktree logs no make wt event; its build note starts the lane
            if key not in self.lanes and key not in self.ended and events.note_starts_lane(ev):
                self.lanes[key] = Lane(str(ev["project"]), str(ev["lane"]))
        if lane_truth.clears_eta(ev):
            self.etas.pop(key, None)
        if kind in ("worktree", "lane"):
            apply_lane_event(self.lanes, key, ev)
            if str(ev.get("status") or "") in ENDED:
                self.ended.add(key)
        self.logged.setdefault(key, set()).update([ev["pr"]] if isinstance(ev.get("pr"), int) else [])
        self.end(key, ev)

    def end(self, key: tuple[str, str], ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        own = lane_truth.gh_own(self.prs, key, self.branches, self.logged[key], pr_lane) if kind == "note" else None
        if kind in ("merge", "note") and lane_truth.ends(ev, own) and not (key in self.lanes and self.lanes[key].prs):
            # why: land.py's merge event or a note naming the lane's own merged PR ends a lane the PR list does not show
            self.lanes.pop(key, None)
            self.ended.add(key)


def lane_states(
    prs: list[dict[str, Any]], evs: list[dict[str, Any]], now: datetime | None = None
) -> dict[str, list[Lane]]:
    now = now or events.now()
    walk = LaneWalk(prs, pr_lanes(prs))
    timed = [(at, ev) for ev in evs if (at := event_at(ev)) is not None and now - at <= RECENT]
    for _, ev in sorted(timed, key=lambda t: t[0]):
        if (key := event_key(ev, walk.branches)) is not None:
            walk.take(key, ev)
    # why: a lane only a build note started ends by reconcile.py's lane event (lane_truth.judge), not at its ETA
    for key, (eta, _) in walk.etas.items():
        if key in walk.lanes:
            walk.lanes[key].eta = eta
    out: dict[str, list[Lane]] = {}
    for ln in walk.lanes.values():
        out.setdefault(ln.project, []).append(ln)
    return out


def lane_key(project: str, lane: str) -> tuple[str, str]:
    return project, lane.casefold()


def event_at(ev: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("at"))).astimezone()
    except ValueError:
        return None


def gh_time(iso: str) -> datetime | None:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
