#!/usr/bin/env python3
"""Lane status from PR Lane lines, lead hand-off and lane ETAs (wiki/projects/process-reset.md, P-L28, P-L42)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(
    "factory/agent", "factory/repo", "factory/status", root=hartlib.root.find_root(__file__)
)  # why: build copy
import events  # noqa: E402
import lane_truth  # noqa: E402
import orient_pages  # noqa: E402
import project_idle  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PROJECTS = Path("wiki/projects")
ARCHIVED = Path("archive/history/wiki/projects")
# why: P-L16 and U-fix-forward have hyphens; data-phase2's G7 and G6b have none but a digit, so "Lane changes" is prose
ID = r"(?:[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+|[A-Z](?=[A-Za-z]*\d)[A-Za-z0-9]+)"
LANE_LINE = re.compile(
    r"\ALane:?[ \t]+(" + ID + r")\b(?:(?!\bof\b)[^\n])*\bof "
    r"(?:wiki/projects/([a-z0-9][\w-]*)\.md\b|([a-z0-9][\w-]*?)(?:\.md)?(?=[:;,)]|\.(?:\s|$)|[ \t]+\(|[ \t]*(?:\n|$)))"
)
LANE_SLUG_FIRST = re.compile(r"\ALane:[ \t]+([a-z0-9][\w-]*)[ \t]+(" + ID + r")\b(?!-)")
LANE_ID = events.LANE_ID
ETA = re.compile(r"^(?:([A-Za-z]{3,9}) |(\d{4}-\d{2}-\d{2})[ T])?(\d{1,2}):?(\d{2})$")
RELATIVE = re.compile(r"^\+(\d{1,4})m$")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
BAD_NAME = re.compile(r"[,\x00-\x1f\x7f]")
NEXT_HEADING = re.compile(r"^## Next\b(?! projects)")
LANES_HEADING = re.compile(r"^## Lanes\b")
# why: a row may put a title after the id, "| G1 Catalogue fix |"
LANE_ROW = re.compile(r"^\|\s*(" + ID + r")(?![\w-])[^|]*\|", re.I)
GH_TIMEOUT = 30
OPEN_LIMIT = 1000  # why: every open PR, so an old open lane does not drop out
MERGED_LIMIT = 200
PR_FIELDS = "number,title,state,isDraft,body,mergedAt,headRefName"
RECENT = timedelta(days=1)
NO_ETA = ("open", "running")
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


class Takeover(NamedTuple):
    slug: str
    name: str
    now: datetime | None = None


class Snapshot(NamedTuple):
    pages: dict[str, str]
    prs: list[dict[str, Any]] | str
    evs: list[dict[str, Any]]
    running: dict[str, int] | None
    now: datetime | None = None


class Note(NamedTuple):
    text: str
    project: str = ""
    lane: str = ""
    eta: str = ""
    blocker: str = ""
    what: str = ""


def slugs(root: Path = ROOT) -> list[str]:
    return sorted(p.stem for p in (root / PROJECTS).glob("*.md"))


def require_project(name: str, root: Path = ROOT, unowned: bool = False) -> str:
    slug = events.project_slug(name.strip()) if name.strip() else ""
    known = slugs(root)
    if slug in known or (unowned and slug == events.UNOWNED):  # why: a note or ETA on one-off work, which has no page
        return str(slug)
    raise LaneError(f"no project page {PROJECTS}/{slug or '<empty>'}.md; the projects are: {', '.join(known)}")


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


def next_items(text: str) -> list[str]:
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(NEXT_HEADING.match(line))
        if inside and line.strip():
            out.append(line)
    return out


def page_lane_ids(text: str) -> set[str]:
    out: set[str] = set()  # why: casefolded like lane_key, so a page row matches its PR's Lane line
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(LANES_HEADING.match(line))
        elif inside and (m := LANE_ROW.match(line)):
            out.add(m.group(1).casefold())
    return out


def sessions_dir() -> Path:
    return Path(os.environ.get("HART_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:  # why: before OSError; ProcessLookupError, an OSError, means no such process
        return True
    except (OSError, OverflowError, ValueError):
        return False
    return True


def running_sessions(folder: Path | None = None) -> dict[str, int] | None:
    folder = folder or sessions_dir()
    if not folder.is_dir():
        return None
    found = {}
    for f in folder.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid, name = int(data["pid"]), str(data.get("name") or "")
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if name and alive(pid):
            found[name] = pid
    return found


def own_name(folder: Path | None = None) -> str:
    pid = os.environ.get("CLAUDE_PID", "")
    if not pid.isdigit():
        raise LaneError("CLAUDE_PID is not set, so the session's name is unknown; give NAME=<session name>")
    try:
        name = json.loads(((folder or sessions_dir()) / f"{pid}.json").read_text(encoding="utf-8")).get("name")
    except (OSError, ValueError, AttributeError) as err:
        raise LaneError(f"session {pid} not in the registry ({err}); give NAME=<session name>") from err
    if not isinstance(name, str) or not name.strip():
        raise LaneError(f"session {pid} has no name in the registry; give NAME=<session name>")
    return name.strip()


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
            best = Coordinator(str(ev["name"]), at, "event")
    return best


def coordinator_events(folder: Path | None = None) -> list[dict[str, Any]]:
    # why: every age, since a takeover from the main checkout is recorded only in its event
    return list(events.read(date.min, folder, kinds=("coordinator",)))


def set_coordinator_line(text: str, name: str, when: datetime) -> str:
    lines = text.splitlines(keepends=True)
    new = f"Lead: {name}, since {when:%Y-%m-%d %H:%M}\n"  # why: replaces an old Coordinator line in place
    page = orient_pages.parse_page("page.md", text)
    if page.status_line is None:
        raise LaneError("the page has no Status line to put the Lead line under")
    bad = {no for no, why in page.queue_problems if why.startswith("malformed")}
    old = sorted({c.line for c in page.coordinators} | bad) or [page.status_line + 1]
    for no in old[:0:-1]:  # why: a Coordinator and a Lead line on one page leave one line, the new lead's
        del lines[no - 1]
    lines[old[0] - 1 : old[0] - (0 if page.coordinators or bad else 1)] = [new]
    return "".join(lines)


def main_checkout(top: Path) -> bool:
    try:
        common = subprocess.run(
            ["git", "-C", str(top), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as err:
        raise LaneError(f"git cannot say which checkout {top} is: {err}") from err
    return Path(common).resolve().parent == top.resolve()


def ship_from_main(slug: str, name: str, when: datetime) -> str:
    import takeover_ship  # why: only the main checkout's takeover starts its job; it imports this module

    return takeover_ship.start(slug, name, when)


def takeover(
    change: Takeover,
    root: Path = ROOT,
    prs: list[dict[str, Any]] | str | None = None,
    ship: Callable[[str, str, datetime], str] = ship_from_main,
) -> list[str]:
    slug, name, now = change
    if not name.strip() or BAD_NAME.search(name):
        raise LaneError(f"session name {name!r} is empty or holds a comma or a control character")
    now = now or events.now()
    text = page_text(slug, root)
    status = orient_pages.parse_page(f"{slug}.md", text).status
    if status != "active":
        raise LaneError(f"{PROJECTS}/{slug}.md is {status or 'without a Status line'}, not active: it has no lanes")
    before = coordinator(slug, text, coordinator_events())
    out = [f"{slug}: lead {name} since {now:%Y-%m-%d %H:%M} (was {before.name if before else 'nobody'})"]
    on_main = main_checkout(root)
    new_text = text if on_main else set_coordinator_line(text, name, now)
    try:  # why: the event first, so a failed write never leaves a page line the log does not hold
        events.append(
            "coordinator",
            f"{name} takes over {slug}",
            at=now,
            project=slug,
            name=name,
            previous=before.name if before else "",
        )
    except OSError as err:
        raise LaneError(f"the lead's takeover event was not logged, so nothing changed: {err}") from err
    if on_main:
        try:
            out.append(ship(slug, name, now))
        except OSError as err:
            raise LaneError(f"the event is logged but the job that ships the page line did not start: {err}") from err
    else:
        try:
            (root / PROJECTS / f"{slug}.md").write_text(new_text, encoding="utf-8")
        except OSError as err:
            raise LaneError(f"the event is logged but {PROJECTS}/{slug}.md was not written: {err}") from err
        out.append(f"  wrote the Lead line in {PROJECTS}/{slug}.md; it ships with this worktree's PR")
    out += ["", *(next_items(text) or ["(no Next section on the page)"]), ""]
    found = pull_requests() if prs is None else prs
    if prs is None:
        save_prs(found)
    if isinstance(found, str):
        out.append(f"Open lane PRs: not read ({found})")
    else:
        mine = [ln for ln in lane_states(found, []).get(slug, []) if ln.state in ("open", "in review")]
        out += limit_notes(found)
        out.append(f"Open lane PRs ({len(mine)})" + (":" if mine else ": none"))
        out += [f"  {ln.id} {ln.state} " + ", ".join(f"#{n}" for n in ln.prs) for ln in mine]
    return out


def pr_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    body = str(pr.get("body") or "").lstrip()
    if m := LANE_LINE.match(body):
        return m.group(2) or m.group(3), m.group(1)
    m = LANE_SLUG_FIRST.match(body)  # why: lane briefs give "Lane: <slug> <id>" as the Lane line
    return (m.group(1), m.group(2)) if m and project_page(m.group(1)) else None


def project_page(name: str, root: Path = ROOT) -> bool:
    if not (root / PROJECTS).is_dir():
        return True  # why: the status build's code-only copy has no wiki; its lanes come from the pages it reads
    slug = events.project_slug(name)
    return any((root / folder / f"{slug}.md").is_file() for folder in (PROJECTS, ARCHIVED))


def gh_list(state: str, limit: int) -> list[str]:
    return ["gh", "pr", "list", "--state", state, "--limit", str(limit), "--json", PR_FIELDS]


class PRList(list):  # type: ignore[type-arg]
    notes: list[str]

    def __init__(self, prs: list[dict[str, Any]], notes: list[str]) -> None:
        super().__init__(prs)
        self.notes = notes


def pull_requests(run: Callable[..., Any] = subprocess.run) -> list[dict[str, Any]] | str:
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
    return PRList(found, notes)


def prs_cache() -> Path:
    return Path(os.environ.get("HART_LANE_PRS") or Path.home() / ".cache" / "hart" / "lanes" / "prs.json")


def lane_prs(prs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for pr in prs:
        named = pr_lane(pr) if pr.get("state") in ("OPEN", "MERGED") else None
        if named:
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


def merged_lanes(prs: Iterable[dict[str, Any]], evs: Iterable[dict[str, Any]]) -> dict[tuple[str, str], datetime]:
    landed: dict[int, datetime] = {}  # why: a PR the saved list holds as open may have merged since
    for ev in evs:
        if ev.get("kind") == "merge" and isinstance(ev.get("pr"), int) and (at := _at(ev)) is not None:
            landed[ev["pr"]] = max(at, landed.get(ev["pr"], at))
    opened: set[tuple[str, str]] = set()
    out: dict[tuple[str, str], datetime] = {}
    for pr in prs:
        try:
            key, number, state = lane_key(*pr["lane"]), pr["number"], pr["state"]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        at = landed.get(number) if isinstance(number, int) else None
        if at is None and state == "MERGED":
            try:
                at = datetime.fromisoformat(str(pr.get("merged_at")).replace("Z", "+00:00")).astimezone()
            except ValueError:
                at = None
        if at is None:
            opened.add(key)
        else:
            out[key] = max(at, out.get(key, at))
    return {k: at for k, at in out.items() if k not in opened}


def limit_notes(prs: list[dict[str, Any]] | str) -> list[str]:
    return list(getattr(prs, "notes", []))


def read_prs(code: int | None, stdout: str, stderr: str) -> list[dict[str, Any]] | str:
    if code != 0:
        last = (stderr or "").strip().splitlines()
        return f"gh pr list failed: {last[-1] if last else f'exit {code}'}"
    try:
        prs = json.loads(stdout or "[]")
    except ValueError:
        return "gh pr list printed something that is not JSON"
    if not isinstance(prs, list) or any(not isinstance(p, dict) or "number" not in p for p in prs):
        return "gh pr list printed an unexpected shape"
    return prs


def pr_lanes(prs: list[dict[str, Any]]) -> dict[tuple[str, str], Lane]:
    lanes: dict[tuple[str, str], Lane] = {}  # why: keyed by lane_key, so P-L28 and p-l28 are one lane
    for pr in sorted(prs, key=lambda p: p["number"]):
        named = pr_lane(pr) if pr.get("state") in ("OPEN", "MERGED") else None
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


def lane_states(
    prs: list[dict[str, Any]], evs: list[dict[str, Any]], now: datetime | None = None
) -> dict[str, list[Lane]]:
    now = now or events.now()
    lanes = pr_lanes(prs)
    etas: dict[tuple[str, str], tuple[str, str]] = {}  # why: the ETA and the time of its note
    branches: dict[str, tuple[str, str]] = {}  # why: the sweep logs a removal by branch only
    ended, logged = set[tuple[str, str]](), dict[tuple[str, str], set[int]]()  # why: logged, a lane's PR numbers
    timed = [(at, ev) for ev in evs if (at := _at(ev)) is not None and now - at <= RECENT]
    for _, ev in sorted(timed, key=lambda t: t[0]):
        key = event_key(ev, branches)
        if key is None:
            continue
        kind = ev.get("kind")
        if kind == "note" and ev.get("eta"):
            etas[key] = (str(ev["eta"]), str(ev["at"]))  # why: a note may come before the lane's first event
            # why: a lane workflow agent's harness worktree logs no make wt event; its build note starts the lane
            if key not in lanes and key not in ended and events.note_starts_lane(ev):
                lanes[key] = Lane(str(ev["project"]), str(ev["lane"]))
        if lane_truth.clears_eta(ev):
            etas.pop(key, None)
        if kind in ("worktree", "lane"):
            apply_lane_event(lanes, key, ev)
            if str(ev.get("status") or "") in ENDED:
                ended.add(key)
        logged.setdefault(key, set()).update([ev["pr"]] if isinstance(ev.get("pr"), int) else [])
        own = lane_truth.gh_own(prs, key, branches, logged[key], pr_lane) if kind == "note" else None
        if kind in ("merge", "note") and lane_truth.ends(ev, own) and not (key in lanes and lanes[key].prs):
            # why: land.py's merge event or a note naming the lane's own merged PR ends a lane the PR list does not show
            lanes.pop(key, None)
            ended.add(key)
    # why: a lane only a build note started ends by reconcile.py's lane event (lane_truth.judge), not at its ETA
    for key, (eta, _) in etas.items():
        if key in lanes:
            lanes[key].eta = eta
    out: dict[str, list[Lane]] = {}
    for ln in lanes.values():
        out.setdefault(ln.project, []).append(ln)
    return out


def lane_key(project: str, lane: str) -> tuple[str, str]:
    return project, lane.casefold()


def _at(ev: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("at"))).astimezone()
    except ValueError:
        return None


def lane_word(ln: Lane) -> str:
    return f"{ln.id} {ln.state}" + (f" #{ln.prs[-1]}" if ln.prs else "") + (f" (ETA {ln.eta})" if ln.eta else "")


def status_lines(snap: Snapshot, limit: int | None = None) -> list[str]:
    pages, prs, evs, running, now = snap
    now = now or events.now()
    states = lane_states(prs if isinstance(prs, list) else [], evs, now)
    out = [f"Lanes: PRs not read ({prs}); lanes from events only"] if isinstance(prs, str) else limit_notes(prs)
    warnings: list[str] = []
    for slug, text in sorted(pages.items()):
        lanes = states.get(slug, [])
        today = [ln for ln in lanes if ln.state == "merged" and _recent(ln.merged_at, now)]
        shown = [ln for ln in lanes if ln.state != "merged"] + ([] if limit is not None else today)
        words = [lane_word(ln) for ln in shown] + ([f"{len(today)} merged in the last day"] if limit and today else [])
        if words:
            out.append(f"  {slug}: " + "; ".join(words))
        live = [ln for ln in lanes if ln.state != "merged"]
        coord = coordinator(slug, text, evs)
        fix = f"make takeover PROJECT={slug}"
        held = project_idle.kind(text) != "active"  # why: takeover and make lanes take active pages only
        if live and coord is None and not held:
            warnings.append(f"  warning: {slug} has {len(live)} open lane(s) and no Lead line; {fix}")
        elif live and coord is not None and not held and running is not None and coord.name not in running:
            warnings.append(f"  warning: {slug}'s lead {coord.name} is no longer running; {fix}")
        unstarted = page_lane_ids(text) - {lane_key(slug, ln.id)[1] for ln in lanes}
        merged = len(lanes) if lanes and not live and not unstarted else 0
        warnings += project_idle.close_lines(slug, text, merged, last_activity(slug, lanes, evs), now)
        for ln in lanes:
            if ln.state in NO_ETA and not held and not ln.eta:
                warnings.append(
                    f'  warning: {slug} {ln.id} is {ln.state} with no ETA; make lanes PROJECT={slug} LANES="{ln.id}" '
                    "ETA=HH:MM"
                )
    if limit is not None and 1 + len(out) + len(warnings) > limit:
        room, total = max(0, limit - 2), len(out) + len(warnings)  # why: the heading and the "and N more" line count
        warnings = warnings[:room]
        kept = out[: room - len(warnings)]
        out = [*kept, f"  and {total - len(kept) - len(warnings)} more: make orient"]
    body = out + warnings
    return ["Lanes (from the PRs' Lane lines):", *body] if body else []


def last_activity(slug: str, lanes: list[Lane], evs: list[dict[str, Any]]) -> datetime:
    times = [at for ev in evs if ev.get("project") == slug and ev.get("kind") in events.LANE_KINDS and (at := _at(ev))]
    for ln in lanes:
        try:
            times.append(datetime.fromisoformat(ln.merged_at.replace("Z", "+00:00")))
        except ValueError:
            continue
    return max(times, default=datetime.min.replace(tzinfo=timezone.utc))


def _recent(iso: str, now: datetime) -> bool:
    try:
        return now - datetime.fromisoformat(iso.replace("Z", "+00:00")) <= RECENT
    except ValueError:
        return False


def report(short: bool = False, prs: list[dict[str, Any]] | str | None = None) -> list[str]:
    recent = events.read(date.today() - timedelta(days=14))
    evs = [ev for ev in recent if ev.get("kind") != "coordinator"] + coordinator_events()
    found = pull_requests() if prs is None else prs
    if prs is None:
        save_prs(found)
    pages = project_idle.open_pages(slugs(), page_text)  # why: in progress and watching pages are open too
    return status_lines(Snapshot(pages, found, evs, running_sessions()), limit=10 if short else None)


def eta_ok(eta: str) -> bool:
    m = ETA.match(eta.strip())
    if not m or int(m.group(3)) > 23 or int(m.group(4)) > 59:
        return False
    if m.group(1) and not any(m.group(1).lower() in (d, d[:3]) for d in WEEKDAYS):
        return False
    try:
        return not m.group(2) or bool(date.fromisoformat(m.group(2)))
    except ValueError:
        return False


def eta_at(eta: str, given: str) -> str:
    text = str(eta or "").strip()
    if not eta_ok(text):
        return ""
    m = ETA.match(text)
    if m is None:
        return ""
    hour, minute = int(m.group(3)), int(m.group(4))
    if m.group(2):
        return datetime.fromisoformat(f"{m.group(2)}T{hour:02d}:{minute:02d}").astimezone().isoformat("T", "seconds")
    start = datetime.fromisoformat(given).astimezone().replace(tzinfo=None) - timedelta(hours=1)
    t = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if m.group(1):
        day = next(i for i, name in enumerate(WEEKDAYS) if m.group(1).lower() in (name, name[:3]))
        t += timedelta(days=(day - t.weekday()) % 7)
        t += timedelta(days=7) if t < start else timedelta()
    elif t < start:
        t += timedelta(days=1)
    return t.astimezone().isoformat(timespec="seconds")


def resolve_eta(eta: str, now: datetime | None = None) -> str:
    text = eta.strip()
    if m := RELATIVE.match(text):
        now = now or events.now()
        t = now + timedelta(minutes=int(m.group(1)))
        return f"{t:%H:%M}" if t.date() == now.date() else f"{t:%Y-%m-%d %H:%M}"
    if not eta_ok(text):
        raise LaneError(f'ETA {text!r} is not HH:MM, +Nm (minutes from now), "Thu 14:00" or "YYYY-MM-DD HH:MM"')
    return text


class Eta(NamedTuple):
    lane: str
    eta: str
    at: datetime


@dataclass
class ProjectEtas:
    project: str
    own: Eta | None = None
    lanes: dict[str, Eta] = field(default_factory=dict)

    def shown(self, now: datetime) -> Eta | None:
        if self.own is not None and self.own.at >= now:
            return self.own
        return max(self.lanes.values(), key=lambda e: e.at, default=self.own)

    def late(self, now: datetime) -> list[Eta]:
        shown = self.shown(now)
        head = [Eta("", shown.eta, shown.at)] if shown is not None and shown.at < now else []
        return head + sorted((e for e in self.lanes.values() if e.at < now), key=lambda e: e.lane)


def open_etas(
    evs: Iterable[dict[str, Any]], now: datetime | None = None, merged: Mapping[tuple[str, str], datetime] | None = None
) -> dict[str, ProjectEtas]:
    now = now or events.now()
    out: dict[str, ProjectEtas] = {}
    gone = merged or {}
    noted_at: dict[tuple[str, str], datetime] = {}
    timed = [(at, ev) for ev in evs if (at := _at(ev)) is not None and now - at <= RECENT]
    for at, ev in sorted(timed, key=lambda t: t[0]):
        slug, lane = events.eta_lane(ev)
        if not slug:
            continue
        p, key = out.setdefault(slug, ProjectEtas(slug)), lane.casefold()
        if ev.get("kind") == "coordinator":
            p.own = None  # why: a takeover ends the last lead's project ETA; the new one posts its own
        elif ev.get("kind") == "project" and ev.get("status") == "done":
            p.own = None  # why: make close-project ends every ETA of the project, its lanes' too (lane S-L17)
            p.lanes.clear()
        elif ev.get("kind") == "note" and ev.get("eta") and (when := eta_at(str(ev["eta"]), str(ev["at"]))):
            noted = Eta(lane, str(ev["eta"]), datetime.fromisoformat(when))
            if lane:
                p.lanes[key] = noted
                noted_at[lane_key(slug, key)] = at
            else:
                p.own = noted
        elif lane and (lane_truth.ends(ev) or lane_truth.clears_eta(ev)):
            p.lanes.pop(key, None)  # why: lane_truth.ends, the rule reconcile.py closes lanes by
    for slug, p in out.items():
        # why: a note after the lane's last merge (a follow-up half) keeps its ETA
        for key in [k for k in p.lanes if (lk := lane_key(slug, k)) in gone and noted_at[lk] <= gone[lk]]:
            del p.lanes[key]
    return {slug: p for slug, p in out.items() if p.own is not None or p.lanes}


def late_line(p: ProjectEtas, now: datetime) -> str:
    shown = p.shown(now)
    # why: when the project shows a lane's ETA, the head is that lane's, listed and fixed as the lane
    late = [e for e in p.late(now) if e.lane or (shown is not None and not shown.lane)]
    if not late:
        return ""
    what = ", ".join(f"{e.lane or 'project'} {e.eta}" for e in late)
    lanes = [e.lane for e in late if e.lane]
    if not lanes:  # why: the lead's own ETA; a takeover ends it (open_etas)
        return f'{p.project}: ETA passed ({what}); make note PROJECT={p.project} ETA=+30m TEXT="..."'
    if len(lanes) > 1:
        fix = f'make lanes PROJECT={p.project} LANES="{" ".join(lanes)}" ETA=+30m'
    else:
        fix = f'make note PROJECT={p.project} LANE={lanes[0]} ETA=+30m TEXT="..."'
    # why: a merged lane is dropped before this line unless its PR body's first line names no project page
    page = "unowned" if p.project == events.UNOWNED else f"wiki/projects/{p.project}.md"  # why: unowned has no page
    merged = f'a lane whose PR merged needs no ETA: start that PR body "Lane <id> of {page}"'
    return f"{p.project}: ETA passed ({what}); {fix}; {merged}"


def post_etas(slug: str, lanes: list[str], eta: str) -> list[str]:
    eta = resolve_eta(eta)
    if not lanes:
        raise LaneError('name the lanes: LANES="P-L1 P-L2"')
    bad = [ln for ln in lanes if not LANE_ID.match(ln)]
    if bad:
        raise LaneError(f"not a lane id: {', '.join(bad)}")
    for ln in lanes:
        events.append("note", f"ETA {eta.strip()}", project=slug, lane=ln, eta=eta.strip())
    return [f"{slug} {ln}: ETA {eta.strip()}" for ln in lanes]


def post_note(note: Note) -> list[str]:
    text, project, lane, eta, blocker, what = note
    lane = lane.strip()
    if eta.strip() and not project.strip():
        raise LaneError("ETA needs PROJECT=<wiki/projects page>: an ETA with no project shows nowhere")
    if lane and not LANE_ID.match(lane):
        raise LaneError(f"LANE={lane!r} is not a lane id: one word such as P-L16, G7 or S1b, no spaces")
    slug = require_project(project, unowned=True) if project.strip() else ""
    when = resolve_eta(eta) if eta.strip() else ""
    where = events.lane_worktree() if lane else ""  # why: events.note_starts_lane reads it
    try:
        events.append(
            "note", text, project=slug, lane=lane, eta=when, blocker=blocker, what=what.strip(), worktree=where
        )
    except OSError as err:  # why: the log is a record, never a reason for the calling tool to fail
        return [f"note not written: {err}"]
    return [f"noted{f' {slug}' if slug else ''}{f' {lane}' if lane else ''}: ETA {when}"] if when else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("known", help="exit 0 when NAME is a project page or unowned").add_argument("name")
    t = sub.add_parser("takeover", help="become the project's lead")
    t.add_argument("project")
    t.add_argument("--name", default="", help="the session name (default: this session's, from $CLAUDE_PID)")
    e = sub.add_parser("eta", help="post one ETA for several lanes")
    e.add_argument("project")
    e.add_argument("--lanes", required=True, help='lane ids, space separated: "P-L1 P-L2"')
    e.add_argument("--eta", required=True)
    n = sub.add_parser("note", help="make note: an ETA (HH:MM or +Nm), a blocker or a ruling on the portal")
    n.add_argument("text")
    for name in ("project", "lane", "eta", "blocker", "what"):
        n.add_argument(f"--{name}", default="")
    s = sub.add_parser("status", help="lane states and warnings")
    s.add_argument("--short", action="store_true", help="at most 10 lines (the session-start hook)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "known":
            require_project(args.name, unowned=True)  # why: make wt PROJECT=unowned starts a one-off lane
            return 0
        if args.cmd == "takeover":
            slug = require_project(args.project)
            lines = takeover(Takeover(slug, args.name.strip() or own_name()))
        elif args.cmd == "eta":
            lines = post_etas(require_project(args.project, unowned=True), args.lanes.split(), args.eta)
        elif args.cmd == "note":
            lines = post_note(Note(args.text, args.project, args.lane, args.eta, args.blocker, args.what))
        else:
            lines = report(args.short)
    except LaneError as err:
        print(f"lanes: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
