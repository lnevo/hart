#!/usr/bin/env hart-python
"""The work page's data (ADR-040 amendment of 2026-11-30): projects, lanes, PRs, merges, deploys, host load and hook blocks, from logs.

Nothing here is typed by a coordinator. Sources:
  the event log         factory/agent/events.py (~/.cache/hart/events/*.jsonl)
  GitHub                one `gh pr list` call: open and recent PRs, their branches and merges
  wiki/projects/*.md    on origin/main: each project's title and Status line
  hook blocks           ~/.cache/hart/hooks/blocks*.jsonl

  job records           factory/repo/job_record.py (~/.cache/hart/jobs/<id>.json): one per job, and leads/ for each project's leads

A lane's state, ETA and PRs come from its job records and GitHub (job_lanes.py); a PR with no record shows from GitHub alone.

Usage: python3 factory/status/work.py OUT.json [--no-sample]
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

CODE = hartlib.root.find_root(__file__)  # why: a code copy's root; REPO_ROOT is HART_REPO's checkout there
REPO = Path(os.environ.get("HART_REPO") or CODE)  # the checkout git runs in; build.py sets it for a code copy
hartlib.root.use("factory/agent", root=CODE)
import work_model

work_model.REPO = REPO
ARCHIVED = work_model.ARCHIVED = "archive/history/wiki/projects/"
from work_model import DAYS as DAYS, REF as REF, Lane as Lane, Project as Project
import decisions
import doing
import events
import gh_gate
import github_prs
import job_lanes
import job_record
import lane_waits
import merge_flow
import merge_local
import merge_stops
import owners
import proposed
from proposed import listed_lane as pr_lane
import sessions
import step_timer
import summary
import unowned
import up_next
import waves
import work_load
from lane_table import STARTS_COLUMNS, lane_cells
from work_github import local, main_ci, portal_prs as pull_requests, wiki_pages
from work_projects import ms, wiki_status as wiki_status

SCHEMA = 1
CHANNEL_PR = 2780
SAMPLE_HOURS = 24  # host load chart
BLOCKS_SHOWN = 30
BLOCK_DAYS = 7
EVENTS_SHOWN = 200
SAMPLES_SHOWN = 720  # per project page: thinned evenly when the project ran longer than 12 hours
HOOK_BLOCKS = Path.home() / ".cache" / "hart" / "hooks"
GUARDS = CODE / ".claude/hooks/guards.json"


# ---- hook blocks ----


def hook_blocks(folder: Path = HOOK_BLOCKS, since: datetime | None = None) -> list[dict[str, Any]]:
    out = []
    for path in folder.glob("blocks*.jsonl"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                b = json.loads(line)
                at = ms(b["at"])
            except (ValueError, TypeError, KeyError):
                continue
            if since is None or at >= since.timestamp():
                out.append({"at": b["at"], "hook": b.get("hook", ""), "rule": str(b.get("rule", ""))})
    return sorted(out, key=lambda b: ms(b["at"]), reverse=True)


def guard_ids(path: Path = GUARDS) -> set[str]:
    try:
        return {g["id"] for g in json.loads(path.read_text(encoding="utf-8"))["guard"]}
    except (OSError, ValueError, LookupError, TypeError) as err:
        print(f"work: guards.json not read, no hook block shown: {type(err).__name__}", file=sys.stderr)
        return set()


# ---- the whole file ----


def samples_span(p: Project, now: datetime) -> list[int]:
    # why: [from, to] in epoch ms, the first event to the end (now while it runs); [] with no events
    if not p.timeline:
        return []
    z = now.timestamp() if p.status == "running" else ms(p.ended or p.timeline[-1]["at"])
    return [round(ms(p.timeline[0]["at"]) * 1000), round(z * 1000)]


def inside_spans(samples: list[dict[str, Any]], spans: list[list[int]]) -> list[int]:
    # why: indexes in list order of the samples inside at least one [from, to] span (epoch ms)
    times = [round(ms(s["at"]) * 1000) for s in samples]
    order = sorted(range(len(times)), key=lambda i: times[i])
    ordered = [times[i] for i in order]
    hit: set[int] = set()
    for a, z in spans:
        hit.update(order[bisect.bisect_left(ordered, a) : bisect.bisect_right(ordered, z)])
    return sorted(hit)


def spanned(samples: list[dict[str, Any]], spans: list[list[int]]) -> list[dict[str, Any]]:
    # why: the samples inside at least one project's span, each once; sorted times and bisect, not samples x spans
    return [samples[i] for i in inside_spans(samples, spans)]


@dataclass(frozen=True)
class Logs:
    evs: list[dict[str, Any]]
    prs: list[dict[str, Any]] | None
    pages: dict[str, str]
    blocks: list[dict[str, Any]]
    main: dict[str, Any] | None = None
    archived: dict[str, str] | None = None
    asked: list[dict[str, Any]] | None = None
    leads: list[job_record.Lead] = field(default_factory=list)
    flow: list[dict[str, Any]] | None = None
    files: Callable[[int], list[str]] | None = None  # why: a merged PR's files, for owners.by_files
    late_bodies: Callable[[date], list[dict[str, Any]]] | None = None  # why: bodies of merges the PR read missed
    jobs: job_lanes.Jobs = field(default_factory=lambda: job_lanes.Jobs([]))
    registry: list[dict[str, Any]] = field(default_factory=list)
    stops: list[dict[str, str]] = field(default_factory=list)


def open_pr_rows(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "number": p["number"],
            "title": p["title"],
            "branch": p["headRefName"],
            "draft": p.get("isDraft", False),
            "checks": summary.checks_state(p.get("statusCheckRollup")),
            "warned": summary.checks_warned(p.get("statusCheckRollup")),
            "at": local(p["createdAt"]),
            "url": p["url"],
        }
        for p in prs
        if p["state"] == "OPEN"
    ]


BOARD_DAYS = 2  # why: the duty board shows today's merges; two days back leaves room across midnight and a late build


def late_bodies(since: date) -> list[dict[str, Any]]:
    # why: one search for the merges the 200-PR read missed, with their bodies; [] when GitHub cannot answer
    out = merge_flow._gh(
        gh_gate.run,
        [
            *("pr", "list", "--repo", merge_flow.REPO_SLUG, "--state", "merged", "--search", f"merged:>={since}"),
            *("--limit", "500", "--json", "number,title,headRefName,body,mergedAt"),
        ],
    )
    return [{**p, "state": "MERGED"} for p in out or []]


def with_projects(
    merged: list[dict[str, Any]],
    prs: list[dict[str, Any]],
    resolver: owners.Resolver,
    now: datetime,
    late: Callable[[date], list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    # why: the duty board stripes an ARRIVED row by project; each merge names it by the PR's Lane line, on any line
    bodies = {p["number"]: p for p in prs if p.get("state") == "MERGED"}
    since = (now - timedelta(days=BOARD_DAYS)).date()
    if late is not None and any(m.get("number") not in bodies and m["at"][:10] >= since.isoformat() for m in merged):
        bodies = {p["number"]: p for p in late(since)} | bodies  # why: the PR read's own copy wins
    return [
        {**m, "project": owners.merged_project(bodies[m["number"]], resolver)} if m.get("number") in bodies else m
        for m in merged
    ]


def build(logs: Logs, now: datetime, name_check: decisions.NameCheck | None = None) -> dict[str, Any]:
    # why: a context reading every few minutes per session would fill the events feed; the Sessions table takes them
    evs, prs = [e for e in logs.evs if e["kind"] != "context"], logs.prs
    since = (now - timedelta(days=DAYS)).date()
    check = name_check or decisions.name_check()
    # why: `asked` covers decisions.LOOKBACK_DAYS, so a decision stays listed as long as make answer takes it
    waiting = decisions.waiting(evs if logs.asked is None else logs.asked, check)
    # why: project timelines and the feed show an ask's text too, so they get the decisions list's public-text check
    evs = [e for e in evs if not (e["kind"] == "ask" and decisions.ask_problem(e, check))]
    sample_from = (
        now - timedelta(hours=SAMPLE_HOURS)
    ).timestamp()  # compared as times: offsets differ across a DST change
    prs_ok = prs is not None
    # why: the Cloud crew's channel is an open PR that is never merged, so it is no lane, no open PR and never up next
    prs = [p for p in prs or [] if p["number"] != CHANNEL_PR]
    ids = guard_ids()
    blocks = [b for b in logs.blocks if b["rule"] in ids]  # why: an old row can hold free text, and the page is public
    deploys = [e for e in evs if e["kind"] == "deploy"]
    samples = [e for e in evs if e["kind"] == "sample"]
    unsampled = [e for e in evs if e["kind"] != "sample"]
    # why: the 'Starts after' cells place a planned lane (lane_waits.planned_start); a closed project's page is archived
    starts = {pid: lane_cells(t, STARTS_COLUMNS) for pid, t in {**(logs.archived or {}), **logs.pages}.items()}
    topics = proposed.topics(prs, logs.pages, now)  # why: on the bodies as GitHub holds them
    prs = proposed.adopt(prs, logs.pages)
    read = (logs.pages, logs.archived or {}, logs.leads)
    projects = job_lanes.build_projects(unsampled, prs if prs_ok else None, *read, now, logs.jobs)
    unowned.label_proposed(projects, proposed.by_pr(topics))
    waves.split_dependabot(projects, prs, now, Project, Lane)
    for p in projects:
        p.samples_span = samples_span(p, now)
    owned = {n for p in projects for ln in p.lanes for n in ln.prs}
    today = now.date().isoformat()
    if logs.flow is not None:
        merged = merge_flow.build(logs.flow)
    else:  # why: GitHub's merge search failed; the PRs read by date still give the window's merges
        merged = [merge_flow.merge_record(p) for p in prs if p["state"] == "MERGED"]
    merged = [m for m in merged if m["at"][:10] >= since.isoformat()]
    resolver = owners.Resolver(logs.pages, pr_lane, logs.files, logs.archived)
    merged = with_projects(merged, prs, resolver, now, logs.late_bodies)
    projects_json = lane_waits.annotate([asdict(p) for p in projects], prs, starts, now)
    merged_at = {m["number"]: m["at"] for m in merged}
    for p in projects_json:
        p["finished"], p["total"] = summary.lane_counts(p)
        p["merged_today"] = summary.merged_today_lanes(p, merged_at, today)
    mac_sessions = sessions.build(logs.evs, now)

    def hides(text: str) -> bool:
        return bool(decisions.text_problem(text, check))

    who = doing.mac(logs.registry, mac_sessions, logs.jobs, prs, now, hides)
    return {
        "schema": SCHEMA,
        "built": now.isoformat(timespec="seconds"),
        "github": prs_ok,
        "projects": projects_json,
        "sessions": mac_sessions,
        "doing": doing.as_json(who),
        "up_next": up_next.build(projects_json, open_pr_rows(prs), logs.pages, now),
        "open_prs": open_pr_rows(prs),
        "unowned": [pr["number"] for pr in prs if pr["state"] == "OPEN" and pr["number"] not in owned],
        "merged": sorted(merged, key=lambda m: m["at"], reverse=True),
        "merged_today": sum(1 for m in merged if m["at"][:10] == today),
        "merged_today_lanes": sum(len(p["merged_today"]) for p in projects_json),
        "deploys": deploys[-30:][::-1],
        "last_deploy": {
            h: next((d for d in reversed(deploys) if h in str(d.get("host", "")).split("+")), None)
            for h in ("pi", "win", "website")
        },
        "samples": [e for e in samples if ms(e["at"]) >= sample_from],
        # why: main() moves this out to data/samples.json, so the projects' spans share one copy of the samples
        "project_samples": spanned(samples, [p.samples_span for p in projects if p.samples_span]),
        "blocks": [b for b in blocks if ms(b["at"]) >= (now - timedelta(days=1)).timestamp()][:BLOCKS_SHOWN],
        "block_counts": [{"rule": r, "count": n} for r, n in Counter(b["rule"] for b in blocks).most_common()],
        "block_days": BLOCK_DAYS,
        "main": logs.main,
        "merge_stops": merge_stops.shown(logs.stops, now),
        "decisions": waiting,
        # why: make ready logs every run; dozens a day would push the rest out
        "events": [e for e in evs if e["kind"] not in ("sample", "ready")][-EVENTS_SHOWN:][::-1],
    }


def read_flow(now: datetime) -> list[dict[str, Any]] | None:
    # why: the merges are in origin/main's first-parent merge commits; GitHub is asked, per day, only when git cannot answer
    local_merged = merge_local.merged(work_model.REPO, REF, now.date() - timedelta(days=DAYS))
    if local_merged is None:
        merged, ok = merge_flow.github(gh_gate.run, now.date(), DAYS)
    else:
        merged, ok = merge_flow.github_with(gh_gate.run, (now.date(), DAYS), local_merged, merge_flow.CACHE, None)
    if not ok and not merged:
        return None
    return merged


def run(out: Path, take_sample: bool) -> dict[str, Any]:
    now = events.now()
    since = (now - timedelta(days=DAYS)).date()
    steps = step_timer.Steps("status build")  # why: the cron log shows where each minute's run spends its time

    def sampled() -> list[dict[str, Any]]:
        try:
            return [events.append("sample", **work_load.sample(REPO))]
        except (OSError, subprocess.SubprocessError) as e:
            print(f"work: sample not written: {e}", file=sys.stderr)
            return []

    def read_logs() -> tuple[Any, ...]:
        with steps.step("work.events"):
            evs, pages = list(events.read(since)), wiki_pages()
            archived = wiki_pages(
                folder=ARCHIVED, only={str(e["project"]) for e in evs if e.get("project")} - set(pages)
            )
            ask_since = (now - timedelta(days=decisions.LOOKBACK_DAYS)).date()
            asked = list(events.read(ask_since, kinds=("ask", "answer")))
        return evs, pages, archived, asked

    def timed(name: str, fn: Callable[[], Any]) -> Any:
        with steps.step(name):
            return fn()

    # why: the GitHub reads and the Windows sample are waits, not work; they run side by side (2026-12-18)
    with ThreadPoolExecutor(max_workers=7) as pool:
        f_sample = pool.submit(timed, "host.windows+mac", sampled) if take_sample else None
        f_logs = pool.submit(read_logs)
        f_prs = pool.submit(timed, "host.github.prs", pull_requests)
        f_ci = pool.submit(timed, "host.github.main_ci", lambda: main_ci(now=now))
        f_stops = pool.submit(timed, "host.github.merge_stops", merge_stops.read)
        f_flow = pool.submit(timed, "host.github.merge_flow", lambda: read_flow(now))
        f_jobs = pool.submit(timed, "work.jobs", lambda: job_lanes.read(REPO))
        evs, pages, archived, asked = f_logs.result()
        # why: the log was read beside the sample, so it holds this build's own only by chance
        evs += [s for s in (f_sample.result() if f_sample else []) if s not in evs]
        prs, main, flow, jobs = f_prs.result(), f_ci.result(), f_flow.result(), f_jobs.result()
    if flow is not None:
        flow = merge_local.adopt(flow, prs)
    with steps.step("work.pr_pages"):
        pages.update(unowned.pr_pages(prs or [], {**archived, **pages}, pr_lane, github_prs.page_reader(str(REPO))))
    logs = Logs(
        evs, prs, pages, hook_blocks(since=now - timedelta(days=BLOCK_DAYS)), main, archived,
        asked=asked, leads=job_record.leads(), flow=flow, jobs=jobs, registry=doing.registry(), stops=f_stops.result(),
        files=owners.merged_files(REPO), late_bodies=late_bodies,
    )  # fmt: skip
    with steps.step("work.build"):
        data = build(logs, now)
    with steps.step("work.write"):
        shared = {"schema": 1, "built": data["built"], "shown": SAMPLES_SHOWN, "samples": data.pop("project_samples")}
        write_json(out.with_name("samples.json"), shared)
        write_json(out, data)
    return data


def write_json(dest: Path, obj: Any) -> None:
    # why: dumps, not dump: dump writes piece by piece through the slow Python encoder
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, dest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the status portal's work data (ADR-040 amendment of 2026-11-30).")
    ap.add_argument("out", type=Path)
    ap.add_argument("--no-sample", action="store_true", help="do not take and log a host-load sample")
    args = ap.parse_args(argv)
    run(args.out, not args.no_sample)
    return 0


if __name__ == "__main__":
    sys.exit(main())
